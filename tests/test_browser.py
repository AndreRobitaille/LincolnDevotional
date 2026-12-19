from contextlib import contextmanager
from datetime import date, datetime, timezone
from functools import partial
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from os import environ
from pathlib import Path
from threading import Thread
import unittest

from playwright.sync_api import expect, sync_playwright
from tools.render_home_reading import apply_home_reading, build_reading


ROOT = Path(__file__).resolve().parent.parent
START_ENTRY = "entries/january-1/"
LEAP_ENTRY = "entries/february-29/"
ROUTE_MAP = "**/data/routes.json"
READING_INDEX = "**/data/search-index.json"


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

    def serve_home(self, page, when):
        def data(name):
            return json.loads((ROOT / "data" / name).read_text())

        reading = build_reading(data("entries.json"), data("esv_cache.json"), data("routes.json"), when)
        html, _ = apply_home_reading(
            (ROOT / "index.html").read_text(), (ROOT / "sitemap.xml").read_text(), reading
        )
        page.route(self.url, lambda route: route.fulfill(content_type="text/html", body=html))

    def test_home_local_date_and_arrows_need_no_archive_even_across_new_year(self):
        with self.page(timezone_id="America/Los_Angeles") as page:
            self.serve_home(page, date(2027, 1, 1))
            page.clock.set_fixed_time(datetime(2027, 1, 1, 7, tzinfo=timezone.utc))
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            page.goto(self.url)
            expect(page.locator("#currentDisplayDate")).to_have_text("December 31")
            expect(page.locator("#datePicker")).to_have_value("2026-12-31")
            expect(page.locator(".bookmark")).to_be_visible()
            page.locator("#prevDayBtn").click()
            expect(page.locator("#entryDisplayDate")).to_have_text("December 30")
            page.locator("#nextDayBtn").click()
            page.locator("#nextDayBtn").click()
            expect(page.locator("#entryDisplayDate")).to_have_text("January 1")
            expect(page.locator("#datePicker")).to_have_value("2027-01-01")
            expect(page.locator("#devotionLink")).to_have_attribute("href", "/entries/january-1/")
            self.assertFalse(any(url.endswith(("entries.json", "esv_cache.json", "routes.json", "search-index.json"))
                                 for url in requests))
            self.assertEqual(page.evaluate("readingLibrary.list('recent').map(item => item.day)"),
                             ["0101", "1231", "1230"])

    def test_distant_jump_and_search_use_the_same_index_without_the_esv_cache(self):
        with self.page(timezone_id="UTC") as page:
            self.serve_home(page, date(2026, 8, 8))
            page.clock.set_fixed_time(datetime(2026, 8, 8, 12, tzinfo=timezone.utc))
            requests = []
            page.on("request", lambda request: requests.append(request.url) if request.url.endswith(
                ("entries.json", "esv_cache.json", "routes.json", "search-index.json")
            ) else None)
            page.goto(self.url)
            self.assertEqual(requests, [])
            page.locator("#datePicker").fill("2026-01-02")
            expect(page.locator("#entryDisplayDate")).to_have_text("January 2")
            expect(page.locator("#entryEsv")).to_contain_text("ransomed from the futile ways")
            expect(page.locator("#entryDevotional")).to_contain_text("ye were not redeemed")
            expect(page.locator("#devotionLink")).to_have_attribute("href", "/entries/january-2/")
            page.locator("#nextDayBtn").click()
            expect(page.locator("#entryDisplayDate")).to_have_text("January 3")
            index = self.url + "data/search-index.json"
            self.assertEqual(requests, [index])
            page.goto(self.url + "explore/")
            self.assertEqual(requests, [index])
            page.get_by_role("searchbox").fill("ransomed from the futile ways")
            expect(page.locator(".explore-entry")).to_have_count(1)
            expect(page.locator(".explore-entry")).to_contain_text("ESV:")
            # Playwright routing disables HTTP caching. Both pages must use the same URL.
            self.assertEqual(requests, [index, index])

    def test_index_failure_falls_back_to_kjv_and_next_jump_recovers_esv(self):
        with self.page(timezone_id="UTC") as page:
            self.serve_home(page, date(2026, 1, 1))
            page.clock.set_fixed_time(datetime(2026, 1, 1, 12, tzinfo=timezone.utc))
            page.route(READING_INDEX, lambda route: route.fulfill(status=503), times=1)
            page.goto(self.url)
            page.locator("#datePicker").fill("2026-08-08")
            expect(page.locator("#entryDisplayDate")).to_have_text("August 8")
            expect(page.locator("#entryDevotional")).to_be_visible()
            expect(page.locator("#entryEsv")).to_be_empty()
            expect(page.locator("#devotionLink")).to_have_attribute("href", "/entries/august-8/")
            page.locator("#nextDayBtn").click()
            expect(page.locator("#entryDisplayDate")).to_have_text("August 9")
            expect(page.locator("#entryEsv")).not_to_be_empty()

    def test_home_failed_date_change_preserves_the_reading_and_retries(self):
        with self.page(timezone_id="UTC") as page:
            self.serve_home(page, date(2026, 2, 28))
            page.clock.set_fixed_time(datetime(2026, 2, 28, 12, tzinfo=timezone.utc))
            page.route(READING_INDEX, lambda route: route.fulfill(status=503), times=1)
            page.route("**/data/entries.json", lambda route: route.fulfill(status=503), times=1)
            page.goto(self.url)
            page.locator("#nextDayBtn").click()
            expect(page.locator("#entryDisplayDate")).to_have_text("February 29")
            expect(page.locator("#datePicker")).to_have_value("2024-02-29")
            page.locator("#datePicker").fill("2026-08-08")
            expect(page.locator("#dateJumpStatus")).to_contain_text("retry")
            expect(page.locator("#entryDisplayDate")).to_have_text("February 29")
            expect(page.locator("#devotionLink")).to_have_attribute("href", "/entries/february-29/")
            expect(page.locator("#datePicker")).to_have_value("2024-02-29")
            page.locator("#datePicker").fill("2026-08-08")
            expect(page.locator("#entryDisplayDate")).to_have_text("August 8")
            expect(page.locator("#dateJumpStatus")).to_be_empty()
            expect(page.locator(".entry-topic-chips")).to_contain_text("Grief")

    def test_late_archive_response_does_not_overwrite_a_nearby_reading(self):
        with self.page(timezone_id="UTC") as page:
            self.serve_home(page, date(2026, 1, 1))
            page.clock.set_fixed_time(datetime(2026, 1, 1, 12, tzinfo=timezone.utc))
            pending = []
            page.route(READING_INDEX, lambda route: pending.append(route))
            page.goto(self.url)
            picker = page.locator("#datePicker")
            with page.expect_request(READING_INDEX):
                picker.fill("2026-08-08")
            expect(page.locator("#currentDisplayDate")).to_have_text("Loading…")
            picker.fill("2026-09-08")
            picker.fill("2026-01-02")
            expect(page.locator("#entryDisplayDate")).to_have_text("January 2")
            self.assertEqual(len(pending), 1)
            with page.expect_response(READING_INDEX):
                pending[0].continue_()
            picker.fill("2026-10-23")
            expect(page.locator("#entryDisplayDate")).to_have_text("October 23")
            self.assertEqual(page.evaluate("readingLibrary.list('recent').map(item => item.day)"),
                             ["1023", "0102", "0101"])
            self.assertEqual(len(pending), 1)

    def test_returning_to_today_while_the_archive_fails_does_not_break_the_next_jump(self):
        with self.page(timezone_id="UTC") as page:
            self.serve_home(page, date(2026, 1, 1))
            page.clock.set_fixed_time(datetime(2026, 1, 1, 12, tzinfo=timezone.utc))
            pending = []
            page.route(READING_INDEX, lambda route: pending.append(route), times=1)
            page.route("**/data/entries.json", lambda route: route.fulfill(status=503), times=1)
            page.goto(self.url)
            picker = page.locator("#datePicker")
            with page.expect_request(READING_INDEX):
                picker.fill("2026-08-08")
            picker.fill("2026-01-01")
            with page.expect_response(READING_INDEX):
                pending[0].fulfill(status=503)
            expect(page.locator("#currentDisplayDate")).to_have_text("January 1")
            expect(page.locator("#dateJumpStatus")).to_be_empty()
            picker.fill("2026-08-08")
            expect(page.locator("#currentDisplayDate")).to_have_text("August 8")

    def test_unavailable_scripts_leave_the_stamped_date_both_translations_and_real_links(self):
        with self.page() as page:
            self.serve_home(page, date(2026, 1, 1))
            page.route("**/*.js?*", lambda route: route.abort())
            page.goto(self.url)
            expect(page.locator(".entry-controls")).to_be_hidden()
            expect(page.locator("#entryDisplayDate")).to_be_visible()
            expect(page.locator("#entryDisplayDate")).to_have_text("January 1")
            expect(page.locator(".verse-block:visible")).to_have_count(2)
            expect(page.locator(".site-nav [href$='#library']")).to_be_hidden()
            page.locator("#devotionLink").click()
            page.wait_for_url(self.url + START_ENTRY)
            expect(page.locator(".nav-date-input")).to_be_hidden()
            expect(page.locator(".verse-block:visible")).to_have_count(2)
            page.get_by_role("link", name="Next").click()
            page.wait_for_url(self.url + "entries/january-2/")

    def test_theme_follows_system_and_persists_an_explicit_preference(self):
        with self.page(color_scheme="dark") as page:
            page.goto(self.url)
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.get_by_role("button", name="Settings").click()
            page.get_by_role("button", name="Light mode").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "light")
            page.goto(self.url + LEAP_ENTRY)
            expect(page.locator("html")).to_have_attribute("data-theme", "light")

    def test_slow_scripts_keep_the_reading_and_archive_in_place(self):
        for path, selector in (
            (LEAP_ENTRY, ".entry-poem"),
            ("entries/august-8/#need=grieving-a-loss", ".entry-poem"),
            ("explore/", "#month-1"),
        ):
            with self.subTest(path=path), self.page(viewport={"width": 390, "height": 844}) as page:
                page.add_init_script("""
                    localStorage.setItem("theme", "dark");
                    localStorage.setItem("treasure.translation", '"esv"');
                    localStorage.setItem("treasure.size", '"large"');
                """)
                pending = []
                page.route("**/theme.js?*", lambda route: pending.append(route))
                page.goto(self.url + path, wait_until="commit")
                target = page.locator(selector)
                expect(target).to_be_visible()
                page.evaluate("document.fonts.ready")
                expect(page.locator("html")).to_have_attribute("data-theme", "dark")
                expect(page.locator("html")).to_have_attribute("data-size", "large")
                if path == LEAP_ENTRY:
                    expect(page.locator(".verse-block").first).to_be_hidden()
                    expect(page.locator(".verse-block").last).to_be_visible()
                if "#need=" in path:
                    expect(page.locator(".entry-nav")).to_be_hidden()
                    expect(page.locator(".entry-date")).to_be_visible()
                before = target.bounding_box()["y"]
                pending[0].continue_()
                page.wait_for_load_state("load")
                expect(page.locator(".open-settings")).to_be_visible()
                self.assertAlmostEqual(target.bounding_box()["y"], before, delta=1)

    def test_unavailable_explore_script_reveals_the_archive_on_a_library_link(self):
        with self.page() as page:
            page.route("**/explore.js?*", lambda route: route.abort())
            page.goto(self.url + "explore/#library")
            expect(page.locator(".explore-opening")).to_be_hidden()
            expect(page.locator(".collection-picker")).to_be_hidden()
            expect(page.locator(".explore-entry")).to_have_count(366)
            page.locator(".explore-entry").first.click()
            page.wait_for_url(self.url + START_ENTRY)

    def test_search_typed_before_the_script_loads_survives_and_stays_private(self):
        with self.page() as page:
            pending = []
            page.route("**/explore.js?*", lambda route: pending.append(route))
            page.goto(self.url + "explore/", wait_until="commit")
            search = page.get_by_role("searchbox")
            search.fill("Matthew 6:6")
            pending[0].continue_()
            page.wait_for_load_state("load")
            expect(search).to_be_focused()
            expect(search).to_have_value("Matthew 6:6")
            expect(page.locator(".explore-entry")).to_have_count(1)
            self.assertEqual(page.url, self.url + "explore/")

    def test_collection_opens_with_the_keyboard_before_the_script_loads(self):
        with self.page() as page:
            pending = []
            page.route("**/explore.js?*", lambda route: pending.append(route), times=1)
            page.goto(self.url + "explore/", wait_until="commit")
            page.get_by_role("searchbox").fill("private")
            chip = page.get_by_role("button", name="Grief", exact=False)
            chip.press("Enter")
            page.wait_for_url(self.url + "explore/?need=grieving-a-loss")
            expect(page.locator("h1")).to_have_text("Grief")
            expect(page.locator(".explore-entry")).to_have_count(3)
            self.assertEqual(len(pending), 1)
            pending[0].abort()

    def test_analytics_configures_once_without_private_collection_or_library_choices(self):
        with self.page() as page:
            page.goto(self.url + "explore/?need=grieving-a-loss&utm_source=weekly")
            config = """dataLayer.filter(event => event[0] === 'config').map(event => event[2])"""
            self.assertEqual(page.evaluate(config), [
                {"page_location": self.url + "explore/?utm_source=weekly", "page_referrer": ""},
            ])
            page.locator(".explore-entry").first.click()
            page.wait_for_load_state("load")
            self.assertEqual(page.evaluate(config), [
                {"page_location": self.url + "entries/august-8/", "page_referrer": self.url + "explore/"},
            ])
            page.get_by_role("link", name="Library").click()
            expect(page.get_by_role("heading", name="Your library")).to_be_visible()
            page.get_by_role("button", name="History").click()
            self.assertEqual(page.evaluate(config), [
                {"page_location": self.url + "explore/", "page_referrer": self.url + "entries/august-8/"},
            ])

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

                expect(page.locator("#dateJumpStatus")).to_contain_text("retry")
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
            expect(page.locator('.facet-chip[aria-pressed="true"]')).to_have_count(1)
            page.get_by_role("searchbox").fill("find-no-reading-165")
            expect(page.locator("[data-result-count]")).to_have_text("0 devotions")
            expect(page.locator('.facet-chip[aria-pressed="true"]')).to_have_count(1)

    def test_mobile_collection_preserves_context_and_shares_a_plain_date(self):
        with self.page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True) as page:
            page.goto(self.url + "explore/")
            page.get_by_role("button", name="Grief", exact=False).tap()
            expect(page.locator("h1")).to_have_text("Grief")
            results = page.locator(".explore-entry")
            expect(results).to_have_count(3)
            self.assertLess(results.first.bounding_box()["y"], 600)
            results.first.tap()
            nav = page.locator(".collection-nav")
            expect(nav).to_contain_text("1 of 3")
            expect(page.locator(".entry-nav")).to_be_hidden()
            expect(page.locator("#devotionLink")).to_have_attribute("href", "/entries/august-8/")
            page.reload()
            page.get_by_role("link", name="Next in Grief").tap()
            expect(page.locator("article h1")).to_have_text("Of Departed Friends")
            expect(nav).to_contain_text("2 of 3")
            page.get_by_role("link", name="Back to Grief").tap()
            expect(page.locator(".resume-reading")).to_have_attribute(
                "href", "/entries/november-29/#need=grieving-a-loss"
            )
            page.locator(".resume-reading").tap()
            expect(nav).to_contain_text("3 of 3")
            expect(page.get_by_role("link", name="All readings in Grief")).to_be_visible()
            page.get_by_role("link", name="Previous").tap()
            expect(nav).to_contain_text("2 of 3")
            page.goto(self.url + "entries/august-8/")
            expect(page.locator(".entry-nav")).to_be_visible()
            expect(page.locator(".entry-topic-chips")).to_contain_text("Grief")
            page.get_by_role("link", name="Next", exact=False).tap()
            page.wait_for_url(self.url + "entries/august-9/")

    def test_invalid_and_unrelated_collection_fragments_keep_calendar_navigation(self):
        with self.page() as page:
            for context in ("need=grieving-a-loss", "__proto__", "topic=toString"):
                page.goto(self.url + START_ENTRY + "#" + context)
                expect(page.locator(".entry-nav")).to_be_visible()
                expect(page.locator(".collection-steps")).to_be_hidden()

    def test_reading_preferences_survive_navigation_and_missing_esv(self):
        with self.page(viewport={"width": 375, "height": 812}) as page:
            page.goto(self.url + START_ENTRY)
            kjv, esv = page.locator(".verse-block").all()
            expect(kjv).to_be_visible()
            expect(esv).to_be_hidden()
            page.get_by_role("button", name="Settings").click()
            page.get_by_role("button", name="Compare", exact=True).click()
            expect(kjv).to_be_visible()
            expect(esv).to_be_visible()
            page.get_by_label("Reading text size").select_option("largest")
            page.get_by_role("button", name="ESV", exact=True).click()
            page.get_by_role("button", name="Close").click()
            expect(kjv).to_be_hidden()
            index = json.loads((ROOT / "data/search-index.json").read_text())
            next(entry for entry in index if entry["mmdd"] == "0229")["esv"] = ""
            page.route(READING_INDEX, lambda route: route.fulfill(json=index))
            page.goto(self.url)
            page.locator("#datePicker").fill("2024-02-29")
            expect(page.locator("#entryDisplayDate")).to_have_text("February 29")
            expect(kjv).to_be_visible()
            expect(page.locator(".version-picker")).to_be_hidden()
            page.get_by_role("button", name="Settings").click()
            expect(page.get_by_role("button", name="ESV")).to_be_disabled()
            expect(page.locator("html")).to_have_attribute("data-size", "largest")
            page.goto(self.url + LEAP_ENTRY)
            expect(page.locator(".selected-version")).to_have_text("ESV")
            expect(page.locator('.translations [data-version="esv"]')).to_have_attribute("aria-pressed", "true")
            expect(esv).to_be_visible()
            expect(kjv).to_be_hidden()
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    def test_translation_shortcut_and_settings_stay_in_sync(self):
        with self.page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True) as page:
            page.goto(self.url)
            picker = page.locator(".version-picker summary")
            expect(picker).to_contain_text("KJV")
            picker.press("Enter")
            expect(page.get_by_role("button", name="King James Version (KJV)")).to_have_attribute("aria-pressed", "true")
            page.keyboard.press("Tab")
            page.keyboard.press("Escape")
            expect(picker).to_be_focused()
            expect(page.locator(".version-list")).to_be_hidden()
            picker.tap()
            page.get_by_role("button", name="English Standard Version (ESV)").tap()
            expect(picker).to_contain_text("ESV")
            expect(page.locator(".version-list")).to_be_hidden()
            expect(page.locator("#entryDevotional")).to_be_hidden()
            page.locator("#nextDayBtn").tap()
            expect(page.locator("#entryEsv")).to_be_visible()
            expect(page.locator("#entryDevotional")).to_be_hidden()
            settings = page.get_by_role("button", name="Settings")
            settings.press("Enter")
            expect(page.get_by_role("dialog", name="Reading preferences")).to_be_visible()
            expect(page.get_by_role("button", name="ESV")).to_have_attribute("aria-pressed", "true")
            page.get_by_role("button", name="Compare").click()
            page.keyboard.press("Escape")
            expect(settings).to_be_focused()
            expect(picker).to_contain_text("KJV & ESV")
            page.goto(self.url + LEAP_ENTRY)
            expect(page.locator(".verse-block:visible")).to_have_count(2)
            picker.tap()
            page.locator(".entry-title").tap()
            expect(page.locator(".version-list")).to_be_hidden()
            picker.tap()
            page.get_by_role("button", name="King James Version (KJV)").tap()
            expect(page.locator(".verse-block:visible")).to_have_count(1)
            page.reload()
            expect(page.locator(".selected-version")).to_have_text("KJV")

    def test_narrow_header_footer_and_settings_across_page_types(self):
        with self.page(viewport={"width": 320, "height": 640}, is_mobile=True, has_touch=True) as page:
            for path in ("", START_ENTRY, "explore/", "explore/#library", "about.html", "copyright.html"):
                with self.subTest(path=path):
                    page.goto(self.url + path)
                    expect(page.locator(".site-nav a:visible")).to_have_text(["Today", "By Topic", "Library", "About"])
                    expect(page.locator(".site-footer a:visible")).to_have_text(
                        ["LincolnDevotional.com", "TwoRiversMatters.com", "Copyright"]
                    )
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                    settings = page.get_by_role("button", name="Settings")
                    self.assertGreaterEqual(settings.bounding_box()["height"], 44)
                    settings.tap()
                    page.get_by_label("Reading text size").select_option("large")
                    page.get_by_role("button", name="Close").tap()
                    expect(page.locator("#preferences")).to_be_hidden()
                    expect(page.locator("html")).to_have_attribute("data-size", "large")

    def test_related_links_open_from_the_current_reading(self):
        with self.page() as page:
            page.goto(self.url + "entries/august-8/")
            related = page.locator(".entry-topic-chips")
            link = related.get_by_text("Grief")
            expect(link).to_be_hidden()
            related.locator("summary").click()
            expect(link).to_be_visible()
            link.click()
            expect(page.locator("h1")).to_have_text("Grief")

    def test_home_tracks_displayed_reading_across_dates_and_library_visits(self):
        with self.page() as page:
            page.goto(self.url)
            page.locator("#datePicker").fill("2024-08-08")
            expect(page.locator(".entry-topic-chips")).to_contain_text("Grief")
            page.locator(".bookmark").click()
            expect(page.locator(".bookmark")).to_have_attribute("aria-pressed", "true")
            page.locator("#nextDayBtn").click()
            expect(page.locator(".bookmark")).to_have_attribute("aria-pressed", "false")
            expect(page.locator(".entry-topic-chips")).not_to_contain_text("Grief")
            page.get_by_role("link", name="Library").click()
            expect(page.locator(".explore-entry")).to_have_count(1)
            page.locator(".explore-entry").click()
            expect(page.locator(".entry-date")).to_have_text("August 8")
            expect(page.locator(".bookmark")).to_have_attribute("aria-pressed", "true")
            page.get_by_role("link", name="Library").click()
            page.get_by_role("button", name="Remove bookmark for August 8").click()
            page.reload()
            expect(page.locator(".explore-empty")).to_contain_text("Bookmark")

    def test_library_recent_readings_and_progress_can_be_paused_and_cleared(self):
        with self.page() as page:
            page.goto(self.url + "entries/august-8/#need=grieving-a-loss")
            page.locator(".bookmark").click()
            page.get_by_role("link", name="Library").click()
            expect(page.get_by_role("heading", name="Your library")).to_be_visible()
            expect(page.locator(".explore-entry")).to_have_attribute(
                "href", "/entries/august-8/#need=grieving-a-loss"
            )
            page.get_by_role("button", name="History").click()
            expect(page.locator(".explore-entry")).to_have_count(1)
            page.get_by_label("Remember the last 30 readings").uncheck()
            page.goto(self.url + START_ENTRY)
            page.goto(self.url + "explore/#history")
            expect(page.locator(".explore-entry")).to_have_count(1)
            expect(page.locator("#keepHistory")).not_to_be_checked()
            page.once("dialog", lambda dialog: dialog.accept())
            page.get_by_role("button", name="Clear history").click()
            page.reload()
            expect(page.locator(".explore-entry")).to_have_count(0)
            page.get_by_role("button", name="Bookmarks").click()
            expect(page.locator(".explore-entry")).to_have_count(1)

    def test_storage_denied_preserves_reading_and_reports_unsaved_bookmark(self):
        with self.page() as page:
            page.add_init_script("""Object.defineProperty(window, "localStorage", {
                get() { throw new DOMException("Storage disabled", "SecurityError"); }
            });""")
            page.goto(self.url + START_ENTRY)
            page.get_by_role("button", name="Settings").click()
            page.get_by_role("button", name="Compare", exact=True).click()
            expect(page.locator("#preferences [role=status]")).to_contain_text("Allow site storage")
            page.get_by_role("button", name="Close").click()
            expect(page.locator(".verse-block:visible")).to_have_count(2)
            page.locator(".bookmark").click()
            expect(page.locator(".reader-status")).to_contain_text("Allow site storage")
            expect(page.locator(".bookmark")).to_have_attribute("aria-pressed", "false")
            page.get_by_role("link", name="By Topic").click()
            expect(page.locator(".explore-entry")).to_have_count(366)

    def test_search_back_navigation_topic_browsing_and_month_jump(self):
        with self.page() as page:
            page.goto(self.url + "explore/")
            page.get_by_label("Jump to month").select_option("12")
            expect(page.get_by_role("heading", name="December", level=2)).to_be_focused()
            page.locator(".topic-picker summary").click()
            page.locator('button[value="drawing-near-in-prayer"]').click()
            expect(page.locator(".explore-entry")).to_have_count(12)
            page.get_by_role("searchbox").fill("Matthew 6:6")
            expect(page.locator(".explore-entry")).to_have_count(1)
            self.assertNotIn("Matthew", page.url)
            page.locator(".explore-entry").click()
            expect(page.locator(".collection-nav")).to_contain_text("Prayer")
            page.go_back()
            expect(page.get_by_role("searchbox")).to_have_value("Matthew 6:6")
            expect(page.locator(".explore-entry")).to_have_count(1)
            page.get_by_role("searchbox").fill("")
            page.locator(".explore-clear").click()
            expect(page.locator(".explore-entry")).to_have_count(366)

    def test_no_script_archive_and_reading_still_include_real_content(self):
        with self.page(java_script_enabled=False) as page:
            page.goto(self.url + "explore/")
            expect(page.locator(".explore-entry")).to_have_count(366)
            expect(page.locator(".collection-picker")).to_be_hidden()
            page.locator(".explore-entry").first.click()
            expect(page.locator(".verse-block:visible")).to_have_count(2)
            expect(page.locator(".bookmark")).to_be_hidden()
            expect(page.locator(".reader-controls")).to_be_hidden()
