"""Regression checks for public data splits and release validation."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import export_static
import verify_site


class BrowserDataTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.full = {
            "generated_at": "2026-12-28 12:00", "sync": {"sources": {}}, "changes": [],
            "artists": [{"id": "sgqt"}, {"id": "zhangyuan"}],
            "events": [
                {"uid": str(i), "event_date": event_date, "end_date": end, "created_at": "ignored"}
                for i, (event_date, end) in enumerate([
                    ("2026-10-13", ""), ("2026-11-21", "2026-12-29"), ("2026-12-14", ""), ("2027-01-01", "")
                ])
            ],
            "feeds": [{"uid": str(i), "artist_id": "sgqt" if i >= 98 else "zhangyuan",
                       "published_at": f"2026-12-25 10:{59-i//2:02d}", "images": ["poster"]}
                      for i in range(102)],
        }

    def split(self):
        with patch.object(export_static, "DOCS_DATA_DIR", self.root):
            export_static.write_browser_data(self.full)
        return [json.loads((self.root / f"{f}.json").read_bytes()) for f in ("current", "history")]

    def test_split_keeps_upcoming_multiday_and_every_artist(self):
        current, older = self.split()
        self.assertEqual([e["uid"] for e in older["events"]], ["0"])
        self.assertEqual(len(current["feeds"]), 96)
        self.assertEqual(sum(e["artist_id"] == "sgqt" for e in current["feeds"]), 4)
        self.assertNotIn("created_at", current["events"][0])
        self.assertEqual(current["feeds"][0]["images"], ["poster"])
        verify_site.check_data(self.full, current, older)

    def test_rejects_mixed_deployments_and_duplicated_or_private_data(self):
        current, older = self.split()
        self.full["events"][0]["city"] = "广州"
        latest, _ = self.split()
        with self.assertRaisesRegex(ValueError, "deployment"):
            verify_site.check_data(self.full, latest, older)
        current, older = self.split()
        older["feeds"].append(current["feeds"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            verify_site.check_data(self.full, current, older)
        with self.assertRaisesRegex(ValueError, "private"):
            verify_site.check_public({"sync": [{"weibo_cookie": "test"}]})
