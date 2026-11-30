# Migration strategy

## 1. Tooling

- Alembic lives in `libs/ar_domain/src/ar_domain/migrations/` with `env.py` configured for async SQLAlchemy and `target_metadata = ar_domain.db.Base.metadata`.
- Revision ids are timestamp-prefixed and human-named: `20261101_0001_identity_core.py`. Configure `file_template = %%(year)d%%(month).2d%%(day).2d_%%(rev)s_%%(slug)s` and use sequential 4-digit `rev` values (`--rev-id 0001`).
- One linear history (no branches). CI fails if `alembic heads` returns more than one head.
- Migrations run as the `ar_owner` role in the `migrate` Kubernetes Job (Helm `pre-install,pre-upgrade` hook) or `make migrate` locally.

## 2. Rules (never skip)

1. Every change to a SQLAlchemy model ships with a migration in the same PR. CI runs `alembic check` (autogenerate diff must be empty after `upgrade head`).
2. Every new tenant-owned table includes the RLS statements from [rls.md](rls.md) §3 in the same migration, and the `set_updated_at` trigger if it has `updated_at`. Use the helpers `ar_domain.migrations.helpers.enable_tenant_rls(op, table)` and `add_updated_at_trigger(op, table)`.
3. Migrations must be **backward compatible with the previous release** (expand/contract) because pods roll gradually:
   - Expand: add nullable columns or columns with defaults; add tables; add indexes `CONCURRENTLY` (in a separate migration with `transaction_per_migration` and `op.execute("COMMIT")` guard, or with `with op.get_context().autocommit_block()`).
   - Migrate data: a Temporal maintenance workflow or batched migration (≤ 5,000 rows per batch) for large tables, never a single giant `UPDATE`.
   - Contract: drop columns or tighten constraints only in a later release after code no longer uses them.
4. `NOT NULL` on existing large tables: add `CHECK (...) NOT VALID`, then `VALIDATE CONSTRAINT`, then `SET NOT NULL`.
5. Downgrades are written for every migration but are only used in development; production rolls forward.
6. No migration may call external services or depend on application settings other than the DSN.
7. Seed data (system roles, plans, platform built-in tool servers, platform sandbox templates) is applied by `ar_domain.seed.apply()` in the `migrate` job after `upgrade head`; it is idempotent (upserts by natural key).

## 3. Initial revision plan

