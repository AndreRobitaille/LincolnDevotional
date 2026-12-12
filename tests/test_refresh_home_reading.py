from contextlib import redirect_stderr
from datetime import date, datetime, timedelta, timezone
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.refresh_home_reading import (
    FtpsSession,
    activity_error,
    live_matches,
    main,
    publish_rendered,
    scheduled_reading_date,
    upload_atomic,
    validate_publish,
)
from tools.render_home_reading import render_root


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


FIXTURE_HTML = """<!doctype html>
<html lang="en">
  <head>
    <title>Lincoln's Daily Devotional: The Believer's Daily Treasure</title>
  </head>
  <body>
    <main class="main-content" id="devotionalContent">
      <label id="currentDisplayDate" class="current-date-display" for="datePicker"><!--home-slot:nav-date-->Loading...<!--/home-slot:nav-date--></label>
      <input type="date" id="datePicker" class="nav-date-input" />
      <p id="entryDisplayDate" class="entry-date"><!--home-slot:entry-date--><!--/home-slot:entry-date--></p>
      <h2 id="entryTitle" class="entry-title"><!--home-slot:title--><!--/home-slot:title--></h2>
      <p id="entryDevotional" class="entry-text"><!--home-slot:kjv--><!--/home-slot:kjv--></p>
      <div class="verse-block hidden" id="esvBlock">
        <p id="entryEsv" class="entry-text"><!--home-slot:esv--><!--/home-slot:esv--></p>
      </div>
      <p id="entryVerseRef" class="entry-verse-ref"><!--home-slot:verse-ref--><!--/home-slot:verse-ref--></p>
      <div id="entryPoem" class="entry-text"><!--home-slot:poem--><!--/home-slot:poem--></div>
    </main>
    <aside class="entry-permalink hidden" id="devotionLinkArea" aria-label="Share this devotion">
      <a id="devotionLink" class="entry-permalink-link" href="#">Share this devotion</a>
    </aside>
    <!--home-slot:nearby--><!--/home-slot:nearby-->
  </body>
</html>
"""

FIXTURE_SITEMAP = (
    "<urlset>"
    "<url><loc>https://lincolndevotional.com/</loc><lastmod>2026-10-03</lastmod></url>"
    "<url><loc>https://lincolndevotional.com/about.html</loc><lastmod>2026-10-07</lastmod></url>"
    "</urlset>"
)


def write_site(root: Path, when: date) -> None:
    mmdd = f"{when.month:02d}{when.day:02d}"
    data = root / "data"
    data.mkdir(parents=True)
    entry = {
        "mmdd": mmdd,
        "display_date": "November 19",
        "title": "Grace",
        "bible_verse": "Keep the word.",
        "verse_ref": "Jude 24",
        "poem": "Line one.",
    }
    (data / "entries.json").write_text(json.dumps([entry]), encoding="utf-8")
    (data / "esv_cache.json").write_text("{}", encoding="utf-8")
    (data / "routes.json").write_text(
        json.dumps({mmdd: "/entries/november-19/"}),
        encoding="utf-8",
    )
    (root / "index.html").write_text(FIXTURE_HTML, encoding="utf-8")
    (root / "sitemap.xml").write_text(FIXTURE_SITEMAP, encoding="utf-8")


def rendered_bytes(root: Path, when: date) -> dict[str, bytes]:
    render_root(root, when)
    rendered = {
        "index.html": (root / "index.html").read_bytes(),
        "sitemap.xml": (root / "sitemap.xml").read_bytes(),
    }
    validate_publish(
        rendered["index.html"].decode("utf-8"),
        rendered["sitemap.xml"].decode("utf-8"),
        when,
    )
    return rendered


class MemorySession:
    def __init__(self, files=None):
        self.files = {} if files is None else {name: bytes(data) for name, data in files.items()}
        self.reported_sizes = {}
        self.fail_rename = None
        self.writes_allowed = True

    def exists(self, name):
        return name in self.files

    def read(self, name):
        return self.files[name]

    def write(self, name, data):
        if not self.writes_allowed or not name.endswith(".nightly-upload"):
            raise OSError(f"refusing write to {name}")
        self.files[name] = bytes(data)

    def rename(self, src, dst):
        if self.fail_rename == (src, dst):
            raise OSError("rename failed")
        self.files[dst] = self.files.pop(src)

    def delete(self, name):
        del self.files[name]

    def size(self, name):
        if name in self.reported_sizes:
            return self.reported_sizes[name]
        return len(self.files[name])

    def close(self):
        return None


