# Lincoln Daily Devotional

A static website and structured dataset based on *The Believer’s Daily Treasure*, a 19th-century Christian devotional long associated with President Abraham Lincoln and his personal reading.

This repository provides a faithful digital presentation of the devotional along with a reusable, machine-readable dataset intended for reading, study, or reuse without restriction.

---

## About the Project

*The Believer’s Daily Treasure* was first published in the mid-1800s and reflects the devotional language and scriptural usage common to that period, including extensive use of the King James Bible.

The devotional remained in circulation through later printings, most notably the 1957 reprint by Carl Sandburg commonly titled *Lincoln’s Daily Devotional*, as well as the modern edition currently published by Applewood Books. These editions have played an important role in preserving and sharing the text with new generations of readers.

This project builds on that tradition by presenting the devotional in a simple, static digital form and by providing a clean, structured dataset for others to reuse.

---

## Text Sources and Editorial Approach

The goal of this project is preservation and accuracy, not revision.

Editorial work focused on:

- Faithful transcription of historical poems, while updating bible references and verse text
- Correction of clear typographical and transcription errors that have propagated across editions
- Retention of historical language, spelling, and tone
- Consistent formatting of poetry and line breaks where source material varied
- Preservation of King James Bible language and references

One poem substitution present in later printings was removed in favor of the original poem in the devotional. No doctrinal, theological, or stylistic reinterpretation has been introduced.

---

## Enhancements in This Digital Edition

- **Complete Scripture Text**  
  Physical printings often truncated verses to fit the page. This edition restores full verse text using the 1769 Oxford King James Version (KJV) while preserving original references and correcting minor citation errors where necessary.

- **Accessibility and Usability**  
  Responsive layout for mobile and desktop, dark mode support, and fast page loads.

- **Structured Data**  
  The devotional is provided as a single JSON dataset for easy reuse in other projects.

---

## Features

- **Daily Entry Loading**  
  Automatically displays the correct devotional for the current date.

- **Navigation**  
  Previous and next day navigation, plus a date picker to jump to any entry.

- **Visual Design**  
  Clean, typography-focused layout inspired by historical printing and designed for screens.

- **Static Architecture**  
  Fully static HTML, CSS, and JavaScript. No backend, database, or build tools required.

- **Reading preferences**
  The homepage and all 366 dated pages share a compact reader. KJV is the default. Choose ESV or Compare where the second translation is available. Open Aa Settings for text size, translation and light or dark mode. On a reading, the translation beside the Scripture reference opens the same choices with their full names. This browser remembers translation, text size, and light or dark mode. With JavaScript off, the static readings include both available translations.

- **Guided collections**
  By Topic offers seven reader needs, 40 topics, and a monthly archive. Selecting a collection brings its readings forward in calendar order, each with a Scripture reference and a poem excerpt. For example, `/explore/?need=grieving-a-loss` opens the Grief collection. Its first reading at `/entries/august-8/#need=grieving-a-loss` leads to October 23. The regular August 8 page still leads to August 9. Share always uses the plain dated link. Unknown collection fragments fall back to calendar navigation.

- **Library**
  Bookmarks and the 30 most recent reading visits are stored in this browser on this device. A visit records a date key and any active collection, without a copy of the passage. By Topic uses recent visits to offer the next reading in a collection. Under Library → History, readers can pause recording or clear history and collection progress while keeping bookmarks. Clearing site storage removes the library and preferences. Readers can still browse when site storage is unavailable.

- **Search Devotions**
  Search all 366 entries from `/explore/` by title, scripture reference, poem, or KJV/ESV verse text. Search ignores case and repeated whitespace and matches literal text, including partial words and contiguous phrases. It combines with the existing topic or need filter and keeps results in calendar order. The index loads only when search receives focus or input; ESV snippets retain their translation label. All entry links remain available without JavaScript.

