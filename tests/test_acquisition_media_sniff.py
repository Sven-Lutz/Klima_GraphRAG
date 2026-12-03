"""Missing Content-Type: accept only unambiguous HTML; never override declared types."""

import pytest

from research.bavaria.acquisition import effective_media


@pytest.mark.parametrize(
    "media, body, expected",
    [
        ("", b"<!DOCTYPE html><html><body>x</body></html>", "text/html; sniffed=no-content-type"),
        ("", b"\xef\xbb\xbf\n  <html lang='de'>", "text/html; sniffed=no-content-type"),
        ("", b"PK\x03\x04 docx bytes", ""),
        ("", b"User-agent: *\nDisallow:", ""),
        ("", b"<?xml version='1.0'?><rss>", ""),
        ("", b"", ""),
        ("text/plain", b"<!DOCTYPE html><html>", "text/plain"),
        ("Text/HTML; charset=UTF-8", b"anything", "text/html; charset=utf-8"),
    ],
)
def test_effective_media(media, body, expected):
    assert effective_media(media, body) == expected