| Rev | Name | Content | Plan task |
|---|---|---|---|
| 0001 | `extensions_and_helpers` | extensions, `set_updated_at()`, `app_tenant_id()`, role grants | M1-T02 |
| 0002 | `identity_core` | §1 tables | M1-T03 |
| 0003 | `audit_events` | §15 `audit_events` + append-only trigger | M1-T05 |
| 0004 | `events_core` | §17 tables | M1-T06 |
| 0005 | `secrets` | §2 tables + `fk_idp_secret` | M1-T07 |
| 0006 | `models` | §3 tables | M2-T01 |
| 0007 | `usage` | §15 `usage_events`, `usage_daily`, `quotas` | M2-T02 |
| 0008 | `agents` | §4 tables | M2-T05 |
| 0009 | `conversations_runs` | §5 tables | M2-T06 |
| 0010 | `files` | §11 table + `fk_agents_avatar` | M2-T07 |
| 0011 | `tools` | §6 tables + `fk_tool_calls_result` | M4-T01 |
| 0012 | `policy_approvals` | §7 tables + `fk_tool_calls_approval` | M5-T01 |
| 0013 | `sandboxes` | §10 tables + `fk_sandboxes_snapshot` | M6-T01 |
| 0014 | `knowledge` | §8 tables (incl. `chunk_embeddings`, its RLS policy, the GIN `tsv`/`acl` indexes and the five per-dimension partial HNSW indexes) + `fk_documents_raw`, `fk_documents_parsed` | M7-T01 |
| 0015 | `memory` | §9 table | M8-T01 |
| 0016 | `skills` | §12 tables | M9-T02 |
| 0017 | `routines` | §13 tables + `fk_runs_routine`, `fk_sa_routine` | M10-T01 |
| 0018 | `channels` | §14 tables | M11-T01 |
| 0019 | `evals` | §16 tables | M13-T03 |
| 0020 | `content_packs` | §20 tables | M3-T09 |
| 0021 | `reviews_signoffs` | §21 tables | M5-T08 |
| 0022 | `sod_constraints` | §21 `sod_constraints` (split so M5-T09 owns the constraint seed) | M5-T09 |
| 0023 | `m14_records` | §22–§28 tables, RLS, immutability triggers, `fk_run_records_evidence` and `fk_guest_totp_secret`. One revision keeps a single Alembic head (OQ-47). | M13-T07, M14-T08–T13 |
| 0024 | `conversation_model` | Nullable `conversations.model_alias` so a chat can pick a model without a new agent version. | M21 |
| 0025 | `service_connections` | `service_connections`, `data_connections.dsn_ciphertext`, and last-error columns on the tool registry. RLS and grants ship in the same revision. | M23 |
| 0026 | `library_documents` | `library_documents`, `document_checks`, `document_comparisons`, `document_rewrites`. RLS and grants ship in the same revision. | M24 |
| 0027 | `embedding_model` | Nullable `knowledge_collections.embedding_model`. The live path stores the real model id here. Existing rows stay null and keep working. | M25 |
| 0028 | `connector_catalog` | `connector_installs`, `oauth_states`, `named_secrets`. Nullable `credential_grants.secret_ref_id` plus access and refresh ciphertext. RLS and grants ship in the same revision. | M26 |
| 0029 | `orchestration` | Nullable `runs.checkpoint` and `runs.workspace_ref`. `human_questions` with RLS, grants, and the updated-at trigger. | M28 |
| 0030 | `agent_exposure` | `agent_api_keys`, `agent_api_idempotency`, `agent_api_grants`, `a2a_tasks`. RLS, grants, and updated-at triggers. | M29 |
| 0032 | `model_request_options` | Nullable `models.request_options` for provider-specific chat parameters merged into every call. The column has a default, so older code keeps working. | M32 |
| 0033 | `durability` | `file_blobs`, `workspace_files`, `job_progress`, `a2a_push_configs`. RLS, grants and updated-at triggers. `file_blobs` stopped being written with M38b-T13 (bytes are in the object store, rows in `files`); a later revision drops it (OQ-112). Caps are applied in the flush, not as table checks. | M35 |
| 0034 | `clear_tool_hash_vectors` | Sets `tool_versions.embedding` to NULL. The values were computed from a hash of the description. Nothing reads or writes the column now; a later revision drops it and its index (OQ-106). Forward-only. | M38a |
| 0038 | `stage5_files_judgements` | Nullable `library_documents.object_key` and `document_chunks.embedding_model_id`. Append-only `rule_sets` and `judgements`, with RLS and grants. | Stage 5 |
| 0050 | `assistant_sample_knowledge` | Data only. Publishes the seeded assistant again with `general.sample_table`, the three saved-query tools and `knowledge.search`. An assistant an administrator has published since is left alone. Downgrade publishes a version without them. | OQ-146 |
| 0051 | `saved_queries` | Append-only `saved_queries` with RLS and grants. Adds `saved_query` to the `review_queues.subject_type` check. | OQ-146 |
| 0052 | `builtin_agents_no_owner` | Data only. Sets `agents.owner_user_id` to NULL for the built-in agents (`assistant`, `builder`) in every tenant; agents people built keep their owner. The column was already nullable. Forward-only: the earlier owner is not recorded, so downgrade leaves the rows as they are. | OQ-145 |
| 0053 | `assistant_without_checkpoint` | Data only. Publishes the seeded assistant again without the `session.checkpoint` grant, which only development and CI installs were seeded with. An assistant an administrator has published since, and a grant of the whole server, are left alone. Downgrade publishes a version with the grant back. | OQ-148 |
| 0054 | `assistant_run_budget` | Data only. Publishes the seeded assistant again with the new default for each `budget` value that is still what the seed used to write: `max_tokens` 16000 to 80000, `max_steps` 8 to 16, `max_tool_calls` 8 to 16, `max_wall_clock_s` 120 to 600, `max_cost_micros` 1000000 to 4000000. Each value is checked on its own, so one an administrator changed stays while the others move. An assistant an administrator has published since is left alone. Downgrade publishes a version with the old values back, value by value. | OQ-149 |
| 0055 | `document_tasks` | Restrictive `library_reader` on `library_documents` (owner, or a collection reader of the same bytes) and unique `uq_files_durable_sha` on durable files. A row with no owner takes `files.owner_user_id` for the same hash (there is no `created_by` on `files` or `library_documents`), else the `tenant_admin`, else the earliest user in the tenant, and `owner_user_id` is NOT NULL. Downgrade drops the policy and the index. The column stays NOT NULL, as revision 0026 created it. | document tasks |
| 0056 | `assistant_source_only` | Data only. Publishes the seeded assistant again with one sentence added to its instructions: include only what a source states and what the person asked for, and add no rating, score or assessment of its own unless asked. Only a version the seed or an earlier revision of this kind published is changed; one an administrator published is left alone. Downgrade publishes a version without the sentence |
| 0059 | `eval_run_options` | Expand only. `eval_runs` gains `tags text[]` and `mock_all_tools boolean`, both with defaults, so the worker that carries a run out reads what the run was asked to do. Downgrade drops the two columns |
| 0060 | `one_upload_per_content` | `uq_files_durable_sha` covers `kind = 'upload'` only. A file an agent writes may hold the same bytes as another; with the wider index the second could not be saved. No data change. Downgrade restores the wider index and fails if two agent-written files share their bytes |
| 0061 | `routine_event_deliveries` | `routine_events.detail` (`jsonb`, default `{}`): what happened to each delivery of the event (sent, failed and why, waiting for its owner, refused). It was kept only in the process that completed the event. Expand only. Downgrade drops the column |
| 0062 | `document_revisions` | New table `document_revisions`: one row per version of a knowledge document a sync fetched, pointing at the `files` row that holds its bytes, with what was measured on the fetch. Tenant RLS and grants in the same revision. Expand only; downgrade drops the table and leaves the files |
| 0063 | `routine_budget_default` | Data only. A routine's budget is now applied as a ceiling under its agent's, so every routine that still holds the old default (8 steps, 4 tool calls, 8,000 tokens, 300 s) or an empty budget is given the run default, which adds no limit. A budget a person set is left and takes effect. Downgrade puts the old default back on rows that hold the new one |
| 0064 | `message_tool_calls` | `messages.tool_calls` so a reply keeps the calls that produced it |
| 0065 | `no_fake_providers` | Deletes providers of kind `fake` with their models and aliases, and narrows the kind check. Downgrade restores the wider check and does not restore the deleted rows |
| 0066 | `document_extractions` | New table `document_extractions`: one row per extraction of a document against a schema, with the per-field result. Tenant RLS and grants in the same revision. Expand only; downgrade drops the table |
| 0067 | `token_exchange_kind` | `service_connections.kind` may be `token_exchange`. Downgrade deletes rows of that kind and restores the previous check |
| 0068 | `resource_settings` | New table `resource_settings`: one version of a settings document checked against a JSON Schema. Tenant RLS and grants in the same revision. Expand only; downgrade drops the table |
| 0069 | `extension_row_versions` | Add `version` and `reason` to `extension_rows`. New append-only table `extension_row_versions`. Tenant RLS and grants in the same revision. Downgrade drops the history table and the two columns |
| 0070 | `webhook_secret_optional` | `outbound_webhooks.secret_ref_id` may be null. The signing secret stays in the named secret. Downgrade refuses while a webhook has no reference |
| 0071 | `approval_origin_optional` | `approvals.run_id`, `agent_id` and `tool_call_id` may be null so a system review is stored. A webhook redelivery may share the original event id. Downgrade refuses while one of those approval ids is empty |
| 0072 | `service_users` | `users.kind` is `person` or `service`. Each service account has a user of the same id. Downgrade refuses while one of those users owns a row |
| 0073 | `extraction_status` | `document_extractions.status`. Existing rows are `done`. Downgrade drops the column |
| 0074 | `tool_call_retrieval` | Nullable `tool_calls.retrieval`: the passage and document ids a search returned, with score, query and rank. No passage text. Downgrade drops the column |
| 0073 | `service_users` | `users.kind` (`person` or `service`), and a user row for each service account, so what a service account creates has an owner. Downgrade refuses while a service user owns a file, a conversation or a run |
| 0076 | `eval_run_cases` | Expand only. `eval_runs` gains `case_ids uuid[] NOT NULL DEFAULT '{}'`: the cases a run is limited to, so one answer can be checked again; empty runs every case. Downgrade drops the column |

