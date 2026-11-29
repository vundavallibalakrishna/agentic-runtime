"""A page added to a collection by its address is read like a page of a crawled site.

The address's HTML had its tags stripped, so the page's scripts, styles and icons were
indexed as text: an article added this way became 47 passages of SVG paths. Proof: unit.
"""

from ar_domain.knowledge.members import _read_fetched

_PAGE = """<!doctype html><html><head><title>Third-party risk - Example</title>
<style>.x{color:red}</style><script>window.track = 1;</script></head><body>
<nav><a href="/">Home</a> <a href="/about">About</a></nav>
<main><article><h1>Managing third-party risk</h1>
<svg viewBox="0 0 24 24"><path d="M1.55 21.76 6.03 21.76"/></svg>
<div>Your company is responsible for the actions of your partners, so assess and monitor
every supplier that handles your data.</div>
</article></main></body></html>"""


def test_an_html_page_is_read_for_what_it_says() -> None:
    title, passages = _read_fetched(_PAGE, "", "https://example.com/third-party")
    text = " ".join(row["text"] for row in passages)

    assert title == "Third-party risk - Example"
    assert "responsible for the actions of your partners" in text
    for noise in ("color:red", "window.track", "M1.55", "Home"):
        assert noise not in text, noise


def test_a_title_given_by_the_person_wins() -> None:
    title, _ = _read_fetched(_PAGE, "Supplier guidance", "https://example.com/third-party")
    assert title == "Supplier guidance"


def test_plain_text_is_read_as_before() -> None:
    title, passages = _read_fetched("The visitor desk opens at 07:15.", "Desk", "https://e.x/")
    assert title == "Desk"
    assert "07:15" in passages[0]["text"]
