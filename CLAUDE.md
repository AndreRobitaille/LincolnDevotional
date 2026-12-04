# Lincoln Daily Devotional

## Deploying

**Pushing to `master` deploys straight to production.** `.github/workflows/deploy.yml`
FTPS-uploads the repo root to the live cPanel host on every push to `master`. The home
page stamp uses today's date in Central time. `.github/workflows/refresh-home.yml` runs
at 05:05 and 06:05 UTC and uploads only `index.html` and `sitemap.xml` for the
Central-time reading. It does not commit the rendered page. There is no
staging step and no manual gate. Work on a branch; merge only when the change is ready to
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

Run the same checks as the deployment workflow from the project root so the tests can
import `tools.*` and resolve `tests/`:

```bash
python3 tools/audit_topics.py
python3 -m unittest tests.test_generate_entry_pages tests.test_tag_entries_openai tests.test_share_images tests.test_audit_topics tests.test_render_home_reading tests.test_refresh_home_reading
python3 tools/generate_share_images.py --check
```

The tests mock their network calls, so no API keys are needed. They cover page and
search generation, topic assignment and validation, sharing images, ESV limits, and
the nightly home reading.
The front-end has no automated tests. For UI changes, verify by hand: load a date, use
the date picker, toggle light/dark, and check the console for errors.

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
