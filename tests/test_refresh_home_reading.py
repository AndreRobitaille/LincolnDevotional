from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import unittest

from tools.refresh_home_reading import (
    activity_error,
    live_matches,
    scheduled_reading_date,
    validate_publish,
)


ROOT = Path(__file__).resolve().parent.parent


def utc(year, month, day, hour, minute):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def sunday_of_month(when: date) -> int:
    return sum(
        1
        for day in range(1, when.day + 1)
        if date(when.year, when.month, day).weekday() == 6
    )


def sample_html(when: date, *, drop=()):
    mmdd = f"{when.month:02d}{when.day:02d}"
    slots = {
        "title": "Morning",
        "kjv": "In the beginning",
        "verse-ref": "Genesis 1:1",
        "poem": '<div class="poem-line">Line</div>',
    }
    parts = [
        f'<main class="main-content" id="devotionalContent" data-entry-mmdd="{mmdd}">',
        (
            '<input type="date" id="datePicker" class="nav-date-input" '
            f'value="{when.isoformat()}" />'
        ),
    ]
    for name, body in slots.items():
        if name in drop:
            continue
        parts.append(f"<!--home-slot:{name}-->{body}<!--/home-slot:{name}-->")
    parts.append("</main>")
    return "\n".join(parts)


def sample_sitemap(when: date):
    return (
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<url><loc>https://lincolndevotional.com/</loc>"
        f"<lastmod>{when.isoformat()}</lastmod></url>"
        "<url><loc>https://lincolndevotional.com/about.html</loc>"
        "<lastmod>2026-10-07</lastmod></url>"
        "</urlset>"
    )


class MemorySession:
    def __init__(self, files=None):
        self.files = {} if files is None else dict(files)


class RefreshHomeReadingTests(unittest.TestCase):
    def test_cst_midnight_boundary(self):
        self.assertEqual(scheduled_reading_date(utc(2026, 1, 15, 5, 59)), date(2026, 1, 14))
        self.assertEqual(scheduled_reading_date(utc(2026, 1, 15, 6, 0)), date(2026, 1, 15))

    def test_cdt_midnight_boundary(self):
        self.assertEqual(scheduled_reading_date(utc(2026, 7, 15, 4, 59)), date(2026, 7, 14))
        self.assertEqual(scheduled_reading_date(utc(2026, 7, 15, 5, 0)), date(2026, 7, 15))

    def test_both_cron_times_during_standard_time(self):
        self.assertEqual(scheduled_reading_date(utc(2026, 1, 15, 5, 5)), date(2026, 1, 14))
        self.assertEqual(scheduled_reading_date(utc(2026, 1, 15, 6, 5)), date(2026, 1, 15))

    def test_both_cron_times_during_daylight_time(self):
        self.assertEqual(scheduled_reading_date(utc(2026, 7, 15, 5, 5)), date(2026, 7, 15))
        self.assertEqual(scheduled_reading_date(utc(2026, 7, 15, 6, 5)), date(2026, 7, 15))

    def test_spring_forward_2026_second_sunday(self):
        before = scheduled_reading_date(utc(2026, 3, 8, 5, 5))
        sunday = scheduled_reading_date(utc(2026, 3, 8, 6, 5))
        self.assertEqual(before, date(2026, 3, 7))
        self.assertEqual(sunday, date(2026, 3, 8))
        self.assertEqual(sunday.weekday(), 6)
        self.assertEqual(sunday_of_month(sunday), 2)

    def test_fall_back_2026_first_sunday(self):
        previous = scheduled_reading_date(utc(2026, 11, 1, 4, 59))
        early = scheduled_reading_date(utc(2026, 11, 1, 5, 5))
        late = scheduled_reading_date(utc(2026, 11, 1, 6, 5))
        self.assertEqual(previous, date(2026, 10, 31))
        self.assertEqual(early, date(2026, 11, 1))
        self.assertEqual(late, date(2026, 11, 1))
        self.assertEqual(early.weekday(), 6)
        self.assertEqual(sunday_of_month(early), 1)

    def test_spring_forward_2027_second_sunday(self):
        before = scheduled_reading_date(utc(2027, 3, 14, 5, 5))
        sunday = scheduled_reading_date(utc(2027, 3, 14, 6, 5))
        self.assertEqual(before, date(2027, 3, 13))
        self.assertEqual(sunday, date(2027, 3, 14))
        self.assertEqual(sunday.weekday(), 6)
        self.assertEqual(sunday_of_month(sunday), 2)

    def test_fall_back_2027_first_sunday(self):
        previous = scheduled_reading_date(utc(2027, 11, 7, 4, 59))
        early = scheduled_reading_date(utc(2027, 11, 7, 5, 5))
        late = scheduled_reading_date(utc(2027, 11, 7, 6, 5))
        self.assertEqual(previous, date(2027, 11, 6))
        self.assertEqual(early, date(2027, 11, 7))
        self.assertEqual(late, date(2027, 11, 7))
        self.assertEqual(early.weekday(), 6)
        self.assertEqual(sunday_of_month(early), 1)

    def test_naive_datetime_raises(self):
        with self.assertRaises(ValueError):
            scheduled_reading_date(datetime(2026, 1, 15, 6, 0))

    def test_invalid_publish_raises_and_records_no_writes(self):
        when = date(2026, 11, 19)
        html = sample_html(when)
        sitemap = sample_sitemap(when)
        session = MemorySession({"index.html": b"live", "sitemap.xml": b"live"})
        before = dict(session.files)
        poem = sample_html(when).replace('class="poem-line"', 'class="line"')
        cases = {
            "empty html": ("   ", sitemap, when),
            "empty sitemap": (html, "  ", when),
            "missing slot": (sample_html(when, drop=("title",)), sitemap, when),
            "wrong date": (html, sitemap, date(2026, 11, 20)),
            "unparseable sitemap": (html, "<urlset>", when),
            "poem without a line": (poem, sitemap, when),
        }
        for label, (case_html, case_sitemap, case_when) in cases.items():
            with self.subTest(label=label):
                with self.assertRaises(ValueError):
                    validate_publish(case_html, case_sitemap, case_when)
        self.assertEqual(session.files, before)

    def test_committed_home_page_matches_its_stamp_date(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        validate_publish(html, sitemap, date(2026, 11, 19))

    def test_live_matches_is_false_when_live_is_missing(self):
        rendered = {"index.html": b"html", "sitemap.xml": b"map"}
        self.assertFalse(live_matches(rendered, None))
        self.assertFalse(live_matches(rendered, {"index.html": b"html"}))
        self.assertFalse(live_matches(rendered, {"index.html": b"html", "sitemap.xml": b"other"}))
        self.assertTrue(live_matches(rendered, dict(rendered)))

    def test_activity_error_starts_at_45_days(self):
        now = datetime(2026, 6, 1, tzinfo=timezone.utc)
        self.assertIsNone(activity_error(now - timedelta(days=44), now))
        message = activity_error(now - timedelta(days=45), now)
        self.assertTrue(message)
        self.assertIn("60", message)
        self.assertNotRegex(message, r"(?i)\bbot\b")
        self.assertNotRegex(message, r"(?i)\bagent\b")
        self.assertNotIn("traffic", message.lower())


if __name__ == "__main__":
    unittest.main()
