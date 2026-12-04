from __future__ import annotations

import argparse
import os
import re
import ssl
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from ftplib import FTP_TLS, all_errors, error_perm
from io import BytesIO
from pathlib import Path
from typing import Protocol

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.render_home_reading import central_today, render_root

HOME_LOC = "https://lincolndevotional.com/"
UPLOAD_NAMES = ("index.html", "sitemap.xml")
REQUIRED_SLOTS = ("title", "kjv", "verse-ref", "poem")
TEMP_SUFFIX = ".nightly-upload"
BACKUP_SUFFIX = ".nightly-backup"
QUIET_DAYS = 45
SCHEDULE_CUTOFF_DAYS = 60
FTP_ENV = ("FTP_SERVER", "FTP_USERNAME", "FTP_PASSWORD", "FTP_SERVER_DIR")
TRANSFER_ERRORS = (ValueError, *all_errors)


def scheduled_reading_date(now: datetime) -> date:
    return central_today(now)


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _slot_body(html: str, name: str) -> str:
    pattern = re.compile(
        rf"<!--home-slot:{re.escape(name)}-->(.*?)<!--/home-slot:{re.escape(name)}-->",
        re.DOTALL,
    )
    found = pattern.findall(html)
    if len(found) != 1:
        raise ValueError(f"home page is missing the {name} slot")
    if found[0].strip() == "":
        raise ValueError(f"home page {name} slot is empty")
    return found[0]


def _date_input_value(html: str) -> str | None:
    match = re.search(r'<input\b[^>]*\bid="datePicker"[^>]*>', html)
    if match is None:
        return None
    value = re.search(r'\bvalue="(\d{4}-\d{2}-\d{2})"', match.group(0))
    if value is None:
        return None
    return value.group(1)


def _home_lastmods(sitemap: str) -> list[str]:
    try:
        root = ET.fromstring(sitemap.encode("utf-8"))
    except ET.ParseError as error:
        raise ValueError("sitemap is not valid XML") from error
    values = []
    for parent in root.iter():
        children = list(parent)
        locs = [
            child
            for child in children
            if _local_name(child.tag) == "loc" and (child.text or "").strip() == HOME_LOC
        ]
        if not locs:
            continue
        mods = [child for child in children if _local_name(child.tag) == "lastmod"]
        for _loc in locs:
            if len(mods) == 1:
                values.append((mods[0].text or "").strip())
            else:
                values.append("")
    return values


def validate_publish(html: str, sitemap: str, when: date) -> None:
    if html.strip() == "" or sitemap.strip() == "":
        raise ValueError("rendered home page or sitemap is empty")
    mmdd = f"{when.month:02d}{when.day:02d}"
    if f'data-entry-mmdd="{mmdd}"' not in html:
        raise ValueError(f"home page is missing data-entry-mmdd={mmdd}")
    if _date_input_value(html) != when.isoformat():
        raise ValueError("home page date does not match the Central date")
    for name in REQUIRED_SLOTS:
        body = _slot_body(html, name)
        if name == "poem" and 'class="poem-line"' not in body:
            raise ValueError("home page poem slot is missing a poem line")
    lastmods = _home_lastmods(sitemap)
    if lastmods != [when.isoformat()]:
        raise ValueError("sitemap home lastmod does not match the Central date")


def live_matches(rendered: dict[str, bytes], live: dict[str, bytes] | None) -> bool:
    if live is None:
        return False
    for name in UPLOAD_NAMES:
        if name not in live or name not in rendered:
            return False
        if live[name] != rendered[name]:
            return False
    return True


def activity_error(last_commit_at: datetime, now: datetime) -> str | None:
    elapsed = now - last_commit_at
    if elapsed < timedelta(days=QUIET_DAYS):
        return None
    days = elapsed.days
    return (
        f"The last commit is {days} days old. "
        f"GitHub disables scheduled workflows on a public repository after "
        f"{SCHEDULE_CUTOFF_DAYS} days without a commit. "
        "This run still published or left the live files in place. "
        "A commit on master resets the clock. "
        "Re-enable a stopped schedule from the Actions tab."
    )


class FtpSession(Protocol):
    def exists(self, name: str) -> bool: ...

    def read(self, name: str) -> bytes: ...

    def write(self, name: str, data: bytes) -> None: ...

    def rename(self, src: str, dst: str) -> None: ...

    def delete(self, name: str) -> None: ...

    def size(self, name: str) -> int: ...


