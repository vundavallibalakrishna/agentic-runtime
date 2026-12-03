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
7. A migration inserts no rows. Plans, system roles, the tenant, its first admin and the built-in agents are written by `ar_domain.bootstrap`, which the install runs after `migrate` and which changes nothing on a second run ([compose](../07-ops/compose.md#3b-first-install-on-a-server)).

## 3. Revisions

| Rev | Name | Content |
|---|---|---|
| 0100 | `baseline` | The whole schema: extensions, helper functions, every table, row-level security and its policies, triggers, grants, and the foreign keys between tables that point at each other |

The platform had 77 revisions (0001 to 0076) before its first install. None was ever deployed, so on 3 December 2026 they were folded into `0100` ([OQ-224](../open-questions.md)). The tables come from the models. The functions, policies, triggers and grants were read from a database built by the old chain. `scripts/compare_schemas.py` compares two databases object by object and showed the same 3,759 objects in both. Three things were left out on purpose: twelve tables in a schema `records_pack` that no code read, the two trigger functions that guarded them, and one check constraint on `documents` that now carries the name its model gives it.

A database made by a revision before `0100` cannot be upgraded. Recreate it (`make reset-db`, or remove the Compose volumes). New changes are revisions after `0100`, one line, and follow section 2.

## 4. Partitioning roadmap

v1 tables are unpartitioned. When `messages`, `run_events`, `usage_events` or `audit_events` exceed ~200 M rows, convert to monthly range partitions on `created_at`/`occurred_at` using a new table + backfill + swap (documented runbook in [07-ops/runbooks.md](../07-ops/runbooks.md#rb-12-partition-a-large-table)). See [open-questions](../open-questions.md) OQ-07.

## 5. Testing migrations

- `tests/integration/test_migrations.py`: upgrade from empty to head, downgrade to base, upgrade again (dev DB container).
- `test_models_match_schema`: after `upgrade head`, `alembic check` reports no diff.
- RLS tests from [rls.md](rls.md) §5.

## 6. Pack schemas

Core history is one line with one head, and `alembic heads` returns that revision and no other. A solution pack does not append to that line. Each pack ships its own Alembic environment created with `ar_domain.packs.alembic_env` ([spec 21 §6](../03-specs/21-records-governance.md#6-pack-extension-points), [ADR-0023](../02-architecture/adr/ADR-0023-pack-extensions.md), [OQ-28](../open-questions.md)). No pack ships tables in this tree.
