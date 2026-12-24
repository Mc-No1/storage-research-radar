"""Unit tests for IRENA RSS/HTML fallback and Nature Energy multi-channel fallback."""
from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from radar.connectors import reports, research
from radar.http_client import FetchError, HttpResponse


def _resp(url: str, body: str, ctype: str = "text/xml") -> HttpResponse:
    return HttpResponse(url=url, status=200, body=body.encode("utf-8"), content_type=ctype, charset="utf-8", headers={})


class ConnectorFallbackTests(unittest.TestCase):
    def test_irena_prefers_rss_and_dedupes_bilingual_link(self) -> None:
        rss = """<rss version="2.0"><channel><title>Publications</title>
        <item>
          <title>构建新型电力系统的解决方案：电网、储能与水电的作用</title>
          <link>https://www.irena.org/Publications/2026/Nov/Solutions-storage</link>
          <description>探讨电网、储能与水电的灵活性作用。</description>
          <pubDate>Fri, 13 Nov 2026 00:00:00 GMT</pubDate>
        </item>
        <item>
          <title>Solutions for building a new power system: The role of grids, storage and hydropower</title>
          <link>https://www.irena.org/Publications/2026/Nov/Solutions-storage</link>
          <description>English duplicate link.</description>
          <pubDate>Fri, 13 Nov 2026 00:00:00 GMT</pubDate>
        </item>
        </channel></rss>"""
        with patch.object(reports, "fetch_url", return_value=_resp("https://www.irena.org/iapi/rssfeed/Publications", rss)):
            recs, cand = reports.fetch_irena_publications(30, "daily")
        self.assertEqual(cand, 2)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["published_at"], "2026-11-13")
        self.assertEqual(recs[0]["published_precision"], "day")
        self.assertEqual(recs[0]["date_evidence"], "irena:rss-pubDate")
        self.assertEqual(recs[0]["language"], "zh")
        self.assertIn("灵活性", recs[0]["summary"])

    def test_irena_falls_back_to_html_when_rss_blocked(self) -> None:
        html = """<!-- Publication #START -->
        <a href="/Publications/2026/Dec/Grid-scale-battery-storage"><h4>Grid-scale battery storage outlook</h4></a>
        <div class="date">December 2026</div>
        <!-- Publication #END -->"""

        def fake_fetch(url: str, **kwargs):
            if "iapi/rssfeed" in url:
                raise FetchError("access_denied", "HTTP 403", status=403)
            return _resp(url, html, "text/html")

        with patch.object(reports, "fetch_url", side_effect=fake_fetch):
            recs, cand = reports.fetch_irena_publications(30, "daily")
        self.assertEqual(cand, 1)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["date_evidence"], "irena:card-date")

    def test_irena_falls_back_to_google_news_index_strictly_scoped(self) -> None:
        gnews_rss = """<rss version="2.0"><channel><title>Google News</title>
        <item>
          <title>Unlocking battery storage potential for mini-grids - International Renewable Energy Agency (IRENA)</title>
          <link>https://news.google.com/rss/articles/REAL_IRENA_ITEM</link>
          <pubDate>Mon, 31 Aug 2026 07:00:00 GMT</pubDate>
          <source url="https://www.irena.org">IRENA</source>
        </item>
        <item>
          <title>Third party blog citing IRENA battery storage report</title>
          <link>https://news.google.com/rss/articles/THIRD_PARTY</link>
          <pubDate>Tue, 01 Sep 2026 07:00:00 GMT</pubDate>
          <source url="https://example-blog.com">Blog</source>
        </item>
        </channel></rss>"""

        def fake_cloud_waf(url: str, **kwargs):
            from urllib.parse import urlsplit
            if (urlsplit(url).hostname or "").endswith("irena.org"):
                raise FetchError("access_denied", "HTTP 403", status=403)
            return _resp(url, gnews_rss, "application/xml")

        with patch.object(reports, "fetch_url", side_effect=fake_cloud_waf):
            recs, cand = reports.fetch_irena_publications(30, "daily")
        self.assertEqual(cand, 4)  # 2 queries x 2 mock items, deduped to 1 IRENA report
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["title"], "Unlocking battery storage potential for mini-grids")
        self.assertEqual(recs[0]["published_at"], "2026-08-31")
        self.assertEqual(recs[0]["date_evidence"], "google-news:irena-pubDate")

    def test_report_month_and_day_dedupe_upgrades_precision(self) -> None:
        import tempfile
        from pathlib import Path
        from radar.storage import connect, setup, upsert_item

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "t.sqlite3"
            setup(db)
            r1 = upsert_item(
                {
                    "title": "Unlocking battery storage potential for sustainable mini-grids",
                    "url": "https://www.irena.org/Publications/2026/Aug/Unlocking-battery-storage",
                    "source": "IRENA · 国际可再生能源署",
                    "kind": "市场报告",
                    "published_at": "2026-08",
                    "published_precision": "month",
                    "date_quality": "verified",
                    "credibility_tier": "S0",
                },
                db_path=db,
            )
            r2 = upsert_item(
                {
                    "title": "Unlocking battery storage potential for sustainable mini-grids",
                    "url": "https://news.google.com/rss/articles/CBMiTEST",
                    "source": "IRENA · 国际可再生能源署(索引)",
                    "kind": "市场报告",
                    "published_at": "2026-08-31",
                    "published_precision": "day",
                    "date_quality": "verified",
                    "credibility_tier": "S0",
                },
                db_path=db,
            )
            self.assertEqual(r1, "inserted")
            self.assertEqual(r2, "updated")
            with connect(db) as cn:
                rows = cn.execute("SELECT url, published_at, published_precision FROM items").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["url"], "https://www.irena.org/Publications/2026/Aug/Unlocking-battery-storage")
            self.assertEqual(rows[0]["published_at"], "2026-08-31")
            self.assertEqual(rows[0]["published_precision"], "day")

    def test_nature_energy_openalex_primary_and_crossref_fallback(self) -> None:
        oa_payload = json.dumps(
            {
                "results": [
                    {
                        "title": "Solid-state lithium battery interface stability",
                        "doi": "https://doi.org/10.1038/s41560-026-99999-1",
                        "publication_date": "2026-12-15",
                        "type": "article",
                        "abstract_inverted_index": {"Stable": [0], "electrolyte": [1]},
                    },
                    {
                        "title": "Author Correction: Solid-state lithium battery",
                        "doi": "https://doi.org/10.1038/s41560-026-99999-2",
                        "publication_date": "2026-12-16",
                        "type": "erratum",
                    },
                ]
            }
        )
        with patch.object(research, "fetch_url", return_value=_resp("https://api.openalex.org/works", oa_payload, "application/json")):
            recs, cand = research.fetch_nature_energy(30, "daily")
        self.assertEqual(cand, 2)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["date_evidence"], "openalex-issn:publication_date")
        self.assertEqual(recs[0]["summary"], "Stable electrolyte")

        cr_payload = json.dumps(
            {
                "message": {
                    "items": [
                        {
                            "DOI": "10.1038/s41560-026-88888-1",
                            "title": ["High-loading solid-state battery cathodes"],
                            "published-online": {"date-parts": [[2026, 12, 14]]},
                            "type": "journal-article",
                        }
                    ]
                }
            }
        )

        def fake_fallback(url: str, **kwargs):
            if "openalex.org" in url:
                raise FetchError("rate_limited", "HTTP 429", status=429)
            return _resp(url, cr_payload, "application/json")

        with patch.object(research, "fetch_url", side_effect=fake_fallback):
            recs2, cand2 = research.fetch_nature_energy(30, "daily")
        self.assertEqual(cand2, 1)
        self.assertEqual(len(recs2), 1)
        self.assertEqual(recs2[0]["date_evidence"], "crossref-issn:published-online")

    def test_nature_energy_falls_back_to_rdf_rss(self) -> None:
        rdf = """<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
          xmlns="http://purl.org/rss/1.0/"
          xmlns:dc="http://purl.org/dc/elements/1.1/"
          xmlns:prism="http://prismstandard.org/namespaces/basic/2.0/">
          <item>
            <title>All-solid-state lithium battery pack design</title>
            <link>https://www.nature.com/articles/s41560-026-77777-1</link>
            <dc:date>2026-12-20</dc:date>
            <prism:doi>10.1038/s41560-026-77777-1</prism:doi>
          </item>
        </rdf:RDF>"""

        def fake_all_fail_to_rss(url: str, **kwargs):
            if "openalex.org" in url:
                raise FetchError("timeout", "timeout")
            if "crossref.org" in url:
                raise FetchError("timeout", "timeout")
            return _resp(url, rdf, "application/xml")

        with patch.object(research, "fetch_url", side_effect=fake_all_fail_to_rss):
            recs, cand = research.fetch_nature_energy(30, "daily")
        self.assertEqual(cand, 1)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["published_at"], "2026-12-20")
        self.assertEqual(recs[0]["doi"], "10.1038/s41560-026-77777-1")

    def test_ember_prefers_wp_api_and_falls_back_to_google_news(self) -> None:
        wp_payload = json.dumps(
            [
                {
                    "date": "2026-12-03T01:00:00",
                    "link": "https://ember-energy.org/latest-insights/battery-storage-britain",
                    "title": {"rendered": "Battery storage is plugging in at retired coal power sites"},
                    "excerpt": {"rendered": "<p>Over a third of retired coal sites now host batteries.</p>"},
                },
                {
                    "date": "2026-12-01T00:00:00",
                    "link": "https://ember-energy.org/latest-insights/methane-study",
                    "title": {"rendered": "Coal mine methane measurement"},
                    "excerpt": {"rendered": "<p>Unrelated methane note.</p>"},
                },
            ]
        )
        with patch.object(reports, "fetch_url", return_value=_resp("https://ember-energy.org/wp-json/wp/v2/insight_page", wp_payload, "application/json")):
            recs, cand = reports.fetch_ember_insights(30, "daily")
        self.assertEqual(cand, 2)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["published_at"], "2026-12-03")
        self.assertEqual(recs[0]["date_evidence"], "ember:wp-api-date")
        self.assertIn("retired coal sites", recs[0]["summary"])

        gnews_rss = """<rss version="2.0"><channel><title>Google News</title>
        <item>
          <title>Battery storage accelerates grid flexibility - Ember Energy</title>
          <link>https://news.google.com/rss/articles/EMBER_REAL</link>
          <pubDate>Tue, 15 Dec 2026 07:00:00 GMT</pubDate>
          <source url="https://ember-energy.org">Ember Energy</source>
        </item>
        <item>
          <title>Some blog mentioning Ember battery report</title>
          <link>https://news.google.com/rss/articles/OTHER</link>
          <pubDate>Wed, 16 Dec 2026 07:00:00 GMT</pubDate>
          <source url="https://other-news.example">Other</source>
        </item>
        </channel></rss>"""

        def fake_ember_waf(url: str, **kwargs):
            from urllib.parse import urlsplit
            if (urlsplit(url).hostname or "").endswith("ember-energy.org"):
                raise FetchError("access_denied", "HTTP 403", status=403)
            return _resp(url, gnews_rss, "application/xml")

        with patch.object(reports, "fetch_url", side_effect=fake_ember_waf):
            recs2, cand2 = reports.fetch_ember_insights(30, "daily")
        self.assertEqual(cand2, 2)
        self.assertEqual(len(recs2), 1)
        self.assertEqual(recs2[0]["title"], "Battery storage accelerates grid flexibility")
        self.assertEqual(recs2[0]["published_at"], "2026-12-15")
        self.assertEqual(recs2[0]["date_evidence"], "google-news:ember-pubDate")

    def test_arxiv_falls_back_to_openalex_on_empty_rss(self) -> None:
        empty_rss = "<rss version='2.0'><channel><title>cond-mat.mtrl-sci updates</title></channel></rss>"
        oa_payload = json.dumps(
            {
                "results": [
                    {
                        "title": "Solid-state electrolyte interface for lithium-metal battery",
                        "doi": "https://doi.org/10.48550/arxiv.2612.90001",
                        "publication_date": "2026-12-18",
                        "abstract_inverted_index": {"All-solid-state": [0], "battery": [1]},
                    },
                    {
                        "title": "Networked Quantum Batteries via Ising Criticality",
                        "doi": "https://doi.org/10.48550/arxiv.2612.90002",
                        "publication_date": "2026-12-18",
                    },
                ]
            }
        )

        def fake_arxiv(url: str, **kwargs):
            if "rss.arxiv.org" in url:
                return _resp(url, empty_rss, "application/xml")
            return _resp(url, oa_payload, "application/json")

        with patch.object(research, "fetch_url", side_effect=fake_arxiv):
            recs, cand = research.fetch_arxiv_rss(14, "daily")
        self.assertEqual(cand, 2)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["date_evidence"], "openalex-arxiv:publication_date")
        self.assertTrue(recs[0]["is_preprint"])

    def test_openalex_falls_back_to_openaire_on_429(self) -> None:
        openaire_payload = json.dumps(
            {
                "results": [
                    {
                        "mainTitle": "All-solid-state lithium battery sulfide electrolyte interface",
                        "publicationDate": "2026-12-10",
                        "pids": [{"scheme": "doi", "value": "10.1016/j.est.2026.999999"}],
                        "container": {"name": "Journal of Energy Storage"},
                        "descriptions": ["Interfacial stability of all-solid-state lithium battery."],
                    },
                    {
                        "mainTitle": "Dataset on Zenodo battery pack",
                        "publicationDate": "2026-12-10",
                        "pids": [{"scheme": "doi", "value": "10.5281/zenodo.123456"}],
                        "container": {"name": "Zenodo"},
                    },
                ]
            }
        )

        def fake_oa_429(url: str, **kwargs):
            if "openalex.org" in url:
                raise FetchError("rate_limited", "HTTP 429", status=429)
            return _resp(url, openaire_payload, "application/json")

        with patch.object(research, "fetch_url", side_effect=fake_oa_429):
            recs, cand = research.fetch_openalex(30, "daily")
        self.assertGreaterEqual(cand, 2)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["date_evidence"], "openaire:publicationDate")
        self.assertEqual(recs[0]["doi"], "10.1016/j.est.2026.999999")
        self.assertIn("Journal of Energy Storage", recs[0]["source"])

    def test_arxiv_falls_back_to_atom_api_when_openalex_429(self) -> None:
        empty_rss = "<rss version='2.0'><channel><title>empty</title></channel></rss>"
        atom_xml = """<feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <id>https://arxiv.org/abs/2612.99999</id>
            <title>Sulfide solid-state electrolyte for lithium-metal battery</title>
            <summary>All-solid-state lithium battery electrochemical performance.</summary>
            <published>2026-12-20T12:00:00Z</published>
          </entry>
        </feed>"""

        def fake_chain(url: str, **kwargs):
            if "rss.arxiv.org" in url:
                return _resp(url, empty_rss, "application/xml")
            if "openalex.org" in url:
                raise FetchError("rate_limited", "HTTP 429", status=429)
            return _resp(url, atom_xml, "application/atom+xml")

        with patch.object(research, "fetch_url", side_effect=fake_chain):
            recs, cand = research.fetch_arxiv_rss(14, "daily")
        self.assertEqual(cand, 1)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["date_evidence"], "arxiv-api:published")
        self.assertEqual(recs[0]["published_at"], "2026-12-20")


if __name__ == "__main__":
    unittest.main()
