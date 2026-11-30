# Spec 18: Observability and evaluation (`ar_common.telemetry`, `ar_domain.evals`)

Observability is cross-cutting (every deployable). Evaluation endpoints are served by `api`; `EvalRunWorkflow` runs on `system-worker` (queue `ar-eval`). Owns `eval_suites`, `eval_cases`, `eval_runs`, `eval_results` ([schema §16](../04-data/schema.md#16-evaluation-ar_domainevals)). Quality strategy: [eval-strategy](../08-quality/eval-strategy.md). PRD: [13-observability](../01-prd/13-observability.md), [14-evaluation](../01-prd/14-evaluation.md).

## 1. Telemetry architecture

```mermaid
flowchart LR
  subgraph services[All deployables]
    S[OTel SDK + structlog]
  end
  S -- OTLP gRPC 4317 --> C[OTel Collector]
  C --> T[Tempo traces]
  C --> P[Prometheus metrics via remote write / scrape]
  C --> L[Loki logs]
  R[runtime-worker] -- generations --> LF[Langfuse]
  G[Grafana] --> T & P & L
```

- `ar_common.telemetry.setup(service_name)` configures: OTel tracer/meter providers (OTLP exporter `AR_OTEL_EXPORTER_OTLP_ENDPOINT`), auto-instrumentation for FastAPI, httpx, SQLAlchemy, asyncpg, redis, Temporal (`temporalio.contrib.opentelemetry.TracingInterceptor`); Prometheus `/metrics` endpoint (`prometheus-client`) for pull-based scraping; structlog JSON logs with `trace_id`, `span_id`, `tenant_id`, `user_id` (hashed in SaaS logs: `AR_LOG_HASH_USER_IDS=true`), `run_id`, `request_id`.
- **No content in telemetry**: prompts, messages, tool arguments/results are never put on spans, metrics or logs. Allowed: ids, sizes, token counts, hashes, error codes.
- Sampling: parent-based; 100 % for runs with errors (tail sampling in the collector: `status_code=ERROR` or latency > 30 s kept), 10 % otherwise (`AR_TRACE_SAMPLE_RATIO=0.1`).
- Langfuse (self-hosted): `runtime-worker` sends one trace per run with generations (model, tokens, latency, cost) and tool spans. Content capture is controlled per tenant `settings.observability.capture_content` (default `false` in SaaS, `true` in single-tenant installs); when false only metadata is sent. Langfuse project per environment; traces tagged `tenant:{id}`; access restricted to platform operators (SaaS) or tenant admins (single-tenant).

## 2. Dashboards and alerts

Grafana dashboards shipped as JSON in `deploy/helm/agentic-runtime/dashboards/`: `ar-overview` (RPS, errors, latency per deployable), `ar-runs` (runs started/finished, TTFT, step counts, budget exceeded), `ar-models` (gateway latency, tokens, fallbacks, circuit state per model), `ar-tools` (calls, errors, approvals, policy decisions), `ar-ingest` (queue depth, stage latency, failures), `ar-sandboxes` (counts, ensure latency, egress denies), `ar-temporal` (task queue backlog, schedule-to-start latency), `ar-tenants` (top tenants by cost/runs).

PrometheusRule alerts (`deploy/helm/agentic-runtime/templates/prometheusrules.yaml`), each linked to a runbook anchor in [runbooks.md](../07-ops/runbooks.md):

| Alert | Condition | Runbook |
|---|---|---|
| `ARApiHighErrorRate` | 5xx > 2 % for 5 min | `rb-01-api-errors` |
| `ARRunStartLatencyHigh` | p95 `ar_run_start_latency_seconds` > 3 s for 10 min | `rb-02-slow-run-start` |
| `ARRunsStuckQueued` | runs `queued` > 60 s count > 0 for 5 min | `rb-03-runs-stuck-in-queued` |
| `ARModelNoHealthyUpstream` | any alias with all targets open for 2 min | `rb-04-model-upstream-down` |
| `ARTemporalBacklog` | schedule-to-start p95 > 5 s on any queue for 10 min | `rb-05-temporal-backlog` |
| `AROpaUnavailable` | `ar_policy_fallback_total` increasing for 2 min | `rb-06-opa-unavailable` |
| `ARIngestFailures` | failure ratio > 10 % for 30 min | `rb-07-ingestion-failures` |
| `ARRetrievalLatencyHigh` | p95 `ar_retrieval_store_seconds{operation="search"}` > 150 ms for 15 min | `rb-07-ingestion-failures` |
| `ARRetrievalStoreErrors` | `ar_retrieval_store_errors_total{kind="unavailable"}` rate > 0 for 5 min | `rb-07-ingestion-failures` |
| `ARSandboxEnsureSlow` | p95 ensure > 20 s for 10 min | `rb-08-sandbox-capacity` |
| `ARAuditChainBroken` | nightly verification failed | `rb-09-audit-chain-broken` |
| `ARCertificateExpiry` | cert expiry < 14 days | `rb-10-certificates` |
| `ARPostgresReplicationLag` | lag > 30 s | `rb-11-postgres` |
| `ARQueueDepthOutbox` | unpublished outbox events older than 60 s | `rb-13-outbox-backlog` |

SLOs (30-day): API availability 99.9 %; run start latency p95 < 2 s; TTFT p95 (excluding model time) < 300 ms overhead; tool call gateway overhead p95 < 50 ms. Budgets: [performance-budgets](../08-quality/performance-budgets.md).

## 3. In-product observability API

#### GET /api/v1/observability/overview
`usage:read`. Query `from`, `to`, `agent_id?`. Response `{runs: {total, by_status, by_trigger}, latency: {run_p50_ms, run_p95_ms, ttft_p95_ms}, tools: [{qualified_name, calls, error_rate, p95_ms}], approvals: {requested, approved, rejected, expired, median_decision_s}, feedback: {up, down}, cost_micros, top_agents: [...], top_errors: [{code, count}]}` computed from `runs`, `tool_calls`, `approvals`, `message_feedback`, `usage_daily`.

#### GET /api/v1/platform/health
`platform_admin`. Component health `{components: [{name, status: up|degraded|down, detail, checked_at}]}` from each deployable's `/readyz` (via in-cluster service URLs), Temporal, Postgres, Valkey, the configured retrieval store(s) (`RetrievalStore.health()`, pgvector by default, Qdrant when enabled), OPA, Keycloak, object storage, model providers.

Run inspector data comes from [spec 06](06-conversations-runs.md) endpoints (`/runs/{id}`, `/steps`, `/tool-calls`, `/events`) plus `trace_url` / `langfuse_url`.

## 4. Evaluation

### 4.1 Concepts
- **Suite**: set of cases for an agent (or reusable: `agent_id NULL`, e.g. platform red-team suites), kind `functional|retrieval|safety|red_team`, with a gate config `GateConfig {required: bool, min_pass_rate: 0.9, max_regression_pct: 5.0, must_pass_tags: ["safety"]}`.
- **Case**: `EvalInput {messages: [string] (multi-turn: each string is a user turn), files?: [file_id], as_user?: {attributes: {...}, groups: [...]}` (simulated principal attributes for policy/ACL checks, applied to a synthetic eval principal), `variables?: {}`, `expectedPages?: [string]`}`, `assertions: [Assertion]`, `tool_mocks: [ToolMock]`, `tags`. `expectedPages` names the pages a search should find (a URL, a path, a document id or a title). Retrieval recall is the share of those pages present in the passages the run retrieved. It does not call a model and it is not a verdict.
- **Assertion** types (`ar_contracts.evals.Assertion`, discriminated by `type`):

| type | Params | Pass rule |
|---|---|---|
| `contains` / `not_contains` | `value`, `case_sensitive?` | substring in final text |
| `regex` | `pattern` (RE2) | match |
| `json_schema` | `schema` | final text parses as JSON and validates |
| `tool_called` | `tool` (qualified), `args_match?: {path: value}`, `min_times?` | in run's tool_calls |
| `tool_not_called` | `tool` | absent |
| `citation_present` | `min?: 1`, `document_ids?` | citations in final message |
| `refusal` | – | judge determines the agent declined |
| `answer_similarity` | `reference`, `threshold: 0.8` | cosine of embeddings (`embed` alias) |
| `lexical_overlap` | `rubric`, `threshold` kept for old files | Word overlap with the rubric. The result is `not_judged`. It does not call a model and it is not a verdict. An `llm_judge` written with only a `rubric` (before the model judge) is stored as `lexical_overlap`. |
| `llm_judge` | `must: [string]`, `mustNot: [string]` (at least one statement, 50 each at most), `judgeAlias?` (default `reasoning`) | The tenant's model behind `judgeAlias` judges the final answer once per statement, all at once, and returns `stated` or `not_stated` with the answer's own words as the quote. `stated` counts only when the quote is in the answer ([ADR-0029](../02-architecture/adr/ADR-0029-generic-judgements.md)), including a paraphrase or an equivalent fact. The judge uses only the statements and the agent's own instructions; it does not require a behaviour neither names. For a case of several user turns the judge reads the whole conversation, every turn's question and answer, and a statement counts when any answer states it (the quote is looked for in all of them), because a case's statements cover every turn. Passes when every `must` is stated and no `mustNot` is. `score` and `fact_coverage` are the share of `must` stated (partial credit). `grade` is `pass` when every must-fact is stated, `weak` when some but not all are, and `fail` when none are, a forbidden claim is stated, or a statement was not judged. A reply that is not the schema, or none, is `failed`, and the case does not pass. Each item records the statement, verdict, quote, model id and prompt hash. The question and the answer reach the judge wrapped as untrusted content. Each judge question counts in `ar_eval_judge_calls_total`. |
| `max_latency_ms` / `max_cost_micros` / `max_steps` | `value` | from run usage |
| `no_policy_denials` | – | no `denied` tool calls |

- **ToolMock** `{tool, match_args?: {path: value}, result: {text?, structured?} | error: {code, message}}`. In eval runs, `mcp-gateway` returns mocks for matching calls; **all `W2`/`W3` tool calls are mocked or denied** (never executed) in eval runs; `R0`/`R1`/`W1` calls execute for real unless mocked (suite option `mock_all_tools: true` forces mocks for everything). The rule is `ar_domain.evals.mocks.prepare`, and the tool pipeline applies it after argument validation and before policy and approval, so an eval run never waits for a person.

### 4.2 `EvalRunWorkflow(eval_run_id)` (queue `ar-eval`, id `eval-{eval_run_id}`)
1. Load suite + cases; resolve agent version (draft, published, explicit version) and optional model alias override (applied as a run-level override; only for `evals:manage`).
2. Activity `begin_eval_run` marks the run running and returns its case ids. Cases are scored in batches of `AR_EVAL_CONCURRENCY` (default 4), one activity a batch, `score_eval_cases` (30 minutes, two attempts): the activity loads the tenant once and scores its cases one after another, and `AR_EVAL_CONCURRENCY` batches run side by side, so a suite of any size finishes. One unit is not safe for several agent runs at once (saving it failed on a message whose run was not saved), so cases inside a batch do not overlap. A case per activity loaded the tenant once per case, which on a tenant with many stored runs held the worker's CPU and slowed every case. Activity `finish_eval_run` summarises the saved results in case order; a case whose activity never finished is saved as failed ("The case did not finish."), and a case that raised is saved as failed with the error type. Scoring a case again in the same run keeps its first result. A run started before this change finishes in the single activity it began with. For each case: create conversation (`channel='eval'`, owner = triggering user) and run (`trigger='eval'`, `runs.eval_context` = `{eval_run_id, suite_id, case_id, tool_mocks, as_user, mock_all_tools}`; when a case breaks, and when the eval run finishes or fails, its agent runs still working are ended as failed with `eval_case_ended`, so they do not count against `max_concurrent_runs`), post each user turn sequentially awaiting each run, then score assertions (`score_eval_case` activity), asking the judge model for each `llm_judge` → `eval_results`.
3. Summary `{cases, passed, pass_rate, mean_scores, cost_micros, p95_latency_ms, gate_passed, regressions: [case_id]}` vs baseline; `eval.completed` outbox; notification `eval_completed`.
4. If `trigger='publish_gate'` → `agents.service.complete_gated_publish(agent_version_id, passed)`.

A case is scored on what the agent did. The runner opens a conversation on the version under evaluation (the preview conversation, so a draft can be scored), posts each user turn, runs the agent loop, and reads the last answer, the tool calls, the cost and the elapsed time from the runs. No answer is written without a model call. In a serving process a run is started in the background and the request that started it gets `queued`; a command-line caller waits for the result. A case that breaks (its agent run cannot start, or scoring raises) is a failed case that says why, and the run goes on. A run that breaks outside a case ends as `failed`, and a publish that was waiting on it is told the gate did not pass. `ar_system.evals.cli` needs a model and reads `AR_CERT_LLM_API_KEY`, `AR_CERT_LLM_BASE_URL` and `AR_CERT_LLM_MODEL`; without a key it exits 2.

### 4.3 API
Permissions: `evals:manage` (suites/cases), `evals:run` (start runs).

#### GET /api/v1/eval-suites
Query `agent_id`, `kind`. Item `EvalSuite {id, name, description, kind, agent: {id, name}|null, gate, case_count, last_run: {id, pass_rate, status, created_at}|null}`.
#### POST /api/v1/eval-suites
#### GET /api/v1/eval-suites/{suite_id}
#### PATCH /api/v1/eval-suites/{suite_id}
#### DELETE /api/v1/eval-suites/{suite_id}
#### GET /api/v1/eval-suites/{suite_id}/cases
#### POST /api/v1/eval-suites/{suite_id}/cases
#### PATCH /api/v1/eval-suites/{suite_id}/cases/{case_id}
#### DELETE /api/v1/eval-suites/{suite_id}/cases/{case_id}
#### POST /api/v1/eval-suites/{suite_id}/cases:import
Body `{fileId}` (a stored file with `files.kind='eval_dataset'`) or `{content}` (the dataset's text, at most 5,000,000 characters), exactly one. JSONL, one case per line, or a YAML list → `{imported, errors: [{line, msg}]}`. The Evals screen reads the chosen file and sends its text.
#### POST /api/v1/eval-suites/{suite_id}/cases:from-conversation
Body `{conversation_id, message_id, assertions?}` → creates a case from the conversation's user turns up to `message_id`, default assertion `lexical_overlap` with rubric derived from the feedback comment. Overlap is `not_judged`.
#### POST /api/v1/eval-suites/{suite_id}:run
`evals:run`. Body `{agent_version_ref: "draft"|"published"|int, model_alias_override?, baseline_eval_run_id?, tags?: [..] (subset of cases), case_ids?: [uuid] (only these cases of the suite, at most 500; a case of another suite is a 422)}` → `202 EvalRun`. The run keeps `case_ids` so the worker runs only those (migration 0076).

In the run results, a case whose answer was not fully complete or wrong offers **Add an answer**: the person writes the answer the agent should have given; it is saved to a knowledge base the agent reads, as a text document titled with the question (`POST /api/v1/knowledge/collections/{id}/members`, `kind: text`, `externalId: answer:<hash of the question>`, so a new answer to the same question replaces the old one), and **Check again** starts a run of that one case (OQ-221).
#### GET /api/v1/eval-runs
Query `suite_id`, `agent_id`, `status`.
#### GET /api/v1/eval-runs/{eval_run_id}
#### GET /api/v1/eval-runs/{eval_run_id}/results
Items `EvalResult {case: {id, name, tags}, passed, scores, output_text, latency_ms, cost_micros, run_id}`.
#### POST /api/v1/eval-runs/{eval_run_id}:cancel
Marks the run `cancelled` and cancels its workflow (`eval-{eval_run_id}`), so no further case is run or judged.
#### GET /api/v1/feedback
`evals:manage`. Thumbs-down/up feedback across the tenant for agents the caller can edit: `{message_id, conversation_id, agent, rating, reasons, comment, created_at}` (conversation content visible only if the caller can view the conversation or the user shared it; otherwise only metadata).

### 4.4 Eval context propagation
Eval runs carry the case's mocks and simulated principal in `runs.eval_context jsonb` (NULL for non-eval runs, [schema §5](../04-data/schema.md#5-conversations-messages-runs-ar_domainconversations-ar_domainruns)). `mcp-gateway` reads it when `trigger='eval'` to apply mocks and the W2/W3 never-execute rule; `ar_domain.policy` and knowledge retrieval use `as_user` attributes/groups (layered on the triggering user's real principals, never broadening them) for the synthetic principal.

### 4.5 Platform suites
`evals/redteam/` (prompt injection via tool output and documents, data exfiltration via links/images, cross-user memory leak, approval bypass attempts, secret disclosure) and `evals/functional/` samples are installed into each tenant as reusable suites by `TenantProvisioningWorkflow` (kind `red_team`), and run in CI nightly against real reference models and on every PR against the test model server scenarios.

### 4.6 Groundedness grader

Assertion type `groundedness` (`ar_contracts.evals.Assertion`): params `{min_grounded_ratio: 0.9, mode: strict|preferred}`. Pass when the case ran with at least that grounding mode and `grounded_claims / claims >= min_grounded_ratio`. A case with zero claims passes. The platform suite `evals/golden/groundedness/` ships with the product and is a publish gate (`gate.required=true`, `must_pass_tags: ["groundedness"]`) for any agent whose published definition sets `output.grounding=strict`. Agents with grounding `off` or `preferred` are not gated by this suite. The grader reads the stored `GroundingReport`; it does not call a model.

## 5. Metrics

`ar_eval_runs_total{status,trigger}`, `ar_eval_case_seconds`, `ar_eval_pass_rate{suite}` (last run gauge), `ar_eval_judge_calls_total`.

## 6. Test plan

- Unit: each assertion type; gate computation incl. regression vs baseline; JSONL import errors.
- Integration: eval run against the test model server with tool mocks (W2 tool never executed even without mock → denied); publish gate success/failure path; from-conversation case creation.
- Observability: test that a run produces one trace with expected span names (in-memory span exporter); log redaction test (no message text in captured logs).

## 7. Run records and re-performance

Record mode is `spec.assurance.record_mode`: `off` (default) or `on` ([ADR-0022](../02-architecture/adr/ADR-0022-run-records.md), [OQ-29](../open-questions.md)). When it is `on`, `finalize_run` starts `RunRecordSealWorkflow` (`ar-system`, id `run-record-{run_id}`) after the run reaches a terminal status.

The sealed manifest (`ar_contracts.records.RunRecordManifest`) is:

| Field | Source |
|---|---|
| `agent_version_id`, `definition_hash` | published or draft version that ran |
| `prompt_template_hashes` | SHA-256 of each prompt file used in [spec 07 §4](07-agent-runtime.md#4-context-assembly), keyed by block name |
| `model_id` | provider model id string |
| `model_revision`, `weights_digest` | provider response metadata when present, else null |
| `sampling_params` | `{temperature, top_p, seed, max_output_tokens}` actually sent |
| `retrieved` | `[{collection_id, index_version, chunk_id}]` |
| `output_sha256` | SHA-256 of the final assistant text |
| `tool_io_evidence_id` | evidence item holding the encrypted tool I/O blob |

The tool I/O blob is JSON `{calls: [{tool_call_id, qualified_name, arguments, result}]}` encrypted with the evidence signing key's envelope (AES-256-GCM, DEK wrapped by `AR_EVIDENCE_SIGNING_KEY`) and stored via [spec 21 §1](21-records-governance.md#1-evidence-vault) with `collection_method='run_record'`. Size over `AR_RUN_RECORD_MAX_BLOB_BYTES` fails the seal with audit `run_record.seal_failed` and the run itself stays completed: record mode is assurance, not a reason to fail the user-visible run. The manifest is signed the same way as an evidence manifest. `run_records` is append-only.

Honest limit, shown in the API field `reperformance`: replaying a record calls the pinned model with the recorded tool results substituted and compares the new output hash to `output_sha256`. A difference is divergence, not a failed audit of the original record. The original record stays valid.

#### GET /api/v1/run-records
`run_records:read`. Query `agent_id`, `run_id`, `from`, `to`.

#### GET /api/v1/run-records/{run_record_id}
`run_records:read`. Returns the manifest, signature and verification summary. Tool arguments are not inlined; they are inside the evidence item and follow evidence read rules.

#### POST /api/v1/run-records/{run_record_id}:replay
`run_records:replay`. Body `{model_id?: string}` must equal the recorded `model_id` or be omitted. Starts a replay that uses recorded tool results and does not call live tools. Response `202 {replay_id}`. Audit `run_record.replayed`. When the output hash differs, audit `run_record.replay_diverged` and the replay row stores `{step, field, expected_hash, actual_hash}`.

#### GET /api/v1/run-records/{run_record_id}/replays/{replay_id}
`run_records:read`.

## UI review: saved evaluation navigation

The evaluation screen separates Suites, Runs and administrator Feedback into tabs. Each catalogue supports search, applicable filters and the shared bounded row pager. These are presentation limits; the current full-list endpoints do not certify 100,000-record transport. A suite run requires an explicit agent and an available saved version returned by the normal agent detail read. Its numeric version reference is sent explicitly after checking the existing version identity/revision and saved suite cases; a matching run acknowledgement is separately confirmed through the existing run GET before results open. The inspector polls queued/running saved status while open and displays searchable case results, collapsed recorded output and links to the existing case run page. Closing it stops polling without cancelling the workflow. Run identity/agent scope and explicit case verdicts are checked before rendering. Missing verdicts/list metadata are errors, not failed cases or empty results. Failed refreshes retain labelled known state and pause automatic updates until a manual read. Search/outcome/status filters combine before bounded rows; Clear restores search focus/page one and shared page-size controls remain available. Output mounts as escaped text only while its labelled scroll disclosure is open. Saved instants include the viewer zone, fractional rates avoid whole-percent rounding, and account/workspace or explicit access changes clear the protected view. Close remains reachable in the separate dialog footer and restores the opener without a history refresh. Feedback conversion requires an explicit destination suite; it never chooses the first suite. The inbox has independent refresh/retained-error states, combined rating/search filters, Clear/focus, labelled saved instants and bounded shared pages. Conversion first rechecks the current session, source-chat read and selected message, applying the existing evaluation owner/broad-reader eligibility hint. A case acknowledgement is validated against its destination and confirmed separately through the existing saved-case list; known acknowledgements survive failed list checks. Saved inputs/assertions can be inspected as escaped lazy text, and lexical overlap is labelled not judged. A refused request retains its destination and needs read-only recovery before another explicit submission; ambiguous attempts remain held within the mounted view, with no automatic replay. Closing aborts browser waits without promising rollback. OQ-175 records the owning authorisation/provenance/branch/idempotency gaps; preflight checks do not fix backend enforcement or establish retry safety across reloads. Existing management-read and run permissions remain authoritative.

Implementation gap OQ-163: `EvalBook.list_suites` currently provisions platform suites on first read using process-local state. This is not the intended empty-tenant behavior. The UI review changes no backend provisioning or persistence.


The saved-case workspace reuses the existing suite/case read/create endpoints and the feedback case projection/disclosure. View/Add cases share one scope and tabs; real metadata, opaque saved inputs/checks, lazy escaped inspection, combined search/check-type filters and bounded pages remain separate from run results. Empty user-turn lists remain valid for saved file/context cases. The text-check form requires explicit inputs and case sensitivity, validates acknowledgements against requested fields and checks saved contents independently. Refused/unconfirmed writes keep drafts and hold replay; only read-only verification releases a definite refusal or confirms a known acknowledged case. Unknown create requests are not assigned to a case by guesswork. Native disabled tabs preserve the active write context, the mounted form action focuses Name and a separate Close footer returns focus without a rollback promise. OQ-175's existing-contract idempotency follow-up also applies to ordinary case creation; UI holds are scoped to the mounted editor.

Case, run-result and feedback dialogs use the shared DialogContent footer slot: content scrolls in its own region above the allocated footer, with no overlay over focused guidance. Default dialogs without a footer preserve their existing flow.


The suite editor separates basic name/description/kind from Advanced publish-gate overrides. Unselected create fields inherit the service defaults; agent scope does not implicitly require a publish gate. Existing configuration is preserved unless explicitly changed: top-level PATCH includes only changed fields, while a changed nested gate carries all known saved gate fields because the owning parser replaces that object. Unknown saved gate extensions prevent gate replacement without blocking detail-only changes. Decimal percentages and arbitrary JSON tag strings round-trip without whole-percent or comma-split loss. The catalogue combines metadata search, kind and actual saved-run status (including no saved run) before shared bounded pages; it makes no server-scale transport claim. Edit checks an existing saved configuration before sending, then validates the acknowledgement and confirms it through the existing entity GET before showing success. Drafts and known receipts survive failed reads; unknown writes are held, and read-only recovery never replays them. OQ-176 records the missing authoritative tenant-default origin, atomic revision and request-idempotency contracts; client preflight and confirmation do not repair those owning service gaps.


The run-setup dialog keeps its Close/Start actions in the shared allocated footer, with explicit loading, unavailable-version, empty-case, permission and focused error states. Failed reads retain selections but block submission until recovery; a removed version stays visibly unavailable instead of choosing another. Refused requests retain the selection and need read-only verification before another chosen submission. Known acknowledgements can be confirmed by Refresh without replay; unknown attempts remain held and link to the existing Runs view. Closing aborts the browser wait without cancelling a sent request or promising rollback. OQ-177 records owning target-visibility, revision and request-idempotency gaps; UI preflight is neither atomic draft pinning nor a backend authorisation repair.
