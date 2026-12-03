"""Empty-result fallback keeps content wrapped in <nav>; normal pages are unaffected."""

from crawler.core.models import FetchResult
from crawler.core.parsers.html_parser import parse_html

TEXT = "Die Gemeinde hat die kommunale Wärmeplanung im Gemeinderat beschlossen und veröffentlicht."


def parse(html):
    return parse_html(
        FetchResult("https://x.test/", 200, "text/html", html.encode(), {}), "https://x.test/"
    )


def test_content_inside_nav_wrapper_is_recovered_and_flagged():
    page = (
        "<html><body><nav><ul><li><a href='/a'>Start</a></li></ul>"
        f"<h1>Klimaschutz</h1><p>{TEXT}</p></nav></body></html>"
    )
    result = parse(page)
    assert any(TEXT in s.text for s in result.segments)
    assert result.meta.get("parse_fallback") == "nav_content_wrapper"


def test_real_navigation_only_page_stays_empty():
    page = (
        "<html><body><nav><ul><li><a href='/a'>Start</a></li>"
        "<li><a href='/b'>Rathaus</a></li></ul></nav></body></html>"
    )
    result = parse(page)
    assert result.segments == [] and "parse_fallback" not in result.meta


def test_page_with_default_segments_is_not_reparsed():
    page = (
        "<html><body><nav><h1>Logo</h1><a href='/a'>Menü Start Rathaus</a></nav>"
        f"<main><p>{TEXT}</p></main></body></html>"
    )
    result = parse(page)
    assert [s.text for s in result.segments] == [TEXT]
    assert "parse_fallback" not in result.meta
