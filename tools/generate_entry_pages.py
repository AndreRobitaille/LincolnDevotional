from __future__ import annotations

from datetime import date
from functools import cache
from html import escape
import hashlib
import json
from pathlib import Path
import subprocess
from xml.etree import ElementTree as ET

if __package__:
    from .audit_topics import validate as validate_topics
    from .esv_limits import validate_esv_cache
    from .social_meta import (
        build_share_title, load_headlines, refresh_static_share_meta,
        render_image_meta, validate_headlines,
    )
else:
    from audit_topics import validate as validate_topics
    from esv_limits import validate_esv_cache
    from social_meta import (
        build_share_title, load_headlines, refresh_static_share_meta,
        render_image_meta, validate_headlines,
    )


MONTH_NAMES = {
    1: "january",
    2: "february",
    3: "march",
    4: "april",
    5: "may",
    6: "june",
    7: "july",
    8: "august",
    9: "september",
    10: "october",
    11: "november",
    12: "december",
}

ROOT = Path(__file__).resolve().parent.parent
ENTRIES_PATH = ROOT / "data" / "entries.json"
ESV_CACHE_PATH = ROOT / "data" / "esv_cache.json"
OUTPUT_ROOT = ROOT
SITE_URL = "https://lincolndevotional.com"
SITE_NAME = "The Believer's Daily Treasure"
HOMEPAGE_DESCRIPTION = (
    "A short daily Christian devotional with Scripture for every day, drawn from "
    "The Believer’s Daily Treasure, the devotional Abraham Lincoln carried."
)
EXPLORE_TITLE = "All 366 Daily Devotions by Date and Topic • Lincoln's Devotional"
EXPLORE_DESCRIPTION = (
    "Browse all 366 daily devotions from The Believer's Daily Treasure by month, "
    "topic, or need, including comfort, hope, strength, peace, and guidance."
)
ENTRY_TITLE_SUFFIX = " • Lincoln's Devotional"
ENTRY_TITLE_LIMIT = 65
SITEMAP_LASTMOD_CACHE = "data/sitemap_lastmod.json"
ROUTES_PATH = ROOT / "data" / "routes.json"
REQUIRED_FIELDS = ("mmdd", "month", "day", "display_date", "title", "bible_verse", "verse_ref", "poem")


