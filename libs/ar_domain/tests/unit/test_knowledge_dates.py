"""A knowledge document's dates come from its own standard metadata, and passages show them.

Without them a 2015 announcement or a 2018 job title read as current, and the assistant
stated them as today's facts. Proof: unit.
"""

import io
import zipfile

from ar_domain.knowledge.dates import date_note, document_dates, hit_dates, note_dates

_LD = """<!doctype html><html><head>
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[
 {"@type":"Organization","name":"Example","foundingDate":"2002-01-01"},
 {"@type":"Article","datePublished":"2018-07-03T10:12:01+00:00",
  "dateModified":"2022-06-17T13:54:51+00:00"}]}</script>
</head><body><p>Third-party risk.</p></body></html>"""

_OG = """<!doctype html><html><head>
<meta property="article:published_time" content="2017-04-10T05:13:12+00:00" />
<meta property="article:modified_time" content="2021-01-02T00:00:00+00:00" />
</head><body><p>News.</p></body></html>"""

_TIME_ONLY = """<!doctype html><html><body><article>
<time datetime="2020-04-07T10:00:08+02:00">7 April 2020</time><p>Post.</p>
</article></body></html>"""


def test_a_page_dates_itself_with_schema_org_first() -> None:
    assert document_dates(_LD.encode(), "text/html") == {
        "published_at": "2018-07-03",
        "modified_at": "2022-06-17",
    }


def test_open_graph_and_time_tags_are_read_when_there_is_no_schema_org() -> None:
    assert document_dates(_OG.encode(), "text/html") == {
        "published_at": "2017-04-10",
        "modified_at": "2021-01-02",
    }
    assert document_dates(_TIME_ONLY.encode(), "text/html") == {"published_at": "2020-04-07"}


def test_an_organization_node_is_not_the_page_date() -> None:
    page = (
        '<html><head><script type="application/ld+json">'
        '{"@type":"Organization","foundingDate":"2002-01-01","datePublished":"2002-01-01"}'
        "</script></head><body><p>About.</p></body></html>"
    )
    assert document_dates(page.encode(), "text/html") == {}


def test_word_and_pdf_files_give_their_own_dates() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "docProps/core.xml",
            '<cp:coreProperties xmlns:dcterms="http://purl.org/dc/terms/">'
            '<dcterms:created xsi:type="dcterms:W3CDTF">2024-03-05T09:00:00Z</dcterms:created>'
            '<dcterms:modified xsi:type="dcterms:W3CDTF">2025-01-20T09:00:00Z</dcterms:modified>'
            "</cp:coreProperties>",
        )
    word = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert document_dates(buffer.getvalue(), word) == {
        "published_at": "2024-03-05",
        "modified_at": "2025-01-20",
    }
    pdf = b"%PDF-1.7\n1 0 obj << /CreationDate (D:20250815120000Z) /ModDate (D:20250901) >>"
    assert document_dates(pdf, "application/pdf") == {
        "published_at": "2025-08-15",
        "modified_at": "2025-09-01",
    }


def test_nothing_is_guessed_from_text_or_broken_files() -> None:
    assert document_dates(b"Posted on 3 July 2018.", "text/plain") == {}
    word = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert document_dates(b"not a zip", word) == {}
    assert document_dates(b'<html><time datetime="0001-01-01">x</time></html>', "text/html") == {}


def test_a_document_keeps_its_dates_and_a_sitemap_date_fills_a_missing_modified() -> None:
    document: dict[str, object] = {"mime_type": "text/html", "metadata": {"etag": "a"}}
    note_dates(document, _TIME_ONLY.encode())
    assert document["metadata"] == {"etag": "a", "published_at": "2020-04-07"}
    assert document["source_modified_at"] is not None

    hinted: dict[str, object] = {"mime_type": "text/html", "version_hint": "2023-05-01"}
    note_dates(hinted, b"<html><body><p>No dates here.</p></body></html>")
    assert hinted["metadata"] == {"modified_at": "2023-05-01"}


def test_a_passage_label_says_when_its_page_was_written() -> None:
    hit = hit_dates({"metadata": {"published_at": "2018-07-03", "modified_at": "2022-06-17"}})
    assert date_note(hit) == " · published 3 July 2018"
    assert date_note({"modified_at": "2026-08-14"}) == " · updated 14 August 2026"
    assert date_note({}) == ""
