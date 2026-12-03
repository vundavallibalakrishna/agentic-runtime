"""A turn limited to named knowledge documents reads those and no others.

The caller (another application's server) decides which documents a person may ask about
and names them on the turn. The platform checks the list, stores it on the run, and holds
both automatic retrieval and the model's own search to it.
"""

import uuid

import pytest

from ar_common.errors import ArError, NotFoundError
from ar_common.settings import BaseServiceSettings, get_settings, set_settings
from ar_domain.documents.binding import _documents, remember_task, scoped_documents
from ar_domain.knowledge.members import _only_documents
from ar_domain.runs.request import asked
from ar_domain.tools.handlers import _turn_documents

pytestmark = pytest.mark.unit


class _Store:
    def __init__(self) -> None:
        self.knowledge_collections: dict[uuid.UUID, dict[str, object]] = {}
        self.knowledge_documents: dict[uuid.UUID, dict[str, object]] = {}
        self.runs: dict[uuid.UUID, dict[str, object]] = {}
        self.files: dict[uuid.UUID, dict[str, object]] = {}
        self.audit_log: list[dict[str, object]] = []


def _collection(store: _Store, tenant: uuid.UUID, **more: object) -> uuid.UUID:
    key = uuid.uuid4()
    store.knowledge_collections[key] = {
        "id": key,
        "tenant_id": tenant,
        "visibility": "tenant",
        **more,
    }
    return key


def _document(store: _Store, tenant: uuid.UUID, collection: uuid.UUID, **more: object) -> uuid.UUID:
    key = uuid.uuid4()
    store.knowledge_documents[key] = {
        "id": key,
        "tenant_id": tenant,
        "collection_id": collection,
        "status": "indexed",
        **more,
    }
    return key


def test_named_documents_must_exist_belong_to_the_tenant_and_be_readable() -> None:
    store = _Store()
    tenant, user = uuid.uuid4(), uuid.uuid4()
    shared = _collection(store, tenant)
    private = _collection(store, tenant, visibility="private", created_by=uuid.uuid4())
    one = _document(store, tenant, shared)
    two = _document(store, tenant, shared)
    assert _documents(store, tenant, user, [one, two]) == [one, two]
    assert _documents(store, tenant, user, []) == []
    for refused in (
        uuid.uuid4(),  # no such document
        _document(store, uuid.uuid4(), shared),  # another tenant's
        _document(store, tenant, private),  # in a collection this person cannot see
        _document(store, tenant, shared, status="deleted"),
    ):
        with pytest.raises(NotFoundError):
            _documents(store, tenant, user, [one, refused])


def test_the_list_is_bounded_by_a_setting() -> None:
    store = _Store()
    tenant, user = uuid.uuid4(), uuid.uuid4()
    shared = _collection(store, tenant)
    ids = [_document(store, tenant, shared) for _ in range(4)]
    previous = get_settings()
    set_settings(BaseServiceSettings(_env_file=None, turn_document_limit=3))
    try:
        assert _documents(store, tenant, user, ids[:3]) == ids[:3]
        with pytest.raises(ArError) as refused:
            _documents(store, tenant, user, ids)
        assert "at most 3 documents" in str(refused.value)
    finally:
        set_settings(previous)


def test_the_run_keeps_the_list_and_the_audit_row_keeps_only_its_size() -> None:
    store = _Store()
    tenant, user = uuid.uuid4(), uuid.uuid4()
    one, two = uuid.uuid4(), uuid.uuid4()
    run: dict[str, object] = {"id": uuid.uuid4(), "tenant_id": tenant}
    remember_task(
        store,
        run,
        tenant_id=tenant,
        user_id=user,
        file_ids=[],
        collection_ids=[],
        items=[],
        document_ids=[one, two],
    )
    assert asked(run, "document_ids") == [str(one), str(two)]
    assert scoped_documents(store, run) == [one, two]
    detail = store.audit_log[-1]["detail"]
    assert isinstance(detail, dict)
    assert detail["documentCount"] == 2
    assert str(one) not in str(detail)


def test_a_turn_with_no_list_has_no_limit() -> None:
    store = _Store()
    run: dict[str, object] = {"id": uuid.uuid4()}
    remember_task(
        store,
        run,
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        file_ids=[],
        collection_ids=[],
        items=[],
    )
    assert asked(run, "document_ids") is None
    assert scoped_documents(store, run) == []
    assert scoped_documents(store, None) == []


