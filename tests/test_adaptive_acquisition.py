"""Pure-function checks for the adaptive acquisition policy (no network)."""

import gzip

from research.bavaria.adaptive_acquisition import (
    delay_adjusted_budget,
    document_budget,
    parse_sitemap,
    url_priority,
)


def test_budget_grows_with_population_and_respects_delay():
    assert document_budget(None) == 15
    assert document_budget(1_500) < document_budget(10_000) < document_budget(150_000)
    assert delay_adjusted_budget(50, 0) == 50
    assert delay_adjusted_budget(50, 30) == 20
    assert delay_adjusted_budget(50, 600) == 3


def test_url_priority_orders_topic_over_hub_and_skips_noise():
    topic, kind = url_priority("https://x.de/umwelt/klimaschutz/waermeplanung", "Wärmeplanung")
    hub, hub_kind = url_priority("https://x.de/rathaus/bauen-wohnen", "Bauen & Wohnen")
    assert kind == "topic" and hub_kind == "hub" and topic > hub
    assert url_priority("https://x.de/impressum", "Impressum")[1] == "skip"
    assert url_priority("https://x.de/bilder/foto.jpg", "")[1] == "skip"
    assert url_priority("https://x.de/fundsachen", "Fundsachen")[1] == "other"
    pdf, _ = url_priority("https://x.de/klimaschutzkonzept.pdf", "")
    assert pdf > topic


def test_sitemap_and_index_parsing_including_gzip():
    urlset = (
        b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<url><loc>https://x.de/klima</loc></url><url><loc> https://x.de/a </loc></url></urlset>"
    )
    index = (
        b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<sitemap><loc>https://x.de/sitemap-pages.xml</loc></sitemap></sitemapindex>"
    )
    assert parse_sitemap(urlset) == (["https://x.de/klima", "https://x.de/a"], [])
    assert parse_sitemap(index) == ([], ["https://x.de/sitemap-pages.xml"])
    assert parse_sitemap(gzip.compress(urlset))[0][0] == "https://x.de/klima"
    assert parse_sitemap(b"<html>not xml") == ([], [])


def test_network_failures_are_not_site_failures():
    from research.bavaria.adaptive_acquisition import is_network_failure

    assert is_network_failure(
        "HTTPSConnectionPool(host='x.de'): Max retries (NameResolutionError: Failed to resolve)"
    )
    assert not is_network_failure("ROBOTS_UNAVAILABLE:503")
    assert not is_network_failure("('Connection aborted.', RemoteDisconnected('Remote end'))")
