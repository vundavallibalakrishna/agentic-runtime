"""A section headed by a question keeps a passage of its own; other short sections join.

Short sections were joined up to the target size, so a page of questions and answers
became passages of three or four answers each, and each answer was a quarter of what a
search matched. Proof: unit.
"""

from ar_domain.knowledge.chunker import chunk_markdown

_ANSWER = (
    "Yes. The compliance solution gives live and automated updates for changes in "
    "legislation, from legal content providers, with location-specific content for each "
    "country the business operates in."
)


def test_each_question_and_its_answer_is_a_passage() -> None:
    page = "\n\n".join(
        f"## {question}\n\n{_ANSWER}"
        for question in (
            "Will it tell us when a law changes?",
            "Can we see it before signing?",
            "Do you have staff in Australia?",
        )
    )
    chunks = chunk_markdown(page, target_tokens=256)

    assert [chunk.heading_path[-1] for chunk in chunks] == [
        "Will it tell us when a law changes?",
        "Can we see it before signing?",
        "Do you have staff in Australia?",
    ]
    # The reader of a passage sees its text, so the question leads it.
    assert chunks[0].text.startswith("Will it tell us when a law changes?\n\n")
    assert _ANSWER in chunks[0].text


def test_short_sections_that_are_not_questions_still_join() -> None:
    page = (
        "## Address\n\n1 Main Street.\n\n## Telephone\n\n+27 11 000 0000.\n\n"
        "## Email\n\nhello@example.com"
    )
    assert len(chunk_markdown(page, target_tokens=256)) == 1


def test_a_question_with_only_a_word_of_answer_joins_too() -> None:
    page = "## Is it hosted?\n\nYes.\n\n## Is it on-premise?\n\nAlso."
    assert len(chunk_markdown(page, target_tokens=256)) == 1
