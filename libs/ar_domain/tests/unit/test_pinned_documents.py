"""An agent can name documents it reads with every question (``knowledge.pinnedDocuments``).

On the 100-question website check, 14 answers missed a fact because a short hub page (the
home page, the industries page, the awards page) never ranked for the question. A pinned
document is read whole, after the search's passages, when the person may read it.
Proof: unit.
"""

import uuid

import pytest

from ar_contracts.definitions import KnowledgeSpec
from ar_domain.knowledge import searching
from ar_domain.knowledge.searching import pinned_pages


class _Store:
    def __init__(self) -> None:
        self.collection = uuid.uuid4()
        self.knowledge_collections = {self.collection: {"id": self.collection, "index_version": 1}}
        self.knowledge_documents: dict[uuid.UUID, dict[str, object]] = {}
        self.document_chunks: dict[uuid.UUID, dict[str, object]] = {}

    def page(
        self, uri: str, passages: int, *, collection: uuid.UUID | None = None
    ) -> list[uuid.UUID]:
        document = uuid.uuid4()
        self.knowledge_documents[document] = {
            "id": document,
            "uri": uri,
            "title": uri,
            "collection_id": collection or self.collection,
        }
        ids = []
        for ordinal in reversed(range(passages)):
            chunk = uuid.uuid4()
            ids.insert(0, chunk)
            self.document_chunks[chunk] = {
                "id": chunk,
                "document_id": document,
                "ordinal": ordinal,
                "index_version": 1,
                "text": f"{uri} {ordinal}",
            }
        return ids


@pytest.fixture(autouse=True)
def _readable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every document is readable except one whose address says it is private."""

    def can_read(
        store: object, actor: object, document: dict[str, object], collection: object
    ) -> bool:
        del store, actor, collection
        return "private" not in str(document.get("uri"))

    monkeypatch.setattr(searching, "can_read_document", can_read)


def test_a_pinned_page_follows_the_search_whole_and_in_its_order() -> None:
    store = _Store()
    home = store.page("https://example.org/", 3)
    found = store.page("https://example.org/news/", 2)
    hits = [{"chunk_id": found[0], "document_id": None, "text": "news"}]
    got = pinned_pages(store, object(), [store.collection], ["example.org"], hits)
    assert got[0] is hits[0]
    assert [hit["chunk_id"] for hit in got[1:]] == home
    assert all(hit["pinned"] is True for hit in got[1:])


def test_a_page_is_named_by_id_or_address_and_its_chosen_passages_are_not_repeated() -> None:
    store = _Store()
    home = store.page("https://www.example.org/about/", 2)
    document = store.document_chunks[home[0]]["document_id"]
    hits = [{"chunk_id": home[1], "document_id": document}]
    by_address = pinned_pages(
        store, object(), [store.collection], ["http://example.org/about"], hits
    )
    by_id = pinned_pages(store, object(), [store.collection], [str(document)], hits)
    assert [hit["chunk_id"] for hit in by_address] == [home[1], home[0]]
    assert [hit["chunk_id"] for hit in by_id] == [home[1], home[0]]


def test_a_page_outside_the_agents_collections_or_the_persons_reach_is_not_read() -> None:
    store = _Store()
    store.page("https://example.org/private/", 2)
    elsewhere = uuid.uuid4()
    store.knowledge_collections[elsewhere] = {"id": elsewhere, "index_version": 1}
    store.page("https://other.example/", 2, collection=elsewhere)
    names = ["example.org/private", "other.example", "missing.example"]
    assert pinned_pages(store, object(), [store.collection], names, []) == []


def test_no_pinned_pages_is_the_default_and_at_most_ten_may_be_named() -> None:
    assert KnowledgeSpec().pinned_documents == []
    with pytest.raises(ValueError):
        KnowledgeSpec(pinned_documents=[f"page-{index}" for index in range(11)])
