from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

from tools.render_home_reading import central_today


HOME_LOC = "https://lincolndevotional.com/"
UPLOAD_NAMES = ("index.html", "sitemap.xml")
REQUIRED_SLOTS = ("title", "kjv", "verse-ref", "poem")
QUIET_DAYS = 45
SCHEDULE_CUTOFF_DAYS = 60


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
        f"The last commit is {days} days old, GitHub disables scheduled workflows "
        f"on a public repository after {SCHEDULE_CUTOFF_DAYS} days without a commit, "
        "this run still published or left the live files in place, a commit on master "
        "resets the clock, and a stopped schedule is re-enabled from the Actions tab."
    )
