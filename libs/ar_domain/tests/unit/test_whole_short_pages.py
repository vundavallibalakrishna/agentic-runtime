"""A chosen passage from a short page brings the rest of that page, in the page's order.

A passage cut from a short page often leaves out the line that answers. On 91 website
questions with 60 results and 2 passages a page, 68% of the expected facts reached the
model; with the rest of each page of at most 8 passages added, 75% did (OQ-220).
Proof: unit.
"""

import uuid

from ar_domain.knowledge.room import Room, room_for, whole_page_passages
from ar_domain.knowledge.searching import whole_pages


class _Store:
    def __init__(self) -> None:
        self.collection = uuid.uuid4()
        self.knowledge_collections = {self.collection: {"id": self.collection, "index_version": 2}}
        self.knowledge_documents: dict[uuid.UUID, dict[str, object]] = {}
        self.document_chunks: dict[uuid.UUID, dict[str, object]] = {}

    def page(self, passages: int) -> tuple[uuid.UUID, list[uuid.UUID]]:
        document = uuid.uuid4()
        self.knowledge_documents[document] = {"id": document, "title": f"page {passages}"}
        ids = []
        for ordinal in range(passages):
            chunk = uuid.uuid4()
            ids.append(chunk)
            self.document_chunks[chunk] = {
                "id": chunk,
                "document_id": document,
                "ordinal": ordinal,
                "index_version": 2,
                "text": f"passage {ordinal}",
            }
        # A passage of an older index of the same page is never read.
        stale = uuid.uuid4()
        self.document_chunks[stale] = {
            "id": stale,
            "document_id": document,
            "ordinal": 0,
            "index_version": 1,
            "text": "old",
        }
        return document, ids

    def hit(self, document: uuid.UUID, chunk: uuid.UUID, score: float) -> dict[str, object]:
        return {
            "document_id": document,
            "chunk_id": chunk,
            "collection_id": self.collection,
            "score": score,
            "text": self.document_chunks[chunk]["text"],
        }


def test_a_short_page_is_read_whole_in_its_order_where_it_ranked() -> None:
    store = _Store()
    short, short_ids = store.page(4)
    other, other_ids = store.page(3)
    hits = [store.hit(short, short_ids[2], 0.9), store.hit(other, other_ids[0], 0.5)]
    got = whole_pages(store, hits, most_passages=4, room=60)
    assert [hit["chunk_id"] for hit in got] == [*short_ids, *other_ids]
    # The chosen passage keeps its own hit; the added ones say where they came from.
    assert got[2] is hits[0]
    assert got[0]["whole_page"] is True
    assert got[0]["text"] == "passage 0"
    assert "old" not in [hit["text"] for hit in got]


def test_a_long_page_keeps_only_its_chosen_passages() -> None:
    store = _Store()
    long, long_ids = store.page(9)
    hits = [store.hit(long, long_ids[5], 0.9)]
    assert whole_pages(store, hits, most_passages=8, room=60) == hits


def test_added_passages_stop_at_the_room_and_off_adds_none() -> None:
    store = _Store()
    first, first_ids = store.page(5)
    second, second_ids = store.page(5)
    hits = [store.hit(first, first_ids[0], 0.9), store.hit(second, second_ids[0], 0.8)]
    got = whole_pages(store, hits, most_passages=8, room=4)
    assert [hit["chunk_id"] for hit in got] == [*first_ids, second_ids[0]]
    assert whole_pages(store, hits, most_passages=0, room=60) == hits


def test_two_chosen_passages_of_one_page_are_not_repeated() -> None:
    store = _Store()
    page, ids = store.page(3)
    hits = [store.hit(page, ids[2], 0.9), store.hit(page, ids[0], 0.4)]
    got = whole_pages(store, hits, most_passages=8, room=60)
    assert [hit["chunk_id"] for hit in got] == ids


def test_the_limit_follows_the_window_unless_the_agent_sets_one() -> None:
    assert room_for(1_048_576).whole_page_passages == 8
    assert room_for(None).whole_page_passages == 0
    room = Room(
        top_k=60, per_document=4, tool_result_tokens=1, context_chars=1, whole_page_passages=8
    )
    assert whole_page_passages({}, room) == 8
    assert whole_page_passages({"knowledge": {"wholePagePassages": 0}}, room) == 0
    assert whole_page_passages({"knowledge": {"wholePagePassages": 3}}, room) == 3


def test_a_long_document_brings_its_first_passages_just_before_its_best_passage() -> None:
    """A long report names its publisher, authors and disclaimer on its first pages."""
    store = _Store()
    short, short_ids = store.page(2)
    report, report_ids = store.page(30)
    hits = [store.hit(short, short_ids[0], 0.9), store.hit(report, report_ids[20], 0.8)]
    hits.append(store.hit(report, report_ids[1], 0.4))
    got = whole_pages(store, hits, most_passages=8, room=60, front=3)
    # The short page is whole; the report's first passages, less the one already chosen,
    # come before its best passage, which keeps its own place and score.
    assert [hit["chunk_id"] for hit in got] == [
        *short_ids,
        report_ids[0],
        report_ids[2],
        report_ids[20],
        report_ids[1],
    ]
    assert got[2]["front_page"] is True
    assert got[4] is hits[1]


def test_the_first_passages_stop_at_the_room_and_off_adds_none() -> None:
    store = _Store()
    report, report_ids = store.page(30)
    hits = [store.hit(report, report_ids[20], 0.8)]
    got = whole_pages(store, hits, most_passages=0, room=2, front=5)
    assert [hit["chunk_id"] for hit in got] == [report_ids[0], report_ids[1], report_ids[20]]
    assert whole_pages(store, hits, most_passages=8, room=60, front=0) == hits


def test_the_first_passages_follow_the_window_and_the_agent_may_set_them() -> None:
    from ar_domain.knowledge.room import front_passages

    assert room_for(400_000).front_passages == 20
    assert room_for(100_000).front_passages == 6
    assert room_for(None).front_passages == 0
    assert front_passages({"knowledge": {"frontPassages": 0}}, room_for(400_000)) == 0
    assert front_passages({"knowledge": {"front_passages": 9}}, room_for(None)) == 9
