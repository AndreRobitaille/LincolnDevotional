# Lincoln Daily Devotional

## Deploying

**Pushing to `master` deploys straight to production.** `.github/workflows/deploy.yml`
FTPS-uploads the repo root to the live cPanel host on every push to `master`. The home
page stamp uses today's date in Central time. `.github/workflows/refresh-home.yml` runs
at 05:37, 06:37, and 15:17 UTC and uploads only `index.html` and `sitemap.xml` for the
Central-time reading. During standard time (CST), those slots are 11:37 PM the
previous evening, 12:37 AM, and a 9:17 AM mid-morning backup. During daylight time
(CDT), they are 12:37 AM, 1:37 AM, and 10:17 AM. It does not commit the rendered page.
There is no staging step and no manual gate. Work on a branch; merge only when the change is ready to
be live. `master` is the default branch. Pull requests targeting it run validation
without uploading. See [README.md](README.md#deployment-and-default-branch) for updating
an existing clone after the branch rename.

## Local dev server

```bash
python3 -m http.server 3000 --bind 0.0.0.0
```

Port 3000, bound to `0.0.0.0` so the site is reachable from other devices on the LAN for
mobile QA. (`AGENTS.md` still documents port 8000 / localhost — this supersedes it.)

## Tests

The [validation workflow](.github/workflows/deploy.yml) defines the CI checks.
The [local validation commands](README.md#local-validation) run Python tests and
Chromium checks from the repository root without API keys. Review changes to
layout and copy in the browser at the sizes they affect.

## API keys

Two scripts need secrets from `.env`:

- `tools/fetch_esv.py` → `ESV_API_KEY` (present)
- `tools/tag_entries_openai.py` → `OPENAI_API_KEY` (**not** in `.env`; supply it before running)

## Data files

The generated caches under `data/` are committed on purpose — `esv_cache.json` and
`entry_topics_cache.json` are checked in alongside the hand-maintained `entries.json`.
Regenerating them produces real diffs that belong in the commit; don't gitignore them or
discard the churn.

## Indentation

Mixed across the front-end, by file rather than by convention: `script.js` and
`permalink.js` use 4 spaces; `theme.js`, `explore.js`, and `static-entry-nav.js` use 2.
Match the file you're editing. Python in `tools/` is 4-space PEP 8 throughout.