def load_json(path: Path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def slugify_entry(entry):
    month_name = MONTH_NAMES[entry["month"]]
    return f"{month_name}-{entry['day']}"


def build_entry_href(entry):
    return f"/entries/{slugify_entry(entry)}/"


def build_entry_title(entry):
    base = f"{entry['display_date']} Devotional: {entry['title']}"
    with_suffix = base + ENTRY_TITLE_SUFFIX
    if len(with_suffix) <= ENTRY_TITLE_LIMIT:
        return with_suffix
    return base


def current_lastmod_date():
    return date.today().isoformat()


@cache
def versioned_asset(filename):
    digest = hashlib.sha256((ROOT / filename).read_bytes()).hexdigest()[:12]
    return f"{filename}?v={digest}"


def render_page_assets(prefix, page):
    # Apply the saved reading layout before first paint, even on a slow connection.
    initial_layout = """<script>
      (() => {
        const layout = document.documentElement.dataset;
        layout.theme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
        layout.translation = "kjv";
        layout.loading = "";
        const steps = document.getElementById("collection-data");
        if (steps && location.hash && Object.hasOwn(JSON.parse(steps.textContent), location.hash.slice(1))) {
          layout.loading = "collection";
        }
        document.addEventListener("DOMContentLoaded", () => {
          delete layout.loading;
          // If preferences failed to load, leave both translations readable.
          if (document.querySelector(".open-settings").hidden) delete layout.translation;
          if (typeof readingLibrary === "undefined") {
            document.querySelector('.site-nav [href$="#library"]').hidden = true;
          }
        });
        try {
          layout.theme = localStorage.getItem("theme") || layout.theme;
          layout.size = JSON.parse(localStorage.getItem("treasure.size")) || "normal";
          layout.translation = JSON.parse(localStorage.getItem("treasure.translation")) || "kjv";
        } catch {}
      })();
    </script>"""
    # Discover scripts while the HTML downloads. Deferred scripts still run in order.
    scripts = ["library.js", "theme.js"]
    if page == "explore":
        scripts.append("explore.js")
    elif page in ("home", "entry"):
        scripts.extend(["reader.js", "permalink.js"])
        scripts.append("script.js" if page == "home" else "static-entry-nav.js")
    scripts.append("analytics.js")
    return "\n    ".join([
        initial_layout,
        f'<link rel="stylesheet" href="{prefix}{versioned_asset("style.css")}" />',
        f'<link rel="preload" href="{prefix}assets/fonts/newsreader-latin-v26.woff2" as="font" type="font/woff2" crossorigin />',
        f'<link rel="preload" href="{prefix}assets/fonts/crimsonpro-latin-v28.woff2" as="font" type="font/woff2" crossorigin />',
        *(f'<script defer src="{prefix}{versioned_asset(name)}"></script>' for name in scripts),
    ])


def refresh_static_assets(path, page):
    html = path.read_text(encoding="utf-8")
    start, end = "<!-- Page assets -->", "<!-- End page assets -->"
    before, rest = html.split(start, 1)
    _, after = rest.split(end, 1)
    block = render_page_assets("", page)
    path.write_text(f"{before}{start}\n    {block}\n    {end}{after}", encoding="utf-8")


def build_description(entry):
    title = entry["title"].strip()
    date_text = entry["display_date"].strip()
    verse_ref = entry["verse_ref"].strip()
    bible_verse = entry["bible_verse"].strip()
    prefix = f"{date_text}: {title}. {verse_ref}. "
    excerpt = truncate_at_word_boundary(bible_verse, max(40, 160 - len(prefix)))
    description = f"{prefix}{excerpt}"
    if len(description) > 160:
        description = truncate_at_word_boundary(description, 160)
    return description


def truncate_at_word_boundary(text, max_length):
    normalized = " ".join(text.split())
    if len(normalized) <= max_length:
        return normalized
    cutoff = max_length - 3
    truncated = normalized[:cutoff].rsplit(" ", 1)[0].rstrip(".,;:- ")
    if not truncated:
        truncated = normalized[:cutoff].rstrip(".,;:- ")
    truncated = truncated.rstrip(".,;:- ")
    return f"{truncated}..."


def normalize_site_url(site_url):
    return site_url.rstrip("/")


def render_common_social_meta(site_url, entry=None, title=None, description=None):
    return f'''<meta property="og:type" content="website" />
    <meta property="og:site_name" content="{SITE_NAME}" />
    {render_image_meta(site_url, entry, title, description)}
    <link rel="icon" href="/favicon.ico" sizes="any" />
    <link rel="icon" href="/icon.svg" type="image/svg+xml" />
    <link rel="apple-touch-icon" href="/apple-touch-icon.png" />'''


def render_static_date_picker(entry):
    return f"""
              <div
                class="date-picker-wrap"
                data-entry-mmdd="{entry['mmdd']}"
                data-routes-path="../../data/routes.json"
              >
                <span class="date-picker-label">Jump to</span>
                <span class="current-date-display">{escape(entry['display_date'])}</span>
                <input type="date" class="nav-date-input" aria-label="Jump to another date" aria-describedby="dateJumpStatus" hidden />
              </div>"""


def normalize_poem_lines(poem_text):
    return [line.replace("\r", "") for line in poem_text.splitlines()]


def validate_entries(entries):
    seen_slugs = set()
    for entry in entries:
        missing = [field for field in REQUIRED_FIELDS if not entry.get(field)]
        if missing:
            raise ValueError(f"Entry {entry.get('mmdd', '<unknown>')} missing required fields: {', '.join(missing)}")

        slug = slugify_entry(entry)
        if slug in seen_slugs:
            raise ValueError(f"Duplicate slug generated: {slug}")
        seen_slugs.add(slug)


def render_poem_html(poem_text):
    poem_lines = []
    for line in normalize_poem_lines(poem_text):
        class_name = "poem-line poem-line--blank" if not line.strip() else "poem-line"
        poem_lines.append(f'<div class="{class_name}">{escape(line)}</div>')
    return "\n".join(poem_lines)


def render_esv_block(esv_text):
    if not esv_text:
        return ""
    return f"""<div class="verse-block">
                <span class="version-label">ESV</span>
                <p class="entry-text">{escape(esv_text)}</p>
              </div>"""


def render_primary_nav(prefix, current_page=None):
    links = [
        ("Today", "/", current_page == "devotional"),
        ("By Topic", f"{prefix}explore/", current_page == "explore"),
        ("Library", f"{prefix}explore/#library", False),
        ("About", f"{prefix}about.html", current_page == "about"),
    ]
    items = []
    for label, href, active in links:
        active_attr = ' aria-current="page"' if active else ""
        items.append(f'<a{active_attr} href="{href}">{label}</a>')
    return f'<nav class="site-nav" aria-label="Primary">{"".join(items)}</nav>'


def render_site_header(prefix, current_page):
    heading = "h1" if current_page == "home" else "p"
    nav_page = "devotional" if current_page == "home" else current_page
    return f"""<header class="site-header">
        <div class="brand">
          <p class="site-eyebrow">Abraham Lincoln's Daily Devotional</p>
          <{heading} class="site-title">The Believer's Daily Treasure</{heading}>
        </div>
        {render_primary_nav(prefix, nav_page)}
        <button type="button" class="open-settings" aria-haspopup="dialog" aria-controls="preferences" hidden>
          <span aria-hidden="true">Aa</span> Settings
        </button>
      </header>
      <dialog id="preferences" aria-labelledby="preferences-title" closedby="any">
        <form method="dialog">
          <strong id="preferences-title">Reading preferences</strong>
          <button type="submit">Close <span aria-hidden="true">×</span></button>
        </form>
        <div class="reader-controls">
          <p id="translation-label" class="facet-legend">Bible translation</p>
          <div class="translations" role="group" aria-labelledby="translation-label">
            <button type="button" data-version="kjv">KJV</button>
            <button type="button" data-version="esv">ESV</button>
            <button type="button" data-version="both">Compare</button>
          </div>
          <label class="type-size">Text size
            <select aria-label="Reading text size">
              <option value="normal">Standard text</option>
              <option value="large">Large text</option>
              <option value="largest">Extra large text</option>
            </select>
          </label>
          <button class="theme-toggle" id="themeToggle" type="button">Dark mode</button>
          <p role="status"></p>
        </div>
      </dialog>"""


def render_site_footer(prefix):
    return f"""<footer class="site-footer">
        <a href="https://lincolndevotional.com/">LincolnDevotional.com</a>
        <span aria-hidden="true">·</span>
        <a href="https://tworiversmatters.com/">TwoRiversMatters.com</a>
        <span aria-hidden="true">·</span>
        <a href="{prefix}copyright.html">Copyright</a>
      </footer>"""


def inline_json(data):
    # Script contents are raw text. Avoid both closing tags and HTML entities.
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")


def collection_steps(payload):
    """Calendar order within each collection, with only the current step on each page."""
    steps = {entry["mmdd"]: {} for entry in payload["entries"]}
    for facet, field in (("topic", "topics"), ("need", "needs")):
        for group in payload[field]:
            slug = group["slug"]
            key = f"{facet}={slug}"
            members = [entry for entry in payload["entries"] if slug in entry[field]]
            for i, entry in enumerate(members):
                step = {"name": group["name"], "number": i + 1, "total": len(members)}
                if i:
                    step["previous"] = members[i - 1]["href"]
                if i + 1 < len(members):
                    step["next"] = members[i + 1]["href"]
                    step["next_title"] = members[i + 1]["title"]
                steps[entry["mmdd"]][key] = step
    return steps


def render_topic_chips(steps, primary):
    if not steps:
        return ""
    chips = []
    for key, step in sorted(steps.items(), key=lambda item: item[0] != f"topic={primary}"):
        cls = "topic-chip topic-chip--primary" if key == f"topic={primary}" else "topic-chip"
        chips.append(f'<a class="{cls}" href="/explore/?{escape(key)}">{escape(step["name"])}</a>')
    return f'<details class="entry-topic-chips"><summary>Related</summary><div>{"".join(chips)}</div></details>'


def render_reader_controls():
    return """<details class="version-picker" hidden>
                <summary><span class="visually-hidden">Change Bible translation, currently </span><span class="selected-version">KJV</span></summary>
                <div class="version-list" role="group" aria-label="Bible translation">
                  <button type="button" data-version="kjv">King James Version (KJV)</button>
                  <button type="button" data-version="esv">English Standard Version (ESV)</button>
                  <button type="button" data-version="both">Compare both</button>
                </div>
              </details>"""


def render_reading_actions(href, link_title, topic_chips):
    return f"""<div class="reading-actions">
        <button class="bookmark" type="button" hidden>
          <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 3h14v18l-7-5-7 5z"/></svg>
          <span>Bookmark</span>
        </button>
        <aside class="entry-permalink" id="devotionLinkArea" aria-label="Share this devotion">
          <a id="devotionLink" class="entry-permalink-link" href="{href}" data-link-title="{escape(link_title)}">
            <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M12 15V2 M7 7l5-5 5 5 M7 10H4v11h16V10h-3"/></svg>
            Share<span class="visually-hidden"> this devotion</span>
          </a>
        </aside>
        {topic_chips}
      </div>
      <p class="reader-status" role="status"></p>"""


def build_explore_payload(entries, entry_topics, topic_taxonomy):
    topic_list = topic_taxonomy.get("topics", [])
    need_list = topic_taxonomy.get("reader_needs", [])

    topic_counts = {topic["slug"]: 0 for topic in topic_list}
    primary_counts = {topic["slug"]: 0 for topic in topic_list}
    need_counts = {need["slug"]: 0 for need in need_list}

    entry_records = []
    for entry in entries:
        assignment = entry_topics.get(entry["mmdd"], {})
        primary = assignment.get("primary_topic") or ""
        topics = list(assignment.get("topics", []))
        needs = list(assignment.get("reader_needs", []))
        if primary and primary in primary_counts:
            primary_counts[primary] += 1
        for slug in topics:
            if slug in topic_counts:
                topic_counts[slug] += 1
        for slug in needs:
            if slug in need_counts:
                need_counts[slug] += 1
        entry_records.append({
            "mmdd": entry["mmdd"],
            "month": entry["month"],
            "display_date": entry["display_date"],
            "title": entry["title"],
            "href": build_entry_href(entry),
            "primary": primary,
            "verse_ref": entry["verse_ref"],
            "first_line": entry["poem"].splitlines()[0],
            "topics": topics,
            "needs": needs,
        })

    topics_payload = [
        {
            "slug": topic["slug"],
            "name": topic["name"],
            "description": topic.get("description", ""),
            "count": topic_counts.get(topic["slug"], 0),
            "primary_count": primary_counts.get(topic["slug"], 0),
            "group": topic.get("group", "Topics"),
        }
        for topic in topic_list
    ]
    needs_payload = [
        {
            "slug": need["slug"],
            "name": need["name"],
            "description": need.get("description", ""),
            "count": need_counts.get(need["slug"], 0),
        }
        for need in need_list
    ]
    months_payload = [
        {"number": number, "name": name.capitalize()}
        for number, name in MONTH_NAMES.items()
    ]
    legacy_path = ROOT / "data" / "legacy_tag_suggestions.json"
    legacy = load_json(legacy_path) if legacy_path.exists() else {}
    available = {
        record["slug"]: {"facet": facet, "name": record["name"]}
        for facet, records in (("topic", topics_payload), ("need", needs_payload))
        for record in records
    }
    legacy_suggestions = {
        slug: [dict(available[target], slug=target) for target in targets if target in available]
        for slug, targets in legacy.items()
    }
    return {
        "entries": entry_records,
        "topics": topics_payload,
        "needs": needs_payload,
        "months": months_payload,
        "total": len(entry_records),
        "legacy": legacy_suggestions,
    }


def build_search_index(entries, esv_cache):
    validate_esv_cache(esv_cache)
    return [
        {
            "mmdd": entry["mmdd"],
            "display_date": entry["display_date"],
            "title": entry["title"],
            "href": build_entry_href(entry),
            "verse_ref": entry["verse_ref"],
            "devotional": entry["poem"],
            "kjv": entry["bible_verse"],
            "esv": esv_cache.get(entry["mmdd"], {}).get("text", ""),
        }
        for entry in entries
    ]


def render_facet_chip(slug, label, count, facet):
    disabled = " disabled" if count == 0 else ""
    count_html = f'<span class="facet-chip-count">{count}</span>' if count else '<span class="facet-chip-count facet-chip-count--zero">0</span>'
    return (
        f'<button class="facet-chip" type="submit" name="{facet}" '
        f'value="{escape(slug)}"{disabled} aria-pressed="false">'
        f'<span class="facet-chip-label">{escape(label)}</span>{count_html}</button>'
    )


def render_explore_results(payload):
    sections = []
    for month in payload["months"]:
        entries = [entry for entry in payload["entries"] if entry["month"] == month["number"]]
        if not entries:
            continue
        count = len(entries)
        count_label = "1 devotion" if count == 1 else f"{count} devotions"
        items = "".join(
            f'<li><a class="explore-entry" href="{escape(entry["href"])}">'
            f'<span class="explore-entry-date">{escape(entry["display_date"])}</span>'
            f'<span class="explore-entry-title">{escape(entry["title"])}</span>'
            '</a></li>'
            for entry in entries
        )
        sections.append(
            f'<section class="explore-month" id="month-{month["number"]}"><header class="explore-month-header">'
            f'<h2 class="explore-month-title" tabindex="-1">{escape(month["name"])}</h2>'
            f'<span class="explore-month-count">{count_label}</span></header>'
            f'<ul class="explore-entries-list">{items}</ul></section>'
        )
    return "\n".join(sections)


def render_topic_groups(topics):
    groups = {}
    for topic in topics:
        groups.setdefault(topic["group"], []).append(topic)
    sections = []
    for group, records in groups.items():
        chips = "".join(
            render_facet_chip(topic["slug"], topic["name"], topic["count"], "topic")
            for topic in records
        )
        sections.append(
            '<div class="topic-group">'
            f'<h2 class="topic-group-title">{escape(group)}</h2>'
            f'<div class="facet-chips" role="group" aria-label="{escape(group)}">'
            f'{chips}</div></div>'
        )
    return "".join(sections)


def render_explore_page(topic_taxonomy, payload, site_url):
    topic_groups = render_topic_groups(payload["topics"])
    need_chips_html = "".join(
        render_facet_chip(need["slug"], need["name"], need["count"], "need")
        for need in payload["needs"]
    )

    needs_have_any = any(need["count"] > 0 for need in payload["needs"])
    needs_note = "" if needs_have_any else (
        '<p class="facet-empty-note">Reader-need tagging is in progress — these filters will populate as entries are tagged.</p>'
    )

    inline_payload = inline_json(payload)

    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <link rel="canonical" href="{site_url}/explore/" />
    <title>{escape(EXPLORE_TITLE)}</title>
    <meta name="description" content="{escape(EXPLORE_DESCRIPTION)}" />
    <meta property="og:title" content="{escape(EXPLORE_TITLE)}" />
    <meta property="og:description" content="{escape(EXPLORE_DESCRIPTION)}" />
    <meta property="og:url" content="{site_url}/explore/" />
    {render_common_social_meta(site_url, title=EXPLORE_TITLE, description=EXPLORE_DESCRIPTION)}
    {render_page_assets("../", "explore")}
  </head>
  <body>
    <div class="page">
      {render_site_header("../", "explore")}
      <main class="main-content explore-main">
        <p class="explore-opening" role="status" hidden></p>
        <script>
          (() => {{
            const params = new URLSearchParams(location.search);
            const library = ["#library", "#history"].includes(location.hash);
            if (!library && !params.get("topic") && !params.get("need") && !history.state?.search) return;
            const opening = document.querySelector(".explore-opening");
            opening.textContent = library ? "Opening your library…" : "Finding devotions…";
            opening.hidden = false;
            // Reveal the static archive even if the enhancement script fails.
            document.addEventListener("DOMContentLoaded", () => {{ opening.hidden = true; }});
          }})();
        </script>
        <header class="explore-header">
          <h1 class="entry-title">Find a devotion for today’s need</h1>
          <p class="explore-filter-description" data-filter-description hidden></p>
        </header>
        <section class="library" aria-label="Your library" hidden>
          <p>Saved in this browser on this device.</p>
          <div class="library-actions">
            <button type="button" data-library="bookmarks">Bookmarks</button>
            <button type="button" data-library="recent">History</button>
          </div>
          <div class="history-controls" hidden>
            <label><input type="checkbox" id="keepHistory" /> Remember the last 30 readings</label>
            <button type="button" id="clearHistory">Clear history</button>
          </div>
          <p role="status" id="libraryStatus"></p>
        </section>

        <section class="explore-filters" aria-label="Filter devotions">
          <div class="explore-search" hidden>
            <label class="facet-legend" for="devotion-search">Search devotions</label>
            <input id="devotion-search" type="search" placeholder="Word, phrase, or Bible reference" aria-describedby="search-status" />
            <p id="search-status" class="explore-search-status" role="status"></p>
          </div>
          <div class="explore-retired" data-retired-filter role="status" hidden></div>
          <form class="collection-picker" method="get" hidden>
            <fieldset class="facet-group" data-facet-group="need">
              <legend class="facet-legend">By need</legend>
              <div class="facet-chips" role="group" aria-label="Reader-need filters">{need_chips_html}</div>{needs_note}
            </fieldset>
            <details class="topic-picker">
              <summary>Browse all {len(payload["topics"])} topics</summary>
              <fieldset class="facet-group" data-facet-group="topic">
                <legend class="visually-hidden">By topic</legend>
                {topic_groups}
              </fieldset>
            </details>
          </form>
        </section>
        <div class="explore-summary">
          <span class="explore-count" data-result-count aria-live="polite">{payload['total']} devotions</span>
          <button class="explore-clear" type="button" hidden>Change collection</button>
          <select class="month-picker" aria-label="Jump to month" hidden>
            <option value="">Choose month</option>
          </select>
        </div>
        <a class="resume-reading" hidden></a>

        <section class="explore-results" data-explore-results aria-label="Devotions">
          {render_explore_results(payload)}
        </section>
      </main>

      {render_site_footer("../")}
    </div>
    <script type="application/json" id="explore-data">{inline_payload}</script>
  </body>
</html>"""




def render_entry_page(entry, previous_entry, next_entry, esv_text, site_url, steps, primary):
    href = build_entry_href(entry)
    canonical_url = f"{site_url}{href}"
    title = build_entry_title(entry)
    share_title = build_share_title(entry)
    description = build_description(entry)
    prev_link = f'<a href="../{slugify_entry(previous_entry)}/">&larr; Previous</a>'
    next_link = f'<a href="../{slugify_entry(next_entry)}/">Next &rarr;</a>'
    date_picker = render_static_date_picker(entry)
    navigation = f"""<nav class="entry-nav" aria-label="Entry navigation">
            {prev_link}{date_picker}
            {next_link}
        </nav>
        <div id="dateJumpStatus" role="status"></div>"""

    prev_head_link = f'<link rel="prev" href="{build_entry_href(previous_entry)}" />' if previous_entry else ""
    next_head_link = f'<link rel="next" href="{build_entry_href(next_entry)}" />' if next_entry else ""

    esv_block = render_esv_block(esv_text)
    poem_html = render_poem_html(entry["poem"])
    topic_chips = render_topic_chips(steps, primary)
    link_title = f"The Believer's Daily Treasure — {entry['display_date']}: {entry['title']}"
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <link rel="canonical" href="{canonical_url}" />
    <title>{escape(title)}</title>
    <meta name="description" content="{escape(description)}" />
    <meta property="og:title" content="{escape(share_title)}" />
    <meta property="og:description" content="{escape(description)}" />
    <meta property="og:url" content="{canonical_url}" />
    {render_common_social_meta(site_url, entry, share_title, description)}
    {prev_head_link}
    {next_head_link}
    <script type="application/json" id="collection-data">{inline_json(steps)}</script>
    {render_page_assets("../../", "entry")}
  </head>
  <body>
    <div class="page">
      {render_site_header("../../", "devotional")}
      <main class="main-content">
        <nav class="collection-nav" aria-label="Reading collection" hidden></nav>
        {navigation}
        <article class="entry-card" aria-live="polite">
          <header class="entry-header">
            <p class="entry-date">{escape(entry['display_date'])}</p>
            <h1 class="entry-title">{escape(entry['title'])}</h1>
          </header>
          <section class="entry-section entry-section--scripture">
            <h2 class="entry-section-title">Scripture</h2>
            <div class="verse-reference">
              <p class="entry-verse-ref">{escape(entry['verse_ref'])}</p>
              {render_reader_controls()}
            </div>
            <div class="verse-columns">
              <div class="verse-block">
                <span class="version-label">KJV</span>
                <p class="entry-text">{escape(entry['bible_verse'])}</p>
              </div>
              {esv_block}
            </div>
          </section>
          <section class="entry-section entry-poem">
            <h2 class="entry-section-title">Poem</h2>
            <div class="entry-text">{poem_html}</div>
          </section>
        </article>
        <nav class="collection-steps" aria-label="Continue reading" hidden></nav>
      </main>

      {render_reading_actions(href, link_title, topic_chips)}
      {render_site_footer("../../")}
    </div>
  </body>
</html>
"""


def sitemap_documents(entries):
    documents = [
        ("/", "index.html"),
        ("/about.html", "about.html"),
        ("/copyright.html", "copyright.html"),
        ("/explore/", "explore/index.html"),
    ]
    for entry in entries:
        href = build_entry_href(entry)
        documents.append((href, f"{href.lstrip('/')}index.html"))
    return documents


def git_tracks(output_root):
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=output_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return False
    try:
        return Path(result.stdout.strip()).resolve() == Path(output_root).resolve()
    except OSError:
        return False


def git_head_bytes(output_root, relative, tracked):
    if not tracked:
        return None
    result = subprocess.run(
        ["git", "show", f"HEAD:{relative}"],
        cwd=output_root,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout


def git_commit_date(output_root, relative, tracked):
    if not tracked:
        return None
    result = subprocess.run(
        ["git", "log", "-1", "--format=%cs", "--", relative],
        cwd=output_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    stamp = result.stdout.strip()
    if len(stamp) == 10 and stamp[4] == "-" and stamp[7] == "-":
        return stamp
    return None


def load_lastmod_cache(path):
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} must be a JSON object")
    return data


def page_fingerprint(output_root, relative):
    path = output_root / relative
    if not path.is_file():
        return "missing", None
    content = path.read_bytes()
    return hashlib.sha256(content).hexdigest(), content


def choose_lastmod(stored, fingerprint, content, head, commit_date, today):
    if isinstance(stored, dict) and stored.get("sha256") == fingerprint and stored.get("lastmod"):
        return stored["lastmod"]
    if content is not None and head is not None and content == head and commit_date:
        return commit_date
    return today


def write_sitemap(entries, output_root, site_url, topic_taxonomy=None):
    """Write sitemap.xml with one lastmod per URL.

    lastmod is the date that URL's page bytes last changed. A committed cache
    (data/sitemap_lastmod.json) stores a sha256 of each page beside its date.
    Regenerating identical pages keeps the stored date, so a no-op build does
    not rewrite sitemap.xml. A changed page gets today's date, unless its bytes
    still match HEAD, in which case the date is that file's last git commit
    (``%cs``). Git is consulted only for this output tree, and only on a cache
    miss.
    """
    output_root = Path(output_root)
    cache_path = output_root / SITEMAP_LASTMOD_CACHE
    cache = load_lastmod_cache(cache_path)
    today = current_lastmod_date()
    tracked = git_tracks(output_root)
    updated = {}
    root = ET.Element("urlset", attrib={"xmlns": "http://www.sitemaps.org/schemas/sitemap/0.9"})

    for url_path, relative in sitemap_documents(entries):
        fingerprint, content = page_fingerprint(output_root, relative)
        stored = cache.get(relative)
        head = None
        commit_date = None
        cache_hit = (
            isinstance(stored, dict)
            and stored.get("sha256") == fingerprint
            and stored.get("lastmod")
        )
        if not cache_hit:
            head = git_head_bytes(output_root, relative, tracked)
            if head is not None and content == head:
                commit_date = git_commit_date(output_root, relative, tracked)
        lastmod = choose_lastmod(stored, fingerprint, content, head, commit_date, today)
        updated[relative] = {"sha256": fingerprint, "lastmod": lastmod}
        url = ET.SubElement(root, "url")
        loc = ET.SubElement(url, "loc")
        loc.text = f"{site_url}{url_path}"
        lastmod_el = ET.SubElement(url, "lastmod")
        lastmod_el.text = lastmod

    sitemap_path = output_root / "sitemap.xml"
    sitemap_path.write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(updated, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def write_robots_txt(output_root, site_url):
    robots_path = output_root / "robots.txt"
    robots_path.write_text(f"User-agent: *\nAllow: /\nSitemap: {site_url}/sitemap.xml\n", encoding="utf-8")


def write_routes_manifest(entries, output_root):
    routes = {
        entry["mmdd"]: build_entry_href(entry)
        for entry in entries
    }
    (output_root / "data").mkdir(parents=True, exist_ok=True)
    routes_path = output_root / "data" / "routes.json"
    routes_path.write_text(json.dumps(routes, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def generate_site(entries, esv_cache, output_root, site_url, topic_taxonomy=None, entry_topics=None):
    site_url = normalize_site_url(site_url)
    validate_entries(entries)
    search_index = build_search_index(entries, esv_cache)
    if topic_taxonomy is not None or entry_topics is not None:
        validate_topics(topic_taxonomy, entry_topics, entries)
    output_root.mkdir(parents=True, exist_ok=True)
    entries_dir = output_root / "entries"
    entries_dir.mkdir(parents=True, exist_ok=True)
    topic_taxonomy = topic_taxonomy or {"topics": []}
    entry_topics = entry_topics or {}
    payload = build_explore_payload(entries, entry_topics, topic_taxonomy)
    steps = collection_steps(payload)

    for index, entry in enumerate(entries):
        slug = slugify_entry(entry)
        entry_dir = entries_dir / slug
        entry_dir.mkdir(parents=True, exist_ok=True)
        previous_entry = entries[index - 1] if index > 0 else entries[-1]
        next_entry = entries[index + 1] if index + 1 < len(entries) else entries[0]
        esv_text = esv_cache.get(entry["mmdd"], {}).get("text", "")
        html = render_entry_page(
            entry, previous_entry, next_entry, esv_text, site_url,
            steps[entry["mmdd"]], entry_topics.get(entry["mmdd"], {}).get("primary_topic"),
        )
        (entry_dir / "index.html").write_text(html, encoding="utf-8")

    explore_dir = output_root / "explore"
    explore_dir.mkdir(parents=True, exist_ok=True)
    (explore_dir / "index.html").write_text(render_explore_page(topic_taxonomy, payload, site_url), encoding="utf-8")

    write_sitemap(entries, output_root, site_url, topic_taxonomy=topic_taxonomy)
    write_robots_txt(output_root, site_url)
    write_routes_manifest(entries, output_root)
    (output_root / "data" / "search-index.json").write_text(
        json.dumps(search_index, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def main():
    entries = load_json(ENTRIES_PATH)
    validate_entries(entries)
    validate_headlines(entries, load_headlines())
    esv_cache = load_json(ESV_CACHE_PATH)
    validate_esv_cache(esv_cache)
    topic_taxonomy = load_json(ROOT / "data" / "topic_taxonomy.json")
    entry_topics = load_json(ROOT / "data" / "entry_topics.json")
    validate_topics(topic_taxonomy, entry_topics, entries)
    for relative, page in (("index.html", "home"), ("about.html", "about"), ("copyright.html", "copyright")):
        refresh_static_share_meta(OUTPUT_ROOT / relative, SITE_URL)
        refresh_static_assets(OUTPUT_ROOT / relative, page)
    generate_site(entries, esv_cache, OUTPUT_ROOT, SITE_URL, topic_taxonomy=topic_taxonomy, entry_topics=entry_topics)


if __name__ == "__main__":
    main()