def test_passages_of_other_documents_are_dropped_from_what_retrieval_returns() -> None:
    kept, other = uuid.uuid4(), uuid.uuid4()
    hits: list[dict[str, object]] = [
        {"document_id": kept, "text": "a"},
        {"document_id": str(other), "text": "pinned from elsewhere"},
        {"document_id": str(kept), "text": "b"},
    ]
    assert [hit["text"] for hit in _only_documents(hits, [kept])] == ["a", "b"]
    assert _only_documents(hits, None) == hits
    assert _only_documents(hits, []) == hits


def test_the_search_tool_reads_the_limit_of_the_run_that_called_it() -> None:
    store = _Store()
    one = uuid.uuid4()
    run_id = uuid.uuid4()
    store.runs[run_id] = {"id": run_id, "request": {"document_ids": [str(one), "not-an-id"]}}
    assert _turn_documents(store, {"_run_id": run_id}) == {str(one)}
    assert _turn_documents(store, {"_run_id": uuid.uuid4()}) == set()
    assert _turn_documents(store, {}) == set()


def _library_store(tenant: uuid.UUID, user: uuid.UUID) -> tuple[_Store, dict[str, uuid.UUID]]:
    """Three files, each both a knowledge document and a library document."""
    store = _Store()
    store.library_documents = {}  # type: ignore[attr-defined]
    store.messages = {}  # type: ignore[attr-defined]
    store.versions = {}  # type: ignore[attr-defined]
    shared = _collection(store, tenant)
    ids: dict[str, uuid.UUID] = {}
    for name in ("a", "b", "c"):
        file_id, library_id = uuid.uuid4(), uuid.uuid4()
        store.files[file_id] = {"id": file_id, "tenant_id": tenant, "sha256": f"hash-{name}"}
        store.library_documents[library_id] = {  # type: ignore[attr-defined]
            "id": library_id,
            "tenant_id": tenant,
            "owner_user_id": user,
            "content_hash": f"hash-{name}",
            "status": "ready",
        }
        ids[f"library-{name}"] = library_id
        ids[f"file-{name}"] = file_id
        ids[f"knowledge-{name}"] = _document(store, tenant, shared, raw_file_id=file_id)
    return store, ids


def test_the_document_tools_read_only_what_the_turn_names() -> None:
    """The same bytes are a library document too; the document tools must not widen the turn."""
    from ar_domain.agents.access import Actor
    from ar_domain.documents.library import DocumentLibrary, turn_library_scope

    tenant, user = uuid.uuid4(), uuid.uuid4()
    store, ids = _library_store(tenant, user)
    actor = Actor(tenant, user, frozenset({"chat:use"}))
    limited: dict[str, object] = {
        "id": uuid.uuid4(),
        "request": {"document_ids": [str(ids["knowledge-a"]), str(ids["knowledge-b"])]},
    }
    assert turn_library_scope(store, limited) == {str(ids["library-a"]), str(ids["library-b"])}
    library = DocumentLibrary.for_run(store, limited)
    rows = store.library_documents  # type: ignore[attr-defined]
    assert library._visible(actor, rows[ids["library-a"]])
    assert not library._visible(actor, rows[ids["library-c"]]), "the owner's other document"
    listed = {str(row["id"]) for row in library._scoped(actor, "library", limited)}
    assert listed == {str(ids["library-a"]), str(ids["library-b"])}


def test_a_turn_with_no_list_leaves_the_document_tools_as_they_were() -> None:
    from ar_domain.agents.access import Actor
    from ar_domain.documents.library import DocumentLibrary, turn_library_scope

    tenant, user = uuid.uuid4(), uuid.uuid4()
    store, ids = _library_store(tenant, user)
    actor = Actor(tenant, user, frozenset({"chat:use"}))
    run: dict[str, object] = {"id": uuid.uuid4()}
    assert turn_library_scope(store, run) is None
    library = DocumentLibrary.for_run(store, run)
    assert library._visible(actor, store.library_documents[ids["library-c"]])  # type: ignore[attr-defined]
    assert len(library._scoped(actor, "library", run)) == 3


def test_a_file_the_turn_attached_stays_readable_beside_the_named_documents() -> None:
    from ar_domain.documents.library import turn_library_scope

    tenant, user = uuid.uuid4(), uuid.uuid4()
    store, ids = _library_store(tenant, user)
    run: dict[str, object] = {
        "id": uuid.uuid4(),
        "request": {
            "document_ids": [str(ids["knowledge-a"])],
            "file_ids": [str(ids["file-c"])],
        },
    }
    assert turn_library_scope(store, run) == {str(ids["library-a"]), str(ids["library-c"])}
