from datetime import date, timedelta
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import unittest

from tools.generate_entry_pages import (
    ROOT, SITE_URL, generate_site, render_page_assets, render_reader_controls, render_site_header, render_site_footer,
)


MONTH_SLUGS = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)


def load_data(filename):
    return json.loads((ROOT / "data" / filename).read_text(encoding="utf-8"))


class GeneratedSiteTests(unittest.TestCase):
    def test_day_and_collection_navigation_cover_the_same_approved_readings(self):
        entries = load_data("entries.json")
        routes = load_data("routes.json")
        assignments = load_data("entry_topics.json")
        taxonomy = load_data("topic_taxonomy.json")
        steps = {}
        for date_key, route in routes.items():
            html = (ROOT / route.lstrip("/") / "index.html").read_text()
            match = re.search(r'id="collection-data">(.+?)</script>', html)
            self.assertIsNotNone(match, route)
            steps[date_key] = json.loads(match.group(1))
            self.assertEqual(set(steps[date_key]), {
                f"{facet}={slug}"
                for field, facet in (("topics", "topic"), ("reader_needs", "need"))
                for slug in assignments[date_key][field]
            })
            for key in steps[date_key]:
                self.assertIn(f'href="/explore/?{key}"', html)

        for field, facet in (("topics", "topic"), ("reader_needs", "need")):
            for group in taxonomy[field]:
                slug = group["slug"]
                key = f"{facet}={slug}"
                members = [e for e in entries if slug in assignments[e["mmdd"]][field]]
                for i, member in enumerate(members):
                    step = steps[member["mmdd"]][key]
                    self.assertEqual(step["name"], group["name"])
                    self.assertEqual((step["number"], step["total"]), (i + 1, len(members)))
                    self.assertEqual(step.get("previous"), routes[members[i - 1]["mmdd"]] if i else None)
                    if i + 1 == len(members):
                        self.assertNotIn("next", step)
                    else:
                        self.assertEqual(step["next"], routes[members[i + 1]["mmdd"]])
                        self.assertEqual(step["next_title"], members[i + 1]["title"])

    def test_shared_reader_controls_and_navigation_match_the_static_pages(self):
        for name, page in (("index", "home"), ("about", "about"), ("copyright", "copyright")):
            html = (ROOT / f"{name}.html").read_text()
            self.assertIn(render_page_assets("", page), html)
            self.assertIn(render_site_header("", page), html)
            self.assertIn(render_site_footer(""), html)
            if page == "home":
                self.assertIn(render_reader_controls(), html)

    def test_all_calendar_dates_match_generated_routes_and_pages(self):
        entries = load_data("entries.json")
        leap_year = date(2024, 1, 1)
        dates = [leap_year + timedelta(days=offset) for offset in range(366)]
        self.assertEqual(
            [entry["mmdd"] for entry in entries],
            [day.strftime("%m%d") for day in dates],
        )
        self.assertEqual(
            [(entry["month"], entry["day"]) for entry in entries],
            [(day.month, day.day) for day in dates],
        )

        routes = load_data("routes.json")
        self.assertEqual(routes, {
            day.strftime("%m%d"): f"/entries/{MONTH_SLUGS[day.month - 1]}-{day.day}/"
            for day in dates
        })
        with TemporaryDirectory() as temporary:
            output = Path(temporary)
            generate_site(
                entries, load_data("esv_cache.json"), output, SITE_URL,
                load_data("topic_taxonomy.json"), load_data("entry_topics.json"),
            )
            dated_pages = {Path(url.lstrip("/")) / "index.html" for url in routes.values()}
            self.assertEqual(
                {page.relative_to(ROOT) for page in (ROOT / "entries").glob("*/index.html")},
                dated_pages,
            )
            generated = dated_pages | {
                Path("explore/index.html"), Path("data/routes.json"),
                Path("data/search-index.json"), Path("robots.txt"),
            }
            stale = sorted(
                str(path) for path in generated
                if (ROOT / path).read_bytes() != (output / path).read_bytes()
            )
            self.assertFalse(stale, f"Regenerate with python3 tools/generate_entry_pages.py: {stale[:10]}")

    def test_esv_cache_is_optional_and_matches_source_references(self):
        entries = {entry["mmdd"]: entry for entry in load_data("entries.json")}
        cache = load_data("esv_cache.json")
        for mmdd, record in cache.items():
            with self.subTest(date=mmdd):
                self.assertIn(mmdd, entries)
                self.assertEqual(record["ref"], entries[mmdd]["verse_ref"])
                self.assertTrue(record["text"].strip())

    def test_esv_source_cache_is_excluded_and_legacy_upload_is_denied(self):
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text()
        self.assertIn("**/data/esv_cache.json", workflow.split("exclude: |")[1].split())
        self.assertRegex((ROOT / ".htaccess").read_text(),
                         r'<Files "esv_cache\.json">\s+Require all denied\s+</Files>')

    def test_local_environment_files_are_neither_tracked_nor_deployed(self):
        tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
        secrets = [
            path for path in tracked.decode().split("\0")
            if Path(path).name == ".env" or Path(path).name.startswith(".env.")
        ]
        self.assertEqual(secrets, [])
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
        lines = [line.strip() for line in workflow.splitlines()]
        self.assertIn("**/.env", lines)
        self.assertIn("**/.env.*", lines)
