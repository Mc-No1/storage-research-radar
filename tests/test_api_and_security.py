import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from radar import config, http_client, storage
from radar.app import RadarHandler


class ApiAndSecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_db = config.DB_PATH
        self.orig_bkp = config.BACKUP_DIR
        self.orig_token = config.ADMIN_TOKEN
        config.DB_PATH = Path(self.tmp.name) / "radar.sqlite3"
        config.BACKUP_DIR = Path(self.tmp.name) / "backups"
        config.ADMIN_TOKEN = "unit-test-secret-token-12345"
        storage.setup()
        storage.upsert_item({
            "title": "国务院关于推进新型储能发展的若干意见",
            "url": "https://www.gov.cn/zhengce/demo-api-1",
            "source": "中国政府网",
            "kind": "政策文件",
            "published_at": "2026-12-10",
            "date_quality": "verified",
        })
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), RadarHandler)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        config.DB_PATH = self.orig_db
        config.BACKUP_DIR = self.orig_bkp
        config.ADMIN_TOKEN = self.orig_token
        self.tmp.cleanup()

    def test_public_endpoints_and_security_headers(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/health") as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(r.headers.get("X-Frame-Options"), "DENY")
            self.assertIn("default-src 'self'", r.headers.get("Content-Security-Policy", ""))
            self.assertTrue(json.loads(r.read())["ok"])

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/categories") as r:
            cats = json.loads(r.read())
            self.assertEqual(len(cats["kinds"]), 4)
            pol = next(k for k in cats["kinds"] if k["id"] == "政策文件")
            self.assertEqual(pol["count"], 1)
            self.assertIn("by_tech_by_kind", cats)
            self.assertIn("by_kind_by_tech", cats)
            self.assertEqual(cats["by_tech_by_kind"]["政策文件"].get("general"), 1)

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/") as r:
            html = r.read().decode("utf-8")
            self.assertIn("储能研究雷达", html)
            self.assertIn("./js/main.js", html)

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/daily") as r:
            daily = json.loads(r.read())
            self.assertEqual(daily["timezone"], "Asia/Shanghai")
            self.assertEqual(len(daily["days"]), 1)
            self.assertEqual(len(daily["items"]), 1)

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/js/main.js") as r:
            self.assertEqual(r.status, 200)
            self.assertIn("javascript", r.headers.get("Content-Type", ""))

        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/js/../app.py")
        self.assertEqual(ctx.exception.code, 404)

    def test_admin_auth_required_for_refresh_and_backup(self):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/refresh", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 403)

        req_ok = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/backup",
            method="POST",
            headers={"X-Admin-Token": "unit-test-secret-token-12345"},
        )
        with urllib.request.urlopen(req_ok) as r:
            self.assertEqual(r.status, 200)
            self.assertTrue(json.loads(r.read())["ok"])

    def test_ssrf_blocks_private_and_non_http_urls(self):
        import os

        for bad in ["http://127.0.0.1:8080/", "http://169.254.169.254/latest/meta-data/", "file:///etc/passwd", "http://localhost/", "http://10.0.0.1/"]:
            with self.subTest(url=bad):
                with self.assertRaises(http_client.FetchError):
                    http_client.validate_public_url(bad)

        # Even with RADAR_ALLOW_BENCHMARK_NET=1, loopback/metadata/RFC1918 MUST remain blocked
        old = os.environ.get("RADAR_ALLOW_BENCHMARK_NET")
        os.environ["RADAR_ALLOW_BENCHMARK_NET"] = "1"
        try:
            for bad in ["http://127.0.0.1:8080/", "http://169.254.169.254/", "http://10.0.0.1/", "http://192.168.1.1/"]:
                with self.subTest(benchmark_on=bad):
                    with self.assertRaises(http_client.FetchError):
                        http_client.validate_public_url(bad)
        finally:
            if old is None:
                os.environ.pop("RADAR_ALLOW_BENCHMARK_NET", None)
            else:
                os.environ["RADAR_ALLOW_BENCHMARK_NET"] = old


if __name__ == "__main__":
    unittest.main()