Deferred foreign keys that reference tables created in later revisions are added in the later revision (listed in the Content column above). Revision 0022 only creates `sod_constraints`; `review_queues`, `review_items` and `signoffs` are revision 0021. M5-T09 depends on 0021 and adds 0022.

## 4. Partitioning roadmap

v1 tables are unpartitioned. When `messages`, `run_events`, `usage_events` or `audit_events` exceed ~200 M rows, convert to monthly range partitions on `created_at`/`occurred_at` using a new table + backfill + swap (documented runbook in [07-ops/runbooks.md](../07-ops/runbooks.md#rb-12-partition-a-large-table)). See [open-questions](../open-questions.md) OQ-07.

## 5. Testing migrations

- `tests/integration/test_migrations.py`: upgrade from empty to head, downgrade to base, upgrade again (dev DB container).
- `test_models_match_schema`: after `upgrade head`, `alembic check` reports no diff.
- RLS tests from [rls.md](rls.md) §5.

## 6. Pack schemas

Stage 8 records the single Alembic head: revision `0038` (`20261110_0038_stage5_files_judgements`). `alembic heads` returns that revision and no other. Core history stays a single line (revisions 0001–0034 and anything added after). A solution pack does not append to that line. Each pack ships its own Alembic environment created with `ar_domain.packs.alembic_env` ([spec 21 §6](../03-specs/21-records-governance.md#6-pack-extension-points), [ADR-0023](../02-architecture/adr/ADR-0023-pack-extensions.md), [OQ-28](../open-questions.md)). Revision `0031` drops a retired pack schema and its version table when they are present, and it is a no-op when they are not. `alembic heads` for the core environment must still return one head. No pack ships in this tree.
