# Spec 10: Knowledge (`ar_domain.knowledge`, `ingest-worker`)

Endpoints served by `api`; ingestion runs on `ingest-worker` (`services/ingest`, package `ar_ingest`, queue `ar-ingest`); retrieval (`knowledge.search`) runs in-process in `mcp-gateway` and `runtime-worker` via `ar_domain.knowledge.retrieval`. Owns `knowledge_collections`, `knowledge_sources`, `documents`, `document_chunks`, `chunk_embeddings`, `ingestion_jobs` ([schema §8](../04-data/schema.md#8-knowledge-ar_domainknowledge)). Vector and lexical indexing goes through the `RetrievalStore` port (§6): the default `pgvector` adapter keeps everything in Postgres (§7); the optional `qdrant` adapter keeps vectors in Qdrant (§8). Decision: [ADR-0009](../02-architecture/adr/ADR-0009-retrieval-stores.md). PRD: [03-knowledge](../01-prd/03-knowledge.md).

## 1. Responsibilities

1. Collections and sources (upload, web, S3, SharePoint, Confluence, Google Drive, database, MCP resources) with schedules.
2. Ingestion: fetch → parse → chunk → (contextualise) → embed → index through the `RetrievalStore` port; incremental via cursors and `version_hash`; deletions.
3. ACL capture and sync (document-level principals) and enforcement **inside** the vector query.
4. Hybrid retrieval with rerank, answerability threshold, citations; late verification for `sensitivity='high'`.
5. Re-indexing (blue/green by `index_version`) when chunking or embedding model changes, and migration between retrieval backends (§9).

## 2. Access model

- Collection visibility (`private|team|tenant`) controls who can **see and bind** a collection. Managing a collection: creator, owner team leads, or `knowledge:manage`.
- Document access is decided per user by principals: `principals(user) = ["user:{id}", "tenant:*"] + ["group:{gid}" for each group] + ["team:{tid}" for each team]`.
- `acl_mode='source'`: `documents.acl_principals` come from the source system, mapped to platform principals (§5.3). `acl_mode='collection'`: principals derived from collection visibility (`tenant:*`, `team:{owner_team_id}`, or `user:{created_by}`).
- Retrieval always filters `tenant_id`, `collection_id ∈ bound & visible collections`, and `acl ∩ principals ≠ ∅`, plus `classification ≤ user clearance`.

## 3. Public API

#### GET /api/v1/knowledge/collections
`knowledge:read`. Visible collections. Item `KnowledgeCollection {id, slug, name, description, visibility, acl_mode, sensitivity, classification, embedding_alias, index_version, owner_team, stats: {documents, chunks, bytes, failed}, sources_count, last_sync_at, can_manage}`.

#### POST /api/v1/knowledge/collections
`knowledge:manage` (or team-scoped). Body `{slug, name, description?, visibility?, owner_team_id?, acl_mode?, sensitivity?, classification?, embedding_alias?, chunking?: {target_tokens: 128..2048, overlap_pct: 0..30, contextual: bool}}`. Creates the collection and an `upload` source named `uploads`. Optional `text_search_config: "simple"|"english"` (default `simple`, §7.3). Resolves `embedding_model_id` and its dimension (must be supported by the backend, §7.1, else `422 validation_failed` with detail `unsupported_embedding_dims`), sets `store_backend` from `AR_VECTOR_BACKEND` and calls `RetrievalStore.ensure_collection` to obtain `store_collection` (§6).

#### GET /api/v1/knowledge/collections/{collection_id}
#### PATCH /api/v1/knowledge/collections/{collection_id}
`{name?, description?, visibility?, owner_team_id?, sensitivity?, classification?}`. Changing `chunking` or `embedding_alias` is done via `:reindex`.
#### DELETE /api/v1/knowledge/collections/{collection_id}
409 if bound by a published agent version. Otherwise starts deletion (`DeleteDocumentWorkflow` per document in batches, then `RetrievalStore.drop_collection`) and returns `202`.

#### POST /api/v1/knowledge/collections/{collection_id}:reindex
Body `{embedding_alias?, chunking?, text_search_config?}`. Checks the settings (an `embedding_alias` is resolved and its model asked for one vector), saves an `ingestion_jobs` row (`kind` `reindex`, `status` `queued`), starts `ReindexCollectionWorkflow` (§4.5) on the ingest worker and returns `202 {job_id}` without reading or embedding anything. The collection row keeps its current settings and `index_version` until the workflow switches it; the settings asked for travel with the workflow. `409` while a re-index of the collection is queued or running; `503 unavailable` when no workflow engine is connected (nothing would run it); `422` for a `target_backend` other than the collection's own (moving to another vector store is §9, not a re-index). The job's `status`, `stats` (`seen`, `updated`, `failed`), `failures` and `error` say how it went ([OQ-210](../open-questions.md)).

#### GET /api/v1/knowledge/collections/{collection_id}/sources
#### POST /api/v1/knowledge/collections/{collection_id}/sources
Body `{name, kind, config: KnowledgeSourceConfig, secret_id?, data_connection_id?, sync_schedule?, acl_sync_schedule?}` ([definition-schema §5](../05-contracts/definition-schema.md#5-knowledgecollection-kind-knowledgecollection)). Creates Temporal Schedules `ks-sync-{source_id}` and `ks-acl-{source_id}` (overlap policy SKIP, timezone = tenant default). Triggers an initial full sync.

#### GET /api/v1/knowledge/sources/{source_id}
#### PATCH /api/v1/knowledge/sources/{source_id}
Updates config/schedules (schedules updated in Temporal).
#### DELETE /api/v1/knowledge/sources/{source_id}
Deletes schedules, then documents of the source (async, `202`).

#### POST /api/v1/knowledge/sources/{source_id}:test
Runs the connector's `check()` (credentials, reachability, sample listing of ≤ 5 items) → `{ok, sample: [{external_id, title}], error?}`.

#### POST /api/v1/knowledge/sources/{source_id}:sync
Body `{mode: "incremental"|"full"}`. Starts `SourceSyncWorkflow` (if one is running, returns its job). Response `202 {job_id}`.

#### POST /api/v1/knowledge/sources/{source_id}:pause
#### POST /api/v1/knowledge/sources/{source_id}:resume
Pause/unpause the Temporal schedules; `status`.

#### GET /api/v1/knowledge/collections/{collection_id}/documents
Query `q` (title trigram), `status`, `source_id`. Item `Document {id, title, uri, mime_type, size_bytes, status, error, source: {id, name, kind}, classification, acl_principal_count, source_modified_at, indexed_at}`. Only documents the caller can read are listed (managers see all with `can_read` flags).

#### POST /api/v1/knowledge/collections/{collection_id}/documents
Add uploaded files: body `{file_ids: [uuid] (≤ 100), acl_principals?: [..] (default per acl_mode)}`. Files must be `ready` and owned by the caller. Creates documents in the `uploads` source and starts `IngestDocumentWorkflow` for each. Response `202 {documents: [Document]}`, at once: the request stores the rows and hands them over; it does not read or index, and does not wait. A file already in the collection answers with the document it made (a removed one is brought back and indexed again), so the call is safe to repeat. Every document ends `indexed` or `failed` with a reason: the workflow writes the failure when its attempts are used up, and a scheduled sweep (`document-intake-sweep`, on the ingest worker) hands over again any document that is not final and has no work behind it, and fails one that stays that way (`AR_INGEST_STALE_S`, `AR_INGEST_MAX_AGE_S`). The ingest worker reads each file in a child process (`AR_INGEST_ACTIVITY_CONCURRENCY` at once), so a parser that crashes ends one attempt and not the worker.

#### GET /api/v1/knowledge/documents/{document_id}
Includes `summary`, `language`, `heading outline`, ingestion history (jobs touching it).

#### GET /api/v1/knowledge/documents/{document_id}/chunks
Managers only (debugging). Items `{id, ordinal, text, context_prefix, heading_path, page_from, page_to, token_count}`.

#### POST /api/v1/knowledge/documents/{document_id}:reingest
#### DELETE /api/v1/knowledge/documents/{document_id}
Uploads only (source-synced documents are deleted at the source); starts `DeleteDocumentWorkflow`.

#### GET /api/v1/knowledge/collections/{collection_id}/jobs
#### GET /api/v1/knowledge/jobs/{job_id}
`IngestionJob {id, kind, status, stats, error, triggered_by, started_at, finished_at, failures: [{document_id|external_id, error}] (≤ 100)}`.
#### POST /api/v1/knowledge/jobs/{job_id}:cancel

#### POST /api/v1/knowledge/search
`knowledge:read`. Retrieval playground as the caller. Body `{query, collection_ids: [uuid] (≥ 1), top_k?: ≤ AR_KNOWLEDGE_SEARCH_MAX_HITS (60), unset uses AR_KNOWLEDGE_TOP_K (16), debug?: bool}` → `{hits: [Hit], answerable: bool, debug?: {backend, dense: [...], lexical: [...], fused: [...], store_ms, rerank_ms, total_ms}}`. `Hit {document_id, chunk_id, collection_id, title, uri, snippet, score, rerank_score, similarity, page_from, page_to, heading_path, published_at?, modified_at?}`. `published_at` and `modified_at` (ISO dates) are present when the document says when it was written and changed (§4.2 step 2). `similarity` is the cosine between the question and the passage from the dense search (null for a passage found by words alone), so an unscored search can still say how close each passage is; the Knowledge screen shows it as a percentage when no rerank model scored the hits. Every search also returns `timingsMs`: milliseconds spent in each stage (`refresh`, reloading what other processes indexed; `prepare`; `embed`, the question's embedding; `store`, the hybrid query; `rerank`; `verify`, late access checks) and `total`. The same stages are `ar_knowledge_search_seconds{stage}` samples and one `knowledge_search_timed` log line per search, with no query or passage text, so a slow search says which stage was slow (the `knowledge.search` tool and automatic retrieval both go through it).

## 4. Ingestion workflows (`ingest-worker`)

### 4.1 `SourceSyncWorkflow(source_id, mode, job_id)` id `sync-{source_id}`
1. `start_job` (ingestion_jobs `running`).
2. Loop `list_changes(source_id, cursor, page_size=200)` (activity, heartbeat each page) → `ChangePage {items: [SourceItem{external_id, title, uri, mime_type, modified_at, version_hint, acl?: [ExternalPrincipal]}], deleted_external_ids, next_cursor, done}`.
3. For each item: `upsert_document_stub` (new or `version_hint` changed or `full`) → start child `IngestDocumentWorkflow` (max 16 concurrent children per sync; `AR_INGEST_SYNC_CONCURRENCY`). Unchanged → count.
4. Deletions: listed deletions → `DeleteDocumentWorkflow`; `full` mode: documents not seen → delete.
5. Save `cursor` after each page (resumable). `finish_job` with stats; `status='partially_failed'` if any child failed. `continue_as_new` every 50 pages.

### 4.2 `IngestDocumentWorkflow(document_id)` id `ingest-{document_id}`
Activities (each idempotent; retries 5×, 2 s→2 min, non-retryable `unsupported_format`, `too_large`, `access_denied`):
1. `fetch_raw` → stream to S3 `files(kind='knowledge_raw')`, compute `version_hash`; if equal to the indexed version → finish `unchanged`.
2. `parse` (Docling: PDF incl. OCR for scanned pages, DOCX, PPTX, XLSX (sheets → Markdown tables, ≤ 50k cells), HTML (boilerplate removal; text a block element such as a `<div>` holds directly is a paragraph like a `<p>`, while blocks of fewer than four words or mostly link text are left out), MD, TXT, CSV, EML/MSG, images via OCR) → Markdown with page anchors → `files(kind='knowledge_parsed')`. Max raw size 200 MiB (`AR_INGEST_MAX_BYTES`), max pages 2,000. The parse step also reads when the document says it was written and changed (`knowledge.dates`): for a web page the schema.org `datePublished` / `dateModified`, then the Open Graph `article:published_time` / `article:modified_time`, then the first `<time datetime>`; for a Word file its core properties; for a PDF its information dictionary. A page that names no modified date takes the sitemap's. The dates are kept in `documents.metadata` (`published_at`, `modified_at`) and `documents.source_modified_at`; nothing is guessed from the text, and a re-index reads them from the stored copy. Every passage shown to a model carries its document's date (`· published 3 July 2018`, or `· updated …` when only a modified date is known), so an old source reads as old. A page added to a collection by its address (`POST /api/v1/knowledge/collections/{id}/members`, kind `url` or `connection`) is read by the same HTML reader when the address returns HTML, and its `<title>` names it unless the caller gives a title.
3. `chunk`: heading-aware recursive splitter on Markdown; target `chunking.target_tokens` (tokenizer: `tiktoken` `o200k_base` approximation), overlap %, never split tables/code blocks below 1.5× target; records `heading_path`, page range. Neighbouring passages are then joined while together they stay within the target, so short sections (a case study, a product sheet) are not a passage a sentence: each joined section keeps its heading as a line of the text, and the passage is filed under the headings its sections share. A section whose heading is a question (ends in `?`) and holds at least 16 tokens keeps a passage of its own, so a page or document of questions and answers is one answer a passage. The parsed Markdown writes a heading once where its section starts and a page anchor where the page changes; only an item's own words are text (the parser's names for pictures and groups are not). Before the split, a blank-line block whose normalised text already appears in at least `chunking.repeated_block_share` of the collection's documents (default `AR_KNOWLEDGE_REPEATED_BLOCK_SHARE`, 0.3; 0 disables it) and is at least `repeated_block_min_chars` characters (default 80) is dropped. The count is `documents.repeated_blocks_dropped` and the collection stat `repeated_blocks`. The block itself is not stored again. A collection of one document drops nothing. A re-index sees the version still in use, so every document is filtered against the same corpus.
4. `contextualise`: the embedded text and the lexical text of each passage are the document title, the heading path (the parser's section breadcrumb) and the passage. The stored passage text stays the passage itself, so a reader is not shown the prefix. `chunking.contextual` no longer pastes the first 400 characters of the document in front of every passage. The shape of that text is `INDEX_TEXT_VERSION` (`knowledge.index_text`). A collection whose `chunking.index_text_version` is older is rebuilt by `ReindexCollectionWorkflow` the next time it is searched, when a workflow engine is connected; until the switch, search keeps using the version in place. Summary is always generated (used by `knowledge.get_document` and list views).
5. `embed`: dense via `model-gateway` `/v1/embeddings` (`embedding_alias`, batches of 64, text = `context_prefix + "\n" + heading_path + "\n" + text`); the lexical signal is derived by the adapter from the same text (pgvector: generated `tsvector`; qdrant: BM25 sparse vector).
6. `index`: in one database transaction insert `document_chunks` and call `RetrievalStore.upsert` with `IndexedChunk`s (§6.2) into the collection's `store_collection` at the current `index_version` (the pgvector adapter joins the transaction; the qdrant adapter writes right after commit, idempotently by chunk id, and the activity retries until both succeed); then `RetrievalStore.delete` the document's entries with `index_version_ne` = current and delete those `document_chunks`; set `status='indexed'`, `indexed_at`; update collection stats (debounced).
7. PII classification (optional, tenant feature `pii_redaction`): Presidio scan of parsed text; if PII density above threshold and collection classification < `confidential`, set document `classification='confidential'` and emit audit `document.classified`.

### 4.3 `AclSyncWorkflow(source_id)` id `acl-{source_id}`
Connector `list_acl_changes(cursor)` → per document new external principal set → map (§5.3) → if `acl_hash` changed: update `documents.acl_principals` and call `RetrievalStore.set_acl` for the document (pgvector: same transaction). Target freshness ≤ 10 min (schedule `*/10 * * * *` default). Group membership changes need no document update (resolved at query time).

### 4.4 `DeleteDocumentWorkflow(document_id)` id `del-doc-{document_id}`
`RetrievalStore.delete` by `document_id`, delete chunks, mark document `deleted`, delete raw/parsed files (S3), audit.

### 4.5 `ReindexCollectionWorkflow(collection_id, new_settings)` id `reindex-{collection_id}`
Input `{tenant_id, collection_id, job_id, target, actor_id}`, where `target` is the collection's `embedding_alias`, `embedding_model`, `embedding_model_id`, `store_collection` (new when the model's vector length differs), `text_search_config` and `chunking` as they will be after the switch. The workflow id allows one re-index of a collection at a time across API replicas. Blue/green, as activities on the ingest worker (`ar_domain.knowledge.reindexing`), each reading the rows it needs from the database first:

1. `reindex_prepare`: the job becomes `running`; the new version is `index_version + 1`; the documents are those the version in use holds (`status` `indexed`).
2. `reindex_documents`, one activity per batch of 20 documents, run one after another, heartbeating per document: each document is parsed again from its stored file (no refetch) and chunked and embedded with `target` into the new version. Only the new version's passages of that document are replaced, so a batch tried again ends in the same place and the version in use keeps its passages, vectors and document rows. A document whose stored file is missing or cannot be parsed is recorded in the job's `failures` and fails the re-index (switching without it would drop it from search).
3. `reindex_switch`: a document indexed by its own ingest while the re-index ran (which replaced only the version in use) is written into the new version first; then one write sets the collection's `index_version` and `target` fields and every document's `indexed_at` (so a process holding an older copy reloads it); then the old version's vectors are deleted through the store that holds them (`active_index` on a database-backed install) and its `document_chunks` rows are deleted; the job is `succeeded` and `collection.reindexed` is audited. The replaced version is kept on the job, so a switch tried again deletes the right one.
4. On a failure of any step (after its retries; an embedding model that is not configured is not retried): `reindex_abandon` deletes what was written for the new version and marks the job `failed` with the reason (`embedding_unconfigured: …`, `embedding_failed: …`, or how many documents could not be read, with up to 20 of their ids in `stats.unreadable`). The collection is not changed.

Retrieval during reindex uses the old index. Moving a collection to another vector store is `MigrateRetrievalStoreWorkflow` (§9), not this workflow.

## 5. Connectors (`ar_domain.knowledge.fetchers`)

### 5.1 Interface (`ar_connector_sdk.DocumentSource`, see [connector-sdk](../05-contracts/connector-sdk.md))
`check()`, `list_changes(cursor, page_size)`, `fetch(external_id) -> bytes + mime`, `list_acl_changes(cursor)`, `check_access(external_id, user: UserIdentity) -> bool` (for late verification; optional).

### 5.2 Built-in connectors
| kind | Change detection | ACL source |
|---|---|---|
| `upload` | n/a (API) | from request or collection |
| `web` | one page (`config.url`), or a site: `start_urls[]`, `allowed_domains[]` (default: the hosts of the start addresses), `max_pages` (default 200, at most 10,000), `max_depth` (default 0, at most 5). A start address that is a sitemap, a sitemap index or a feed is opened and its entries are the pages, at depth 0; links are followed from there to `max_depth` on the allowed hosts. Each page is one document, titled by its own `<title>` and addressed by its own URL. robots.txt is parsed as RFC 9309 says and always followed, including its crawl delay; a redirect is followed only to an allowed host. A page whose sitemap date is the same as last time is not asked for; otherwise `If-None-Match` or `If-Modified-Since` with what the last sync was answered, kept by address on the source's `cursor.pages`. A listing read whole (no start failed, the page limit was not reached) removes documents whose pages are gone. One page that cannot be read fails that page and the sync ends `partially_failed`. Checking a source reads at most five entries and follows no link. Egress allowlist as before (`knowledge/site.py`) | collection |
| `s3` | `ListObjectsV2` + ETag | collection |
| `sharepoint` | Microsoft Graph delta queries per drive | Graph permissions (users by email/UPN, groups by Entra group id) |
| `confluence` | CQL `lastmodified > cursor` | space permissions + page restrictions (users by email, groups by name) |
| `google_drive` | Drive changes API (`startPageToken`) | Drive permissions (users/groups by email; `domain` → `tenant:*`; `anyone` → `tenant:*`) |
| `database` | `updated_at > watermark` via a query checked by the SQL guard (same read-only DSN rules) | optional `acl` column (array of emails/group names) |
| `mcp_resource` | `resources/list` + resource version/etag via `mcp-gateway` | collection |

**As built (2026-11-25, [OQ-197](../open-questions.md)).** Every kind calls the system it names; the code is `ar_domain.knowledge.fetchers`, and the wrapper classes in `ar_ingest.connectors`, which nothing used, are removed. Before this date `s3`, `database` and `mcp_resource` made no call and indexed rows written into the source's `config`, and every kind accepted an `items` list in place of the source. Those paths are gone.

- `s3`: `ListObjectsV2` on the bucket and prefix, page by page, then `GetObject` for each object as it is ingested. The ETag is the version. The access key and secret key are a saved connection.
- `database`: one query through the data connection, checked by the SQL guard and read-only, at most the connection's row limit. Each row is a document; an optional column lists its readers (emails and group names).
- `mcp_resource`: `resources/list` (following `nextCursor`) and `resources/read` on an approved remote tool server of the tenant. The source reads as one account: a saved connection, or none when the server needs no sign-in. A server that signs each person in is refused with that reason. The call is made by the process that runs the sync, under the same address check as a tool call, not through `mcp-gateway`.
- `sharepoint`, `confluence`, `google_drive`: one `GET` of the address in `config.url`, signed with a saved connection. Not built: the Graph delta, CQL and Drive changes calls in the table above.
- A listing a source gives whole shows which documents are gone, so an incremental sync of `s3`, `database` and `mcp_resource` removes a document whose object, row or resource is no longer returned. One sync reads at most 5,000 objects, rows or resources; past that the listing is not whole and nothing is removed.
- Late verification (`sensitivity='high'`): for the kinds whose source keeps a reader list (the three above and `database` with a readers column), a search reads the item's readers from the source again and applies them. A source that does not answer is a refusal. The other kinds take the collection's readers, so there is nothing more to ask.
- Not built: the `updated_at` watermark for `database` (the whole query runs on each sync and unchanged rows are skipped by their version).

### 5.2.1 Fetched bytes and versions
Every body a sync fetches is stored as a file (`files.kind = knowledge_raw`) in the object store, `documents.raw_file_id` points at the newest, and a `document_revisions` row records each one ([schema §33](../04-data/schema.md)). Nothing is overwritten, and nothing a sync fetched lives only in the process that fetched it: re-indexing a document or a collection reads the stored file, on any replica. Bytes equal to the version a document already points at are not stored again. Text added by hand (`kind: text`) is kept the same way, so it can be re-indexed. `GET /api/v1/knowledge/documents/{document_id}` returns `revisions`, newest first: `id`, `fileId`, `versionHash`, `sizeBytes`, `capturedAt` and `metadata` (what was measured on the fetch). A source's `cursor`, `sync_schedule`, `last_sync_at` and `last_sync_status` are saved with it.

An incremental sync of a `web` source sends the ETag of the last sync; a 304 changes nothing. A full sync reads the page whatever the site says.

Not built: a schedule that runs a source's sync. `sync_schedule` is stored, and a sync runs when a person or a routine asks for one ([OQ-172](../open-questions.md)).

### 5.3 Principal mapping
External principals `{type: user|group|domain|anyone, id?, email?, name?}` → `user:{users.id}` by email match (case-insensitive), `group:{groups.id}` by `groups.external_id` then `groups.name`, `domain`/`anyone` (same company domain verified in `tenant_domains`) → `tenant:*`. Unmapped principals are dropped and counted (`stats.unmapped_principals`); a document left with no principals is readable by nobody except via `collection` override (never defaults to public).

## 6. Retrieval store port (`RetrievalStore`)

Module `ar_domain.knowledge.store`. Domain code (`retrieval.py`, ingestion activities, workflows) depends only on this port; adapters live in `ar_domain.knowledge.store_pgvector` and `ar_domain.knowledge.store_qdrant` and are selected by `get_retrieval_store(backend: Literal["pgvector","qdrant"])`. The `qdrant-client` and `fastembed` dependencies are an optional extra (`ar-domain[qdrant]`) imported only by the qdrant adapter; the import-linter contract `retrieval-adapters` and the architecture test forbid importing `store_pgvector`/`store_qdrant` anywhere except the factory in `store.py` ([coding-standards-python](../08-quality/coding-standards-python.md)).

### 6.1 Interface

```python
class RetrievalStore(Protocol):
    backend: ClassVar[Literal["pgvector", "qdrant"]]
    capabilities: ClassVar[StoreCapabilities]
    # StoreCapabilities = {native_sparse: bool, transactional_with_pg: bool, supported_dims: frozenset[int]}

    async def ensure_collection(self, spec: PhysicalCollectionSpec) -> str: ...
        # idempotent; returns the store_collection name; raises UnsupportedDims
    async def drop_collection(self, store_collection: str, tenant_id: UUID, collection_id: UUID) -> None: ...
    async def upsert(self, store_collection: str, chunks: Sequence[IndexedChunk],
                     *, session: AsyncSession | None = None) -> int: ...
        # idempotent by chunk_id; batches of at most 512
    async def delete(self, store_collection: str, f: DeleteFilter,
                     *, session: AsyncSession | None = None) -> int: ...
    async def set_acl(self, store_collection: str, tenant_id: UUID, document_id: UUID,
                      acl: Sequence[str], classification: str,
                      *, session: AsyncSession | None = None) -> int: ...
    async def search(self, q: HybridQuery) -> list[ScoredChunk]: ...
    async def count(self, store_collection: str, tenant_id: UUID, collection_id: UUID,
                    index_version: int) -> int: ...
    def export(self, store_collection: str, tenant_id: UUID, collection_id: UUID,
               index_version: int, batch_size: int = 512) -> AsyncIterator[list[ExportedVector]]: ...
        # ordered by chunk_id
    async def health(self) -> StoreHealth: ...
```

### 6.2 Types (`ar_domain.knowledge.store_types`, Pydantic v2, frozen)

| Type | Fields |
|---|---|
| `PhysicalCollectionSpec` | `tenant_id, collection_id, isolation_tier, model_key, dims` |
| `IndexedChunk` | `chunk_id, tenant_id, collection_id, document_id, source_id, index_version, dense: list[float]` (len = dims), `lexical_text: str` (the embedding text of §4.2 step 5), `text_search_config`, `acl: list[str]`, `classification, mime_type, title, language, modified_at` |
| `DeleteFilter` | `tenant_id` (required) and at least one of `collection_id`, `document_id`, `index_version`, `index_version_ne`, `chunk_ids` |
| `SearchTarget` | `collection_id, index_version, store_collection, text_search_config` |
| `HybridQuery` | `tenant_id, text, dense: list[float], targets: list[SearchTarget]` (1..20, same dims), `principals: list[str]` (non-empty), `allowed_classifications: list[str]` (non-empty), `dense_k=50, lexical_k=50, fused_k=50, rrf_k=60` |
| `ScoredChunk` | `chunk_id, document_id, collection_id, score` (RRF), `dense_rank: int \| None, lexical_rank: int \| None` |
| `ExportedVector` | `chunk_id, document_id, index_version, dense: list[float]` |
| `StoreHealth` | `backend, ok, latency_ms, detail` |

### 6.3 Contract rules (all adapters)

1. Every read and write is scoped by `tenant_id`; `search` with empty `principals` or `allowed_classifications` raises `ValueError` (never "no filter").
2. A chunk is returned only if `tenant_id` matches, `(collection_id, index_version)` is one of `targets`, `acl ∩ principals ≠ ∅`, and `classification ∈ allowed_classifications`. Filters apply **inside** the candidate query, never as a post-filter that could return fewer than `dense_k` candidates while more matching chunks exist.
3. Fusion is Reciprocal Rank Fusion: `score = Σ 1/(rrf_k + rank)` over the dense and lexical lists (rank starts at 1); ties broken by `chunk_id` ascending; results ordered by `score` descending, length ≤ `fused_k`.
4. `upsert` and `delete` are idempotent; `set_acl` is visible to the next `search` (read-your-writes).
5. Errors map to `StoreUnavailable` (retryable) and `StoreError` (non-retryable); `knowledge.search` turns `StoreUnavailable` into tool error `retrieval_unavailable`.
6. Adapters emit spans `ar.retrieval.{operation}` with attributes `ar.retrieval.backend`, `ar.retrieval.targets`, `ar.retrieval.candidates`.
7. A search fetches `max(top_k, candidate_k)` passages (`AR_KNOWLEDGE_CANDIDATE_K`, default 60; an agent may set `knowledge.candidateK`) from each of the dense and lexical branches before fusion. The final selection keeps `top_k` and at most `max_per_document` passages from one document (`knowledge.maxPerDocument`, unset by default; when unset it follows the model's window as below, and `AR_KNOWLEDGE_MAX_PASSAGES_PER_DOCUMENT`, default 2, on a small or unknown window). When the agent sets none of `knowledge.topK`, `knowledge.maxPerDocument`, `knowledge.contextChars` or `context.toolResultMaxTokens`, each follows the context window of the model the agent answers with (`knowledge.room`, OQ-219): a large window reads much more of every search than a small one, up to `AR_KNOWLEDGE_SEARCH_MAX_HITS`. After the selection, a chosen passage from a short document brings the rest of that document, in the document's order and at the place its best passage ranked (`knowledge.wholePagePassages`: the largest document, in passages, read whole; 0 turns it off; unset follows the window, 8 on a large one, 4 on a medium one, none on a small one, OQ-220). A chosen passage from a longer document brings that document's first passages instead (its title page, contents, authors and disclaimers), just before its best passage (`knowledge.frontPassages`; 0 turns it off; unset follows the window, 20 on a large one, 6 on a medium one, none on a small one, OQ-223). At most as many passages are added as the search selected, and only documents the search already returned are read, so its access checks still hold. Before a turn, the documents an agent names in `knowledge.pinnedDocuments` (by id or address, in its own collections) are read whole after the search's passages, when the person may read them. Only the visitor's question is planned into queries (`knowledge.planQueries`); a search the model asks for during the turn runs as the model wrote it. The cross-encoder reranker stays off unless a rerank model is configured; when it is, it scores that same candidate pool. The passages placed in the prompt are cut at `knowledge.contextChars`, or `AR_DOCUMENT_RETRIEVAL_BUDGET` (default 30000) when the agent sets none.

### 6.4 Retrieval pipeline (`ar_domain.knowledge.retrieval`, backend-independent)

1. Resolve targets: bound and visible collections with their current `index_version`, `store_backend`, `store_collection`, `text_search_config`; group by backend (two groups exist only during a migration).
2. Principals of the acting user (§2; group count capped per [spec 02](02-identity-tenancy.md)) and allowed classifications from clearance.
3. Embed the query once per distinct embedding model of the targets (targets are also grouped by dims).
4. `RetrievalStore.search` per (backend, dims) group; merge groups by RRF score.
5. Rerank with the tenant's `rerank` alias on the top `AR_KNOWLEDGE_RERANK_CANDIDATES` (text = title + heading path + chunk text loaded from `document_chunks`) → `rerank_score` (normalised 0..1 with sigmoid when the engine returns logits); keep those at or above the bar, take `top_k`. The bar is the caller's `min_score` when it sets one (an agent's `knowledge.min_score`), else the rerank model's own `requestOptions.rerank.min_score`, else 0.2: each model scores on its own scale, so no number in the code suits every model ([spec 04](04-model-gateway.md)). With no `rerank` alias, or when the rerank model fails (`warning: rerank_unavailable`), the hits are not scored: the top `top_k` are returned in RRF order with no `rerank_score`, each with its `similarity` from the dense search, and the response carries `scored: false`. Nothing in the product stands in for a rerank model ([OQ-103](../open-questions.md)).
6. **Late verification** (`sensitivity='high'`): for the final hits, call connector `check_access` per document (cached `ar:acl:{doc}:{user}` 5 min); deny → drop. Timeout 2 s → drop (fail closed).
7. Answerability: for scored hits `answerable` is true when any hit cleared the bar. For unscored hits `answerable` is true when any passage was found, and the model that reads the passages judges them. If false, the tool returns `"No sufficiently relevant documents were found."` and no citations.

**A message of several questions (OQ-136).** The retrieval that runs before a turn (`ar_domain.knowledge.members.retrieve`) treats each line of the message that is a list item or a question as its own query when there are two or more, and the whole message as one query otherwise. Each query runs the pipeline above with the agent's `knowledge.topK`. The results are merged by taking every query's best hit, then every query's second, without repeats, up to 20 hits and the prompt's character budget. The trace lists the queries.

**The embedding model of a collection (M38b-T07b).** Creating a collection resolves `embedding_alias` (default `embed`) to the tenant's embedding model and asks it for one vector, so a collection is never created against a model that does not answer. The collection records `embedding_alias`, `embedding_model` (the provider's model id), `embedding_model_id` and `dims` (the length the model returned; `dims` in the body asks the model for that length). With no embedding model the request is refused with `409 invalid_state` and a message that names the Models screen ([OQ-98](../open-questions.md)). Documents and questions are embedded by the recorded model even after the alias moves to another model; if that model is no longer registered, ingestion and search refuse and say to register it or re-index. `:reindex` with `embedding_alias` moves the collection to the model that alias names now, into a physical collection of that model's length when it differs. A model that indexed a collection cannot be deleted. A document that cannot be embedded is `failed` with `error` `embedding_unconfigured: …` or `embedding_failed: …`. The search response names `embedding_model` and `rerank_model`.

## 7. pgvector adapter (default)

### 7.1 Storage

- Table `chunk_embeddings` ([schema §8](../04-data/schema.md#8-knowledge-ar_domainknowledge)): one row per chunk (the chunk row already carries its `index_version`), with denormalised filter columns (`tenant_id, collection_id, document_id, source_id, index_version, acl, classification`), `dims`, `embedding halfvec` (no fixed dimension) and `tsv tsvector` generated from `lexical_text` with the row's `text_search_config`. Standard tenant RLS policy ([rls](../04-data/rls.md)).
- Supported dimensions: **384, 768, 1024, 1536, 3072**. Revision `0014_knowledge` ([migrations §3](../04-data/migrations.md#3-initial-revision-plan)) creates one partial HNSW index per dimension: `CREATE INDEX ix_chunk_emb_hnsw_{d} ON chunk_embeddings USING hnsw ((embedding::halfvec({d})) halfvec_cosine_ops) WITH (m = 16, ef_construction = 64) WHERE dims = {d}`. A model with another dimension is rejected at collection creation (`422 validation_failed`, detail `unsupported_embedding_dims`).
- `store_collection` for this adapter is `pg:{dims}` (all isolation tiers; a `dedicated_db` tenant's rows live in its own database through `AR_TENANT_DB_ROUTES`). `ensure_collection` only validates `dims`; `drop_collection` deletes rows by `collection_id`.
- Lexical index `CREATE INDEX ix_chunk_emb_tsv ON chunk_embeddings USING gin (tsv)`; filter indexes: btree `(tenant_id, collection_id, index_version)`, GIN `(acl)`, btree `(document_id)`.

### 7.2 Writes

`upsert` = `INSERT … ON CONFLICT (chunk_id) DO UPDATE` in batches of 512, using the caller's session (same transaction as `document_chunks`) when given. `set_acl` = `UPDATE chunk_embeddings SET acl = :acl, classification = :c WHERE tenant_id = :t AND document_id = :d`. `delete` = `DELETE … WHERE tenant_id = :t AND <selector>`.

### 7.3 Hybrid query (one SQL statement per `search`)

Runs on `AR_VECTOR_PG_READ_DSN` when set (read replica; RLS session variables set identically), else on the primary. Inside the transaction: `SET LOCAL hnsw.ef_search = <AR_VECTOR_PG_EF_SEARCH>` (default 100), `SET LOCAL hnsw.iterative_scan = relaxed_order`, `SET LOCAL hnsw.max_scan_tuples = 20000`.

```sql
WITH targets(collection_id, index_version) AS (
  SELECT * FROM unnest(:collection_ids::uuid[], :index_versions::int[])
), dense AS (
  SELECT chunk_id, row_number() OVER () AS rank FROM (
    SELECT ce.chunk_id FROM chunk_embeddings ce JOIN targets t USING (collection_id, index_version)
    WHERE ce.dims = 1024 AND ce.tenant_id = :tenant_id
      AND ce.acl && :principals::text[] AND ce.classification = ANY(:allowed::text[])
    ORDER BY ce.embedding::halfvec(1024) <=> :q::halfvec(1024)
    LIMIT :dense_k) d
), lexical AS (
  SELECT chunk_id, row_number() OVER (ORDER BY score DESC, chunk_id) AS rank FROM (
    SELECT ce.chunk_id, ts_rank_cd(ce.tsv, qq.query, 32) AS score
    FROM chunk_embeddings ce JOIN targets t USING (collection_id, index_version),
         (SELECT COALESCE(NULLIF(regexp_replace(
            websearch_to_tsquery('simple', :text)::text, ' & ', ' | ', 'g'),
            '')::tsquery, ''::tsquery) AS query) qq
    WHERE ce.tsv @@ qq.query AND ce.tenant_id = :tenant_id
      AND ce.acl && :principals::text[] AND ce.classification = ANY(:allowed::text[])
    ORDER BY score DESC, ce.chunk_id LIMIT :lexical_k) l
)
SELECT ce.chunk_id, ce.document_id, ce.collection_id,
       COALESCE(1.0 / (:rrf_k + d.rank), 0) + COALESCE(1.0 / (:rrf_k + l.rank), 0) AS score,
       d.rank AS dense_rank, l.rank AS lexical_rank
FROM dense d FULL JOIN lexical l USING (chunk_id) JOIN chunk_embeddings ce USING (chunk_id)
ORDER BY score DESC, ce.chunk_id
LIMIT :fused_k;
```

- The example shows dims 1024. The dims literal is interpolated from the supported-dims allowlist (never from input) so the planner matches the partial index; every other value is a bound parameter.
- The tsquery is `websearch_to_tsquery(cfg, :text)` with the AND between lexemes rewritten to OR (`regexp_replace` of `' & '` to `' | '`), then OR-combined (`||`) over the distinct `text_search_config`s of the targets. A passage that shares any remaining lexeme is a lexical hit; `ts_rank_cd` orders them. The config's dictionary drops stop words (`english` does; `simple` keeps every token). A quoted phrase stays a phrase. Allowed configs: `simple` (default; language-neutral, suits mixed Indian-language corpora) and `english`. An empty query after stop-word removal matches no row, and the dense branch still answers.
- `ts_rank_cd(…, 32)` (cover density, normalised `rank/(rank+1)`) is the BM25-style lexical score; only its rank order enters RRF.
- The builder is `store_pgvector.build_hybrid_sql()`; unit tests assert the tenant, ACL and classification predicates are present in both branches and the dims literal comes from the allowlist.

### 7.4 Operations

`health()` = `SELECT extversion FROM pg_extension WHERE extname = 'vector'` (must be ≥ 0.8.0) with a 2 s timeout. Index build parameters and `maintenance_work_mem` for large reindexes: [scaling §4](../07-ops/scaling.md#4-retrieval-store-sizing).

## 8. Qdrant adapter (optional)

Used when `AR_VECTOR_BACKEND=qdrant` (new collections) or when any collection has `store_backend='qdrant'`; requires `AR_QDRANT_URL` (plus `AR_QDRANT_API_KEY` when the server enforces one) and the `ar-domain[qdrant]` extra (installed in the default images; unused unless configured).

- Physical collections (`store_collection`): shared tier `ar_kn_{model_key}_{dims}` (e.g. `ar_kn_bge_m3_1024`) with Qdrant multitenancy (payload index `tenant_id` `keyword` with `is_tenant=true`, HNSW `payload_m=16`, `m=0`). Dedicated tiers (`isolation_tier != 'shared'`): `ar_kn_t_{tenant_short}_{model_key}_{dims}`. `ensure_collection` creates the collection and payload indexes if missing.
- Named vectors: `dense` (size = dims, Cosine, on-disk for large tenants, scalar int8 quantisation) and sparse `bm25` (modifier IDF) computed from `lexical_text` with `fastembed` model `Qdrant/bm25` (cache `AR_FASTEMBED_CACHE_DIR`, pre-baked in the image for air-gapped installs).
- Point id = `chunk_id`. Payload: `tenant_id`, `collection_id`, `document_id`, `source_id`, `index_version`, `acl` (keyword[]), `classification`, `mime_type`, `title`, `modified_at`, `language`; payload indexes on all filterable keys.
- `search`: one Query API request with two `prefetch` branches (dense top `dense_k`, sparse top `lexical_k`), both with filter `{must: [tenant_id, should-of-pairs (collection_id, index_version), acl any ∈ principals (lists > 500 split into `should` blocks of 500), classification ∈ allowed]}`; the adapter computes RRF itself (§6.3 rule 3) so scores and tie-breaks match the pgvector adapter.
- `set_acl` = `set_payload {acl, classification}` by filter `document_id`; `delete` = delete points by filter; `export` = scroll with vectors ordered by id.
- Writes are not transactional with Postgres: ingestion commits `document_chunks` first, then upserts; a crash between the two is healed by the activity retry (idempotent upsert). `RetrievalStoreAuditWorkflow` (queue `ar-ingest`, Temporal Schedule `retrieval-store-audit`, `0 3 * * *`, only registered when a qdrant collection exists) compares `count()` with `document_chunks` per collection and re-upserts missing chunks.
- `health()` = `GET {AR_QDRANT_URL}/readyz`.

## 9. Migrating between backends

Operator-only (platform admin in SaaS, installation admin in single-tenant). Command `python -m ar_ingest.cli migrate-store --to {pgvector|qdrant} [--tenant <slug>] [--collection <id>] [--dry-run]` (run with `uv run` locally or `kubectl exec deploy/ingest-worker --` in a cluster; module `services/ingest/src/ar_ingest/cli.py`, connects to Temporal with the worker's settings) starts `MigrateRetrievalStoreWorkflow(target_backend, tenant_id?, collection_id?)` (queue `ar-ingest`, id `migrate-store-{target}-{scope}`):

1. Set `AR_VECTOR_BACKEND` to the target first, so new collections are created there.
2. Preconditions: target adapter `health().ok`; target supports the dims of every collection in scope (otherwise the collection is reported as skipped).
3. For each collection with `store_backend != target` (max 4 concurrently) run child `ReindexCollectionWorkflow(collection_id, new_settings={}, target_backend=target)`:
   1. `ensure_collection` on the target; new `index_version = current + 1`.
   2. Copy: `source.export(...)` batches → join `document_chunks`/`documents` for `lexical_text`, ACL, classification and metadata → `target.upsert(...)` at the new `index_version` (no re-embedding). Afterwards a catch-up pass re-indexes documents with `indexed_at` later than the copy start.
   3. Verify: `target.count == source.count` and a **parity check**: 20 sampled chunk texts used as queries with the collection's full principal set; average overlap of the source and target top-10 must be ≥ 70 % (lexical scoring differs between engines). Failure → job `failed`, no switch.
   4. Switch in one transaction: `store_backend`, `store_collection`, `index_version`; audit `collection.store_migrated` (actor = operator, details `{from, to, index_version}`).
   5. After `AR_VECTOR_MIGRATION_RETAIN_HOURS` (default 24) delete the old entries from the source. Within that window `python -m ar_ingest.cli migrate-store --rollback --collection <id>` switches back without copying.

Embedding model changes are not migrations: they use `:reindex` with a new `embedding_alias` (re-embed).

## 10. `RetrievalStore` conformance suite

Location `libs/ar_domain/tests/conformance/retrieval_store/`; every test is parametrised by the fixture `retrieval_store` (`ar_testing.fixtures.retrieval_store`, params `pgvector` and `qdrant`, each on testcontainers). Marker `conformance`. Every adapter must pass every case; a new adapter is mergeable only when the suite passes in CI.

| # | Case |
|---|---|
| C01 | `ensure_collection` is idempotent and returns the same `store_collection`; unsupported dims → `UnsupportedDims` |
| C02 | `upsert` twice with the same chunk ids → `count` unchanged; changed fields overwrite |
| C03 | Tenant isolation: identical chunks in tenants A and B; searches as A return only A's chunks, also with a forged target naming B's collection |
| C04 | ACL leak test: 3 users × 30 documents with disjoint and overlapping ACLs, 50 random queries each: zero chunks outside the user's principals |
| C05 | Classification filter excludes chunks outside the allowed set |
| C06 | Only the listed `index_version` per collection is returned (blue/green) |
| C07 | Lexical recall: a query containing a rare exact token (`ZX-4471`) returns the chunk containing it in the top 3 even when that chunk's dense vector is random |
| C08 | Dense recall: with the test model server deterministic embeddings, a query in the same embedding cluster and with no shared tokens returns the target chunk in the top 3 |
| C09 | RRF: scores equal `Σ 1/(rrf_k+rank)`; ties broken by `chunk_id`; length ≤ `fused_k` |
| C10 | Filter inside the query: 10,000 chunks of which the user can read 25 scattered ones; `search` with `dense_k=10` returns 10 readable chunks |
| C11 | `set_acl` revocation is visible to the next search |
| C12 | `delete` by `document_id`, `index_version_ne` and `collection_id`; a `DeleteFilter` without a selector is rejected |
| C13 | `search` with empty principals or classifications raises `ValueError` |
| C14 | `export` returns every chunk exactly once ordered by `chunk_id`; export → upsert into a second collection preserves search results |
| C15 | `health` ok on a running store; with the store stopped, operations raise `StoreUnavailable` within 5 s |
| C16 | 1,000 chunks upsert in ≤ 10 s on CI hardware |

CI: the `pgvector` parametrisation runs in `python-integration` on every PR; the `qdrant` parametrisation runs in job `conformance-qdrant` on PRs touching `libs/ar_domain/src/ar_domain/knowledge/store*` and nightly ([ci-cd](../07-ops/ci-cd.md)).

## 11. Configuration

| Variable | Default | Purpose |
|---|---|---|
| `AR_VECTOR_BACKEND` | `pgvector` | `pgvector` \| `qdrant`: backend for new collections and target of migrations |
| `AR_VECTOR_PG_READ_DSN` | (unset) | Optional read-replica DSN for pgvector searches |
| `AR_VECTOR_PG_EF_SEARCH` | `100` | `hnsw.ef_search` for pgvector searches |
| `AR_VECTOR_MIGRATION_RETAIN_HOURS` | `24` | Keep source entries after a backend switch (rollback window) |
| `AR_QDRANT_URL` | (unset) | Qdrant URL; required only when the qdrant adapter is used |
| `AR_QDRANT_API_KEY` | (secret, unset) | Qdrant API key |
| `AR_INGEST_SYNC_CONCURRENCY` | `16` | Child workflows per sync |
| `AR_INGEST_MAX_BYTES` | `209715200` | Max raw document size |
| `AR_INGEST_ACTIVITY_CONCURRENCY` | `32` | Per worker |
| `AR_FASTEMBED_CACHE_DIR` | `/var/cache/fastembed` | BM25 model cache for the qdrant adapter (pre-baked in image for air-gapped) |
| `AR_KNOWLEDGE_RERANK_CANDIDATES` | `50` | Candidates sent to rerank |
| `AR_EMBEDDING_TIMEOUT_S` | unset | HTTP timeout for one embedding or rerank request. Unset takes the provider's own timeout, and `60` when that is not set |
| `AR_EGRESS_PROXY_URL` | `http://squid:3128` | Web crawler egress |

Readiness: `api`, `ingest-worker`, `runtime-worker` and `mcp-gateway` report not ready when `AR_VECTOR_BACKEND=qdrant` without `AR_QDRANT_URL`, or when any collection uses a backend whose adapter is not configured.

## 12. Limits

Per plan: `max_knowledge_documents` (default 100k), `max_knowledge_bytes` (default 50 GiB). Per collection: sources ≤ 20. Query `top_k` ≤ `AR_KNOWLEDGE_SEARCH_MAX_HITS` (60). Upload batch ≤ 100 files.

## 13. Metrics

`ar_ingest_documents_total{kind,result}`, `ar_ingest_stage_seconds{stage}`, `ar_ingest_queue_depth` (Temporal task queue backlog), `ar_knowledge_search_seconds{stage}`, `ar_knowledge_search_hits`, `ar_knowledge_unanswerable_total`, `ar_acl_sync_lag_seconds{source}`, `ar_late_verification_denied_total`, `ar_retrieval_store_seconds{backend,operation}`, `ar_retrieval_store_errors_total{backend,operation,kind}`, `ar_retrieval_store_count_drift{collection}` (qdrant audit).

## 14. Test plan

- Unit: chunker (tables/code not split, overlap, page ranges), principal mapping, pgvector SQL builder and Qdrant filter builder (tenant, ACL, classification present), RRF merge across groups, rerank fallback, answerability threshold.
- Conformance: §10 for every adapter.
- Integration (testcontainers Postgres+pgvector, the test model server embeddings with deterministic hashing vectors): upload → indexed → searchable; **mandatory ACL leak test** through the API (two users, three docs with different ACLs, 50 random queries; zero leaks); ACL change propagates within one `AclSyncWorkflow` run; reindex switch is atomic; delete removes `chunk_embeddings` rows. Job `conformance-qdrant` additionally runs a pgvector → qdrant → pgvector migration round trip that must pass the parity check.
- Retrieval quality eval (M13): golden Q/A set per sample collection (`evals/knowledge/*.yaml`): recall@8 ≥ 0.85, MRR ≥ 0.6 against the reference models, gated on the pgvector adapter (reported, not gated, for qdrant).
