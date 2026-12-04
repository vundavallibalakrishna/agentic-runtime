# Documents and knowledge bases

All of these use a service-account key on `/api/v1`. Replace `{{BASE_URL}}`.

## Upload a file

```bash
curl -s {{BASE_URL}}/api/v1/files:upload \
  -H "Authorization: Bearer $CURA_KEY" \
  -F "upload=@policy.pdf" -F "mime_type=application/pdf"
```

Form fields: `upload` (the file), `mime_type`, `expires_after_seconds`,
`replaces_file_id`. These four are snake_case; JSON bodies are camelCase. The reply:
`id`, `name`, `mimeType`, `sizeBytes`, `status`, and `documentId`, the file's document in
the library. `415` means the type is not accepted and `413` that it is too
large; `GET /api/v1/files:limits` says what is.

The upload answers at once: it stores the file and does not wait for it to be read.
Reading a long or scanned file takes minutes and is done by a worker afterwards.

- `status` is about the stored file (`ready` once it is saved and scanned).
- `documentStatus` is how far the reading is: `parsing`, `ready` or `failed`.
- To follow it, ask `GET /api/v1/library-documents/{documentId}` every few seconds until
  `status` is `ready` or `failed`. A failed document carries `errorCode` and
  `errorMessage`. Every document ends in one of the two; none is left `parsing`.

You do not have to wait before adding the file to a knowledge base (the collection
reads the file itself, and its document has its own status, below) or before attaching
it to a question (the turn waits for the reading).

Sending the same file again is safe: it answers with the same file and document. This
is what to do after a lost answer or a time-out. Two sends of the same file in the same
instant: one is taken and the other gets `409`; send it again.

Needs `chat:use`.

## The document library

Every readable upload becomes a library document: its text split into passages, each
with an anchor such as `p1-s0`.

| Call | What it gives |
|---|---|
| `POST /api/v1/library-documents` (form field `upload`) | upload straight into the library |
| `GET /api/v1/library-documents` | the documents you can see |
| `GET /api/v1/library-documents/{id}` | one document, with its outline |
| `GET /api/v1/library-documents/{id}/passages?pageFrom=&pageTo=` | its text, passage by passage |
| `GET /api/v1/library-documents/{id}/diff?otherDocumentId=` | what changed between two documents |
| `DELETE /api/v1/library-documents/{id}` | remove it |

## Save documents to a knowledge base

A knowledge base is a collection. An agent that lists the collection answers from it and
cites it. The workspace needs an embedding model first.

**Create a collection** (`knowledge:manage`):

```bash
curl -s {{BASE_URL}}/api/v1/knowledge/collections \
  -H "Authorization: Bearer $CURA_KEY" -H "Content-Type: application/json" \
  -d '{"slug":"policies","name":"Policies","visibility":"tenant"}'
```

**Add files you uploaded.** Up to 100 at a time; each must be uploaded by the same
account. The answer is `202` at once, with one document per file in `pending`; a worker
reads and indexes it. Ask `GET /api/v1/knowledge/documents/{id}` every few seconds:
`status` moves through `pending`, `parsing` and `embedding` to `indexed`, or to `failed`
with the reason in `error`. Adding a file that is already in the collection answers with
the document it made, so the call can be repeated after a lost answer:

```bash
curl -s {{BASE_URL}}/api/v1/knowledge/collections/$COLLECTION_ID/documents \
  -H "Authorization: Bearer $CURA_KEY" -H "Content-Type: application/json" \
  -d '{"fileIds":["'$FILE_ID'"]}'
```

**Add one document another way**, with
`POST /api/v1/knowledge/collections/$COLLECTION_ID/members`:

| `kind` | Send | Adds |
|---|---|---|
| `library` | `libraryDocumentId` | a document already in the library |
| `url` | `url`, `title` (optional) | the page at that address |
| `text` | `text`, `title`, `externalId` (optional) | text you send |

The reply says `indexed` or `unchanged`. Sending the same text again changes nothing;
`"force": true` indexes it again.

**Keep a whole site in step.** Add a web source that starts at the site's sitemap and
let it sync on a schedule. The host must be on the workspace's web-access list.

```bash
curl -s {{BASE_URL}}/api/v1/knowledge/collections/$COLLECTION_ID/sources \
  -H "Authorization: Bearer $CURA_KEY" -H "Content-Type: application/json" \
  -d '{"name":"Website","kind":"web","syncSchedule":"0 3 * * *",
       "config":{"start_urls":["https://example.com/sitemap.xml"],"allowed_domains":["example.com"],"max_pages":200,"max_depth":0}}'

curl -s {{BASE_URL}}/api/v1/knowledge/sources/$SOURCE_ID:sync \
  -H "Authorization: Bearer $CURA_KEY" -H "Content-Type: application/json" \
  -d '{"mode":"incremental"}'
```

A start address may be a page, a sitemap, a sitemap index or a feed. Each page becomes one
document under its own title and address, so an answer that cites it links to the page.
`max_depth` 1 also reads what those pages link to on the same site, such as PDFs. The
site's robots.txt is always followed, an unchanged page is not read again, and a page
that has left the sitemap is removed.

The sync answers `202` with a `jobId`. `GET /api/v1/knowledge/jobs/$JOB_ID` gives its
`status` and `stats` (`added`, `updated`, `unchanged`, `deleted`, `failed`);
`GET /api/v1/knowledge/collections/$COLLECTION_ID/jobs` lists a collection's jobs, and
`POST /api/v1/knowledge/jobs/$JOB_ID:cancel` stops one.
`GET /api/v1/knowledge/collections/$COLLECTION_ID` gives the collection and its counts.

**Search** (`knowledge:read`):

```bash
curl -s {{BASE_URL}}/api/v1/knowledge/search \
  -H "Authorization: Bearer $CURA_KEY" -H "Content-Type: application/json" \
  -d '{"query":"notice period","collectionIds":["'$COLLECTION_ID'"],"topK":5}'
```

Each hit has `title`, `uri`, `snippet`, `score`, `pageFrom`, `pageTo`, `documentId` and
`collectionId`.