class FtpsSession:
    def __init__(self, ftp: FTP_TLS):
        self._ftp = ftp

    def exists(self, name: str) -> bool:
        try:
            self.size(name)
        except error_perm as error:
            if str(error).startswith("550"):
                return False
            raise
        return True

    def read(self, name: str) -> bytes:
        chunks: list[bytes] = []
        self._ftp.retrbinary(f"RETR {name}", chunks.append)
        return b"".join(chunks)

    def write(self, name: str, data: bytes) -> None:
        self._ftp.storbinary(f"STOR {name}", BytesIO(data))

    def rename(self, src: str, dst: str) -> None:
        self._ftp.rename(src, dst)

    def delete(self, name: str) -> None:
        self._ftp.delete(name)

    def size(self, name: str) -> int:
        self._ftp.voidcmd("TYPE I")
        value = self._ftp.size(name)
        if value is None:
            raise OSError(f"FTP server did not return a size for {name}")
        return value

    def close(self) -> None:
        try:
            self._ftp.quit()
        except Exception:
            try:
                self._ftp.close()
            except Exception:
                return


def _temp_name(name: str) -> str:
    return f"{name}{TEMP_SUFFIX}"


def _backup_name(name: str) -> str:
    return f"{name}{BACKUP_SUFFIX}"


def reconcile(session: FtpSession, name: str) -> None:
    if not session.exists(name) and session.exists(_backup_name(name)):
        session.rename(_backup_name(name), name)
    if session.exists(_temp_name(name)):
        session.delete(_temp_name(name))


def upload_atomic(session: FtpSession, name: str, data: bytes) -> None:
    temp = _temp_name(name)
    backup = _backup_name(name)
    session.write(temp, data)
    if session.size(temp) != len(data):
        session.delete(temp)
        raise ValueError(f"{temp} size does not match the rendered bytes")
    if session.exists(name):
        if session.exists(backup):
            session.delete(backup)
        session.rename(name, backup)
    try:
        session.rename(temp, name)
    except Exception:
        if not session.exists(name) and session.exists(backup):
            session.rename(backup, name)
        raise
    if session.exists(backup):
        session.delete(backup)


def _read_live(session: FtpSession) -> dict[str, bytes] | None:
    live: dict[str, bytes] = {}
    for name in UPLOAD_NAMES:
        if not session.exists(name):
            return None
        live[name] = session.read(name)
    return live


def publish_rendered(session: FtpSession, rendered: dict[str, bytes]) -> str:
    for name in UPLOAD_NAMES:
        reconcile(session, name)
    if live_matches(rendered, _read_live(session)):
        return "already current"
    for name in UPLOAD_NAMES:
        upload_atomic(session, name, rendered[name])
    return "uploaded"


def connect_ftps(server: str, username: str, password: str, server_dir: str) -> FtpsSession:
    ftp = FTP_TLS(context=ssl._create_unverified_context(), timeout=60)
    try:
        ftp.connect(server, 21)
        ftp.login(username, password)
        ftp.prot_p()
        ftp.cwd(server_dir)
    except Exception:
        ftp.close()
        raise
    return FtpsSession(ftp)


def _read_rendered(root: Path) -> dict[str, bytes]:
    return {name: (root / name).read_bytes() for name in UPLOAD_NAMES}


def _ftp_settings() -> dict[str, str] | None:
    settings = {name: os.environ.get(name, "") for name in FTP_ENV}
    if any(value == "" for value in settings.values()):
        return None
    return settings


def _public_error(error: BaseException, password: str) -> str:
    text = str(error)
    if password:
        text = text.replace(password, "***")
    return text


def _activity_exit(root: Path) -> int:
    try:
        completed = subprocess.run(
            ["git", "log", "-1", "--format=%cI"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
        last_commit_at = datetime.fromisoformat(completed.stdout.strip())
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"refresh_home_reading: {error}", file=sys.stderr)
        return 1
    message = activity_error(last_commit_at, datetime.now(timezone.utc))
    if message is None:
        return 0
    print(message, file=sys.stderr)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::error title=Schedule cutoff::{message}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Upload today's Central-time home reading.")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    root = args.root
    when = scheduled_reading_date(datetime.now(timezone.utc))
    try:
        render_root(root, when)
    except ValueError as error:
        print(f"refresh_home_reading: {error}", file=sys.stderr)
        return 1
    try:
        rendered = _read_rendered(root)
        validate_publish(
            rendered["index.html"].decode("utf-8"),
            rendered["sitemap.xml"].decode("utf-8"),
            when,
        )
    except (OSError, UnicodeDecodeError, ValueError) as error:
        print(f"refresh_home_reading: {error}", file=sys.stderr)
        return 1
    settings = _ftp_settings()
    if settings is None:
        print("refresh_home_reading: upload was not attempted", file=sys.stderr)
        return 1
    password = settings["FTP_PASSWORD"]
    session = None
    try:
        session = connect_ftps(
            settings["FTP_SERVER"],
            settings["FTP_USERNAME"],
            password,
            settings["FTP_SERVER_DIR"],
        )
        outcome = publish_rendered(session, rendered)
    except TRANSFER_ERRORS as error:
        print(f"refresh_home_reading: {_public_error(error, password)}", file=sys.stderr)
        return 1
    finally:
        if session is not None:
            session.close()
    print(f"refresh_home_reading: {when.isoformat()} {outcome}")
    return _activity_exit(root)


if __name__ == "__main__":
    raise SystemExit(main())
