from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from os import environ
from pathlib import Path
from threading import Thread
import unittest

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parent.parent
START_ENTRY = "entries/january-1/"
LEAP_ENTRY = "entries/february-29/"
ROUTE_MAP = "**/data/routes.json"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(QuietHandler, directory=ROOT)
        )
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/"

        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(
            executable_path=environ.get("LINCOLN_CHROMIUM_PATH")
        )
        cls.addClassCleanup(cls.browser.close)

    @contextmanager
    def page(self, **options):
        context = self.browser.new_context(**options)
        context.route(
            "**/*",
            lambda route: route.continue_()
            if route.request.url.startswith(self.url)
            else route.abort(),
        )
        page = context.new_page()
        script_errors = []
        page.on("pageerror", lambda error: script_errors.append(str(error)))
        try:
            yield page
            self.assertEqual(script_errors, [])
        finally:
            context.close()

    def test_home_renders_client_date_and_updates_reading_and_permalink(self):
        with self.page(timezone_id="America/Los_Angeles") as page:
            page.clock.set_fixed_time(datetime(2026, 3, 1, 2, tzinfo=timezone.utc))
            page.goto(self.url)
            expect(page.locator("#devotionalContent")).to_have_attribute("data-entry-mmdd", "0228")

            page.locator("#datePicker").fill("2024-02-29")
            expect(page.locator("#entryDisplayDate")).to_have_text("February 29")
            expect(page.locator("#devotionLink")).to_have_attribute(
                "href", "/entries/february-29/"
            )

            page.locator("#nextDayBtn").click()
            expect(page.locator("#entryDisplayDate")).to_have_text("March 1")
            page.locator("#prevDayBtn").click()
            expect(page.locator("#entryDisplayDate")).to_have_text("February 29")

    def test_theme_follows_system_and_persists_an_explicit_preference(self):
        with self.page(color_scheme="dark") as page:
            page.goto(self.url)
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.get_by_role("button", name="Light mode").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "light")
            page.goto(self.url + LEAP_ENTRY)
            expect(page.locator("html")).to_have_attribute("data-theme", "light")

    def test_static_picker_navigates_to_leap_day(self):
        with self.page() as page:
            page.goto(self.url + START_ENTRY)
            page.locator('input[type="date"]').fill("2024-02-29")
            page.wait_for_url(self.url + LEAP_ENTRY)
            expect(page.locator("article h1")).to_be_visible()

    def test_failed_date_jump_announces_feedback_and_retries_the_same_date(self):
        routes = json.loads((ROOT / "data/routes.json").read_text(encoding="utf-8"))
        del routes["0229"]
        failures = {
            "unavailable": {"status": 503},
            "invalid JSON": {"content_type": "application/json", "body": "{"},
            "missing selected date": {"json": routes},
        }
        for fault, response in failures.items():
            with self.subTest(fault=fault), self.page() as page:
                page.route(ROUTE_MAP, lambda route: route.fulfill(**response), times=1)
                page.goto(self.url + START_ENTRY)
                title = page.locator("article h1").inner_text()
                picker = page.locator('input[type="date"]')
                picker.fill("2024-02-29")

                expect(page.get_by_role("status")).to_contain_text("retry")
                expect(page.locator("article h1")).to_have_text(title)
                self.assertEqual(page.url, self.url + START_ENTRY)
                picker.fill("2024-02-29")
                page.wait_for_url(self.url + LEAP_ENTRY)

    def test_latest_date_wins_when_two_choices_share_an_in_flight_manifest(self):
        with self.page() as page:
            page.goto(self.url + START_ENTRY)
            page.locator('input[type="date"]').evaluate("""picker => {
                for (const value of ['2024-02-29', '2024-03-01']) {
                    picker.value = value;
                    picker.dispatchEvent(new Event('change', {bubbles: true}));
                }
            }""")
            page.wait_for_url(self.url + "entries/march-1/")

    def test_static_reading_and_year_end_links_work_without_javascript(self):
        with self.page(java_script_enabled=False) as page:
            page.goto(self.url + START_ENTRY)
            expect(page.get_by_role("heading", name="Poem")).to_be_visible()
            page.get_by_role("link", name="Previous").click()
            page.wait_for_url(self.url + "entries/december-31/")
            expect(page.locator("article h1")).to_be_visible()
            page.get_by_role("link", name="Next").click()
            page.wait_for_url(self.url + START_ENTRY)

    def test_explore_recovers_a_retired_filter_and_combines_search_with_a_topic(self):
        with self.page() as page:
            page.goto(self.url + "explore/?topic=faith")
            retired = page.locator("[data-retired-filter]")
            expect(retired).to_be_visible()
            suggestion = retired.get_by_role("link").first
            suggestion.click()
            expect(retired).to_be_hidden()
            expect(page.locator('button[data-facet][aria-pressed="true"]')).to_have_count(1)
            page.get_by_role("searchbox").fill("find-no-reading-165")
            expect(page.locator("[data-result-count]")).to_have_text("0 devotions")
            expect(page.locator('button[data-facet][aria-pressed="true"]')).to_have_count(1)