class RefreshHomeReadingTests(unittest.TestCase):
    def test_cst_midnight_boundary(self):
        self.assertEqual(scheduled_reading_date(utc(2026, 1, 15, 5, 59)), date(2026, 1, 14))
        self.assertEqual(scheduled_reading_date(utc(2026, 1, 15, 6, 0)), date(2026, 1, 15))

    def test_cdt_midnight_boundary(self):
        self.assertEqual(scheduled_reading_date(utc(2026, 7, 15, 4, 59)), date(2026, 7, 14))
        self.assertEqual(scheduled_reading_date(utc(2026, 7, 15, 5, 0)), date(2026, 7, 15))

    def test_both_cron_times_during_standard_time(self):
        self.assertEqual(scheduled_reading_date(utc(2026, 1, 15, 5, 37)), date(2026, 1, 14))
        self.assertEqual(scheduled_reading_date(utc(2026, 1, 15, 6, 37)), date(2026, 1, 15))
        self.assertEqual(scheduled_reading_date(utc(2026, 1, 15, 15, 17)), date(2026, 1, 15))

    def test_both_cron_times_during_daylight_time(self):
        self.assertEqual(scheduled_reading_date(utc(2026, 7, 15, 5, 37)), date(2026, 7, 15))
        self.assertEqual(scheduled_reading_date(utc(2026, 7, 15, 6, 37)), date(2026, 7, 15))
        self.assertEqual(scheduled_reading_date(utc(2026, 7, 15, 15, 17)), date(2026, 7, 15))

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

    def test_repository_files_validate_after_a_render(self):
        when = date(2026, 11, 19)
        home_before = (ROOT / "index.html").read_bytes()
        sitemap_before = (ROOT / "sitemap.xml").read_bytes()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "data", root / "data")
            shutil.copy(ROOT / "index.html", root / "index.html")
            shutil.copy(ROOT / "sitemap.xml", root / "sitemap.xml")
            rendered = rendered_bytes(root, when)
        self.assertIn(b'data-entry-mmdd="1119"', rendered["index.html"])
        self.assertIn(b"<lastmod>2026-11-19</lastmod>", rendered["sitemap.xml"])
        self.assertEqual((ROOT / "index.html").read_bytes(), home_before)
        self.assertEqual((ROOT / "sitemap.xml").read_bytes(), sitemap_before)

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

    def test_matching_live_bytes_are_not_uploaded(self):
        when = date(2026, 11, 19)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_site(root, when)
            rendered = rendered_bytes(root, when)
        session = MemorySession(rendered)
        session.writes_allowed = False
        self.assertEqual(publish_rendered(session, rendered), "already current")
        self.assertEqual(session.files, rendered)
        for name in ("index.html", "sitemap.xml"):
            self.assertNotIn(f"{name}.nightly-upload", session.files)
            self.assertNotIn(f"{name}.nightly-backup", session.files)

    def test_changed_live_bytes_replace_both_files(self):
        when = date(2026, 11, 19)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_site(root, when)
            rendered = rendered_bytes(root, when)
        session = MemorySession({"index.html": b"old-html", "sitemap.xml": b"old-sitemap"})
        self.assertEqual(publish_rendered(session, rendered), "uploaded")
        self.assertEqual(session.files["index.html"], rendered["index.html"])
        self.assertEqual(session.files["sitemap.xml"], rendered["sitemap.xml"])
        self.assertEqual(set(session.files), {"index.html", "sitemap.xml"})

    def test_existence_check_uses_binary_mode_before_size(self):
        class RecordingFtp:
            def __init__(self):
                self.commands = []

            def voidcmd(self, command):
                self.commands.append(command)

            def size(self, name):
                self.commands.append(f"SIZE {name}")
                if "TYPE I" not in self.commands:
                    raise OSError("550 SIZE not allowed in ASCII mode")
                return 4

        ftp = RecordingFtp()
        self.assertTrue(FtpsSession(ftp).exists("index.html"))
        self.assertEqual(ftp.commands, ["TYPE I", "SIZE index.html"])

    def test_size_mismatch_leaves_the_live_file_and_removes_the_temp(self):
        session = MemorySession({"index.html": b"original"})
        session.reported_sizes["index.html.nightly-upload"] = 1
        with self.assertRaises(ValueError):
            upload_atomic(session, "index.html", b"replacement")
        self.assertEqual(session.files, {"index.html": b"original"})

    def test_failed_promote_restores_the_live_file_and_leaves_sitemap(self):
        session = MemorySession({
            "index.html": b"original",
            "sitemap.xml": b"original-map",
        })
        session.fail_rename = ("index.html.nightly-upload", "index.html")
        with self.assertRaises(OSError):
            publish_rendered(
                session,
                {"index.html": b"replacement", "sitemap.xml": b"replacement-map"},
            )
        self.assertEqual(session.files["index.html"], b"original")
        self.assertEqual(session.files["sitemap.xml"], b"original-map")
        self.assertNotIn("sitemap.xml.nightly-upload", session.files)
        self.assertNotIn("sitemap.xml.nightly-backup", session.files)

    def test_reconcile_restores_backup_and_drops_temp_before_compare(self):
        rendered = {"index.html": b"html-bytes", "sitemap.xml": b"map-bytes"}
        session = MemorySession({
            "index.html.nightly-backup": rendered["index.html"],
            "index.html.nightly-upload": b"partial-html",
            "sitemap.xml.nightly-backup": rendered["sitemap.xml"],
            "sitemap.xml.nightly-upload": b"partial-map",
        })
        session.writes_allowed = False
        self.assertEqual(publish_rendered(session, rendered), "already current")
        self.assertEqual(session.files, rendered)

    def test_cli_on_an_empty_root_returns_1_without_ftp(self):
        password = "nightly-secret-value"
        with TemporaryDirectory() as tmp:
            with patch("tools.refresh_home_reading.FTP_TLS", side_effect=AssertionError("ftp")):
                with patch.dict(
                    os.environ,
                    {
                        "FTP_SERVER": "ftp.example.test",
                        "FTP_USERNAME": "user",
                        "FTP_PASSWORD": password,
                        "FTP_SERVER_DIR": "/public_html",
                    },
                ):
                    stderr = StringIO()
                    with redirect_stderr(stderr):
                        code = main(["--root", tmp])
        self.assertEqual(code, 1)
        self.assertNotIn("upload was not attempted", stderr.getvalue())
        self.assertNotIn(password, stderr.getvalue())

    def test_cli_without_ftp_env_leaves_entries_and_sentinel(self):
        when = scheduled_reading_date(datetime.now(timezone.utc))
        password = "nightly-secret-value"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_site(root, when)
            entry = root / "entries" / "january-1" / "index.html"
            entry.parent.mkdir(parents=True)
            entry.write_text("sentinel", encoding="utf-8")
            entries_bytes = (root / "data" / "entries.json").read_bytes()
            with patch("tools.refresh_home_reading.FTP_TLS", side_effect=AssertionError("ftp")):
                with patch.dict(os.environ, {"FTP_PASSWORD": password}):
                    for key in ("FTP_SERVER", "FTP_USERNAME", "FTP_PASSWORD", "FTP_SERVER_DIR"):
                        os.environ.pop(key, None)
                    stderr = StringIO()
                    with redirect_stderr(stderr):
                        code = main(["--root", str(root)])
            self.assertEqual(code, 1)
            self.assertIn("upload was not attempted", stderr.getvalue())
            self.assertNotIn(password, stderr.getvalue())
            self.assertEqual(entry.read_text(encoding="utf-8"), "sentinel")
            self.assertEqual((root / "data" / "entries.json").read_bytes(), entries_bytes)

    def test_workflow_command_runs_the_script_file(self):
        workflow = (ROOT / ".github" / "workflows" / "refresh-home.yml").read_text(encoding="utf-8")
        command = "python3 tools/refresh_home_reading.py"
        self.assertIn(command, workflow)
        completed = subprocess.run(
            [sys.executable, "tools/refresh_home_reading.py", "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("--root", completed.stdout)

    def test_refresh_workflow_schedules_the_script_without_a_full_deploy(self):
        workflow = (ROOT / ".github" / "workflows" / "refresh-home.yml").read_text(encoding="utf-8")
        self.assertIn("cron: '37 5 * * *'", workflow)
        self.assertIn("cron: '37 6 * * *'", workflow)
        self.assertIn("cron: '17 15 * * *'", workflow)
        self.assertIn("workflow_dispatch", workflow)
        for name in ("FTP_SERVER", "FTP_USERNAME", "FTP_PASSWORD", "FTP_SERVER_DIR"):
            self.assertIn(name, workflow)
        self.assertIn("tools/refresh_home_reading.py", workflow)
        self.assertNotIn("pull_request", workflow)
        self.assertNotIn("SamKirkland", workflow)
        self.assertIn("publish-lincolndevotional", workflow)
        deploy = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
        self.assertIn("publish-lincolndevotional", deploy)

    def test_deploy_workflow_runs_refresh_tests_before_ftps(self):
        workflow = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
        command = "python3 -m unittest discover -s tests"
        self.assertIn(command, workflow)
        self.assertLess(workflow.index(command), workflow.index("SamKirkland/FTP-Deploy-Action"))
        self.assertTrue((ROOT / "tests" / "test_refresh_home_reading.py").is_file())


if __name__ == "__main__":
    unittest.main()