- **Sharing Previews**
  Every dated entry has a static image with a large, reviewed headline and Lincoln's hat profile. General pages use an evergreen site card. Images and social metadata are available without JavaScript or per-share generation. See [Sharing previews](docs/SHARING.md) for filenames, editorial review, regeneration, validation, and cache updates.

---

## Quick Start

No build tools or package managers are required.

1. Clone the repository:

   ```bash
   git clone https://github.com/AndreRobitaille/LincolnDevotional.git
   cd LincolnDevotional
   ```

2. Open `index.html` in your browser.

   Or run a local server:

   ```bash
   python3 -m http.server
   ```

   Then visit `http://localhost:8000`.

---

## Deployment and Default Branch

`master` is the default branch locally and on GitHub. Every push to `master`, including
a merged pull request, runs `.github/workflows/deploy.yml`: it validates the taxonomy,
runs the Python tests, checks the committed sharing images, writes that day's
reading into the home page, and then uploads the site to production over FTPS. There is no staging step or manual deployment gate. Pull
requests targeting `master` run the same validation without uploading.

`.github/workflows/refresh-home.yml` runs at 05:37, 06:37, and 15:17 UTC. It renders
the Central-time reading and uploads only `index.html` and `sitemap.xml`. During
daylight time, 05:37 UTC is 12:37 AM CDT, just after midnight in Chicago, and publishes
that new day. During standard time, 05:37 UTC is 11:37 PM CST, still the previous
evening, so the run publishes that Chicago date and does not publish the UTC date. The
06:37 UTC run is after midnight in both seasons: 12:37 AM CST or 1:37 AM CDT. The
15:17 UTC run is a mid-morning backup if an overnight run is delayed or dropped:
9:17 AM CST or 10:17 AM CDT. Matching live files stay in place. The workflow checks both files
before upload. It stores each file under a temporary name and then renames that file
into place. If `master` has no commit for 45 days, the job fails and says GitHub
disables scheduled workflows on a public repository after 60 days without a commit.
The workflow does not commit the rendered page.

For an existing clone whose local branch is still named `main`, update it with:

```bash
git branch -m main master
git fetch origin --prune
git branch --set-upstream-to=origin/master master
git remote set-head origin -a
```

New clones select `master` automatically. The default branch requires a pull request
and a successful `deploy` check, and prevents deletion and force pushes.

---

## Design and release references

- [Dated readings and crawlability](docs/superpowers/specs/2026-05-09-entry-pages-seo-design.md)
- [Static date picker](docs/superpowers/specs/2026-05-19-static-entry-date-picker-design.md)
- [Explore design](docs/superpowers/specs/2026-05-19-explore-topics-design.md) and [approved focused taxonomy](docs/superpowers/proposals/2026-11-01-focused-tags/README.md)
- [Search metadata](docs/superpowers/specs/2026-05-20-seo-metadata-refresh-design.md) and [sharing previews](docs/SHARING.md)
- [Historical SEO release review](docs/PR-11-REVIEW.md)

## Developer Tools

The repository includes Python scripts in the `tools/` directory to manage data.

### Setup

