import io
import json
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pipeline import fetch_news

ARTICLE = {"id": "a1", "title": "Story", "published": "2026-12-25"}


def refused(code):
    return urllib.error.HTTPError("https://news.google.com", code, "refused", {}, None)


class FetchNewsTests(unittest.TestCase):
    def run_main(self, fetch):
        """Run main() on two searches with no real waiting. Returns the saved articles (None if not saved)."""
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "pipeline" / "news_raw.json"
            out.parent.mkdir()
            with (
                patch.object(fetch_news, "HERE", out.parent),
                patch.object(fetch_news, "OUT", out),
                patch.object(fetch_news, "QUERIES", ["first", "second"]),
                patch.object(fetch_news, "fetch", side_effect=fetch),
                patch.object(fetch_news.time, "sleep"),
                patch("sys.argv", ["fetch_news.py"]),
                redirect_stdout(io.StringIO()),
            ):
                try:
                    fetch_news.main()
                finally:
                    self.saved = json.loads(out.read_text()) if out.exists() else None
        return self.saved

    def test_retries_a_refused_search(self):
        self.assertEqual(self.run_main([refused(429), [ARTICLE], []]), [ARTICLE])

    def test_skips_a_search_that_stays_refused_and_keeps_the_rest(self):
        self.assertEqual(self.run_main([[ARTICLE], refused(429), refused(503), TimeoutError()]), [ARTICLE])

    def test_fails_when_every_search_is_refused(self):
        with self.assertRaises(SystemExit):
            self.run_main([refused(429)] * 6)
        self.assertIsNone(self.saved)

    def test_does_not_hide_other_errors(self):
        with self.assertRaises(urllib.error.HTTPError):
            self.run_main([refused(404)])


if __name__ == "__main__":
    unittest.main()
