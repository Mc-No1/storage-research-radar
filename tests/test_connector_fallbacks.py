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


if __name__ == "__main__":
    unittest.main()