To fetch ESV verses, you need an API key from [API.ESV.org](https://api.esv.org/).
Create a `.env` file in the project root:

```bash
ESV_API_KEY=your_api_key_here
```

### Local validation

The [deploy workflow](.github/workflows/deploy.yml) defines the CI checks. To run
the local test suite with Chromium, install the pinned test dependencies.

```bash
python3 -m pip install -r tools/test_requirements.txt
python3 -m playwright install chromium
python3 -m unittest discover -s tests
```

### Reader performance

The daily refresh includes today's reading and the nearest readings in the home
page. This keeps the first Previous and Next taps quick even when a reader's
local date differs from Chicago's. The book always includes February 29, so the
refresh accounts for the extra entry in non-leap years. Jumping farther loads
the same `data/search-index.json` that Explore loads on demand. Browsers can
reuse it for an hour. If that request fails, the reader uses `entries.json`
and `routes.json` for KJV navigation and retries the index on the next distant
jump. The source `data/esv_cache.json` is a build input excluded from FTPS.
Dated readings and the monthly archive work without JavaScript.

Run `python3 tools/generate_entry_pages.py` after editing the site CSS or JavaScript.
It updates the asset URLs on all pages using hashes of the files. Keep the daily
reading and its neighbors together by using `tools/render_home_reading.py` to
change the date.

The reader serves the same Latin WOFF2 files from Google Fonts locally. The
original files are [Newsreader](https://fonts.gstatic.com/s/newsreader/v26/cY9VfjOCX1hbuyalUrK49dLac06G1ZGsZBtoBAbNJYQ.woff2),
[Crimson Pro](https://fonts.gstatic.com/s/crimsonpro/v28/q5uDsoa5M_tv7IihmnkabARboYE.woff2)
and [Crimson Pro italic](https://fonts.gstatic.com/s/crimsonpro/v28/q5uSsoa5M_tv7IihmnkabAReu49Y_Bo-HVKMBi6Ue6s8fNE.woff2).
Their licenses are in [assets/fonts](assets/fonts). When changing fonts, check
the reading and By Topic on a narrow screen with a slow connection. Watch for
moved controls and changed line breaks, including with saved reading preferences.

### Scripts

- **Tag entries** — `python3 tools/tag_entries_openai.py --dry-run --limit 2 --report`
  A dry run prints sample tags without calling OpenAI or writing files. Live runs use `gpt-6.1-terra` through the Responses API and require `OPENAI_API_KEY` in the environment. Use `--entry 0101` to tag just January 1. Without an entry or limit, a fresh run tags all 366 readings. A draft from another model cannot be resumed with `--resume`.

- **Audit Topics**: `python3 tools/audit_topics.py`
  Validates all 366 assignments before generation and deployment. Labels use one or two words where possible and never more than three; each topic or reader need contains at most 25 readings, including secondary membership. The taxonomy has 40 topics and 7 reader needs. See the [editorial record](docs/superpowers/proposals/2026-11-01-focused-tags/README.md) for definitions and full passage lists.

- **Stamp the home page reading**: `python3 tools/render_home_reading.py`
  Writes the reading for one calendar date into `index.html`, and sets the home page `lastmod` in `sitemap.xml` to that date. The date defaults to today in Central time. Pass `--date YYYY-MM-DD` to choose another day. The deploy workflow runs this before upload, so the published reading is that Central date. JavaScript still shows the visitor's local date when that date differs.

- **Generate Pages and Search Index**: `python3 tools/generate_entry_pages.py`
  Rebuilds committed entry pages, the explore page, and `data/search-index.json` from local data. ESV text comes only from `data/esv_cache.json`; generation makes no API calls. Before writing, the generator expands cached reference ranges and rejects more than 500 verse occurrences or more than half of any book. Book/chapter verse totals are read from the bundled KJV SWORD module using Python's standard library. Repeated or overlapping quotations count each time; unknown or invalid references fail the check.

- **Generate Sharing Images**: `python3 tools/generate_share_images.py`
  Install the maintenance dependency with `python3 -m pip install -r tools/share_requirements.txt`. Rebuilds the 367 committed PNGs in `assets/og/v1/` using bundled artwork and fonts, with no API or AI calls. Run `python3 tools/generate_share_images.py --check` to verify all images without writing. Review changed source entries and their headlines before regeneration; see [Sharing previews](docs/SHARING.md).

- **Fetch ESV Verses**: `python3 tools/fetch_esv.py --all`  
  Fetches verse text from the ESV API and caches it locally in `data/esv_cache.json`.
  Use the `--help` switch for additional options.
  
- **Audit Data**: `python3 tools/audit_esv.py`  
  Checks for reference mismatches, empty text, or suspicious formatting.
  
- **Clean Data**: `python3 tools/clean_esv.py`  
  Normalizes punctuation and capitalization in cached verses.
