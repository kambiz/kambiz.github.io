# CLAUDE.md

Guidance for Claude Code sessions working in this repository.

## What this is

Kambiz Kamrani's personal site, served by GitHub Pages at https://kambiz.github.io
from `master`. Jekyll builds it, but every page is `layout: null`, so it's
self-contained: its own `<style>` and scripts, no shared stylesheet. The only
shared pieces are the nav and footer includes (see Shared conventions) and
`_layouts/post.html`, which blog posts get by default. Merging to `master` deploys. The "Site check" workflow
(`.github/workflows/site-check.yml`) builds the site and loads every page in
Chromium on each PR and push to `master`; run
`.github/scripts/check-site.mjs` locally against a served `_site` for the
same check.

| Page | File | Notes |
|---|---|---|
| `/` | `index.html` | Bio, theme-matched portrait (`assets/img/portrait-{light,dark}.webp`) |
| `/cv/` | `cv/index.html` | Static text lists (no charts or cards, by the user's choice), and a download link for the PDF |
| `/cv/Kambiz-Kamrani-CV.pdf` | `cv/Kambiz-Kamrani-CV.pdf` | Plain print-style CV, built from `tools/cv-pdf/` (see below) |
| `/blog/` | `blog/index.html` | Post list via Liquid. Hidden while `_posts/` is empty (see below) |
| `/blog/<year>/<slug>/` | `_posts/*.md` | Rendered through `_layouts/post.html` |
| `/exercise/` | `exercise.html` | Peloton dashboard from `kambizkamrani_workouts.csv` |
| `/music/` | `music.html` | Last.fm dashboard from `kambizkamrani_lastfm.csv` (via `lastfm_summary.json`, see Data and caching) |

`README.md` covers refreshing the two datasets and `tools/fetch_lastfm_tags.py`.

Both dashboards are deliberately short (the user asked for less clutter):
a few stat figures, about five charts and one-line captions, with no essays.
Don't add charts or commentary unless asked. Some fields `processData()`
computes are no longer drawn. `404.html`, `sitemap.xml` and `robots.txt` are
at the root; add new top-level pages to the sitemap.

## Build and preview

```sh
bundle exec ruby -e "require 'jekyll'; Jekyll::Commands::Build.process({})"
cd _site && python3 -m http.server 8123   # then open http://127.0.0.1:8123/
```

(`bundle exec jekyll build` may fail with a missing binstub; the line above
drives the same build through Ruby.) Serve `_site`, not the repo root. The
dashboards fetch their CSVs by absolute path and depend on Jekyll's
permalinks.

A successful build proves little here: see the Liquid guard below. Load the
pages in a browser (Playwright + the preinstalled Chromium works) and check
for page errors before merging anything that touches a script.

## The Liquid guard — read before editing any inline script

Jekyll runs Liquid over every page with front matter, including inline
JavaScript. Two adjacent braces in dense object literals (`scales:{{x:1}}`)
are read as a Liquid expression and silently rendered to nothing. The build
passes, the deploy succeeds, and the dashboard renders blank.

So the main script in `exercise.html` and `music.html` sits
inside a `{% raw %}` … `{% endraw %}` guard:

- Put new JS **inside** the guard.
- Never write the literal closing tag inside it, even in a comment; that
  closes the guard early and fails the build ("Unknown tag 'endraw'").
- No Liquid works inside. If a script needs a Jekyll value, put it in a data
  attribute outside the guard and read it from the DOM.
- To confirm a change survived, diff the guarded script in the source
  against `_site/…/index.html`; only blank lines should differ.

## Shared conventions

The nav and footer are shared includes. Everything else in this section is
still copied into every page, so keep those copies in sync.

- **Nav:** one list in `_data/nav.yml` (Home · CV · Blog · Exercise · Music),
  rendered by `_includes/nav.html`. Each page passes its own title, e.g.
  `{% include nav.html current="CV" %}`, and that entry becomes
  `<span class="current">` instead of a link. Add, rename or reorder pages in
  the YAML only.
- **Footer:** `_includes/footer.html`, a horizontal social row (GitHub,
  LinkedIn, ORCID, Google Scholar) above "Kambiz Kamrani ·
  kambiz.github.io". It takes an optional one-line note shown above the row:
  `note="…"` for static text, or `slot=true` to reserve an empty
  `.footer-note` that JS fills in.
- **Nav and footer on the dashboards:** `/exercise` and `/music` build their
  header and footer in JS inside the Liquid guard, where includes can't run.
  So each page renders the includes into `<template id="site-nav">` and
  `<template id="site-footer">` just above `#app`. The JS then inserts them
  with `siteNav()` and `siteFooter(note)`: a string fills the note slot, and
  `''` removes it. Change the markup in `_includes/`, not in the JS.
  The per-page CSS for `.nav-link`, `.footer` and `.footer-note` still lives
  in each page's `<style>`.
- **Blog visibility:** while `_posts/` is empty the blog hides itself. The
  Blog nav entry (`needs_posts: true` in `_data/nav.yml`) and the home page's
  "I also write here" clause are left out, and `/blog/` carries `noindex`.
  The first post brings all three back, with no other edits needed.
  `_layouts/post.html` copies the theme tokens and toggle like every other
  page, so keep it in sync with them.
- **Theme tokens:** colours are CSS custom properties (`--bg`, `--fg`,
  `--muted`, `--faint`, `--border*`, `--accent`, …), defined on `:root`,
  redefined under `@media (prefers-color-scheme: dark)` guarded by
  `:not([data-theme="light"])`, and again under `:root[data-theme="dark"]`.
  Don't hard-code colours in page CSS.
- **Theme toggle:** a tiny script in `<head>` sets `data-theme` on `<html>`
  from `localStorage.theme` (else the system preference) before paint. The
  button's click handler lives in its own `<script>` right after the button,
  deliberately independent of Chart.js, and dispatches a `themechange`
  event that the chart code listens for.
- **Icons:** every page links `favicon.ico`, `favicon.svg` and
  `apple-touch-icon.png` in `<head>`.

## Dark mode for charts (`exercise.html`, `music.html`)

- Charts are always **built from the light design**: `C = PALETTE.light`, and
  `Chart.defaults.color` / `borderColor` stay on light values. Chart.js copies
  those defaults into each chart's scale options at build time, so letting
  them follow the theme double-darkens charts built on a dark page load.
- A `themeTracker` plugin (`afterInit`) captures each chart's colours by config
  path and maps them with `toDark()`. Neutral greys have their lightness
  carried from the light page's range onto the dark page's, which keeps
  contrast and rank. Saturated colours pass through, and the accent `#c0392b`
  maps to `#e0574a`. On `themechange`, `applyChartTheme()` re-maps every
  registered chart and calls `update('none')`.
- Colours painted at draw time by custom plugins go through `ink(color)`.
- Non-Chart.js visuals (the calendars) read the theme when
  drawn and are redrawn on `themechange`.
- Test all four states when changing any of this: light load, dark load,
  toggled to dark, toggled back. Dark-on-load and toggled-dark must match.

## Data and caching

- `/music` draws `lastfm_summary.json` and never reads the CSV. All its
  number-crunching and the genre taxonomy are in
  `tools/build_music_summary.mjs`. After changing that script, the CSV or the
  tags, run it and commit the summary (the site check runs it with `--check`).
  The daily refresh rebuilds it.
- The Exercise dashboard caches processed data in `localStorage` under a versioned key
  (`CACHE_KEY` near the top of its script, e.g. `peloton_cache_v16`), invalidated automatically by the file's
  `Last-Modified`, which is checked before the CSV is read. Both pages start
  their download from a small script in `<head>`. Bump the version **only** when the processed
  data's shape changes, not for styling or chart changes, since a bump makes
  every visitor re-parse the CSV.
- The listening data refreshes itself. `.github/workflows/refresh-lastfm.yml`
  ("Refresh listening data") runs daily at 09:17 UTC. It runs
  `tools/refresh_listenbrainz.py`, which adds new listens to the CSV (including
  late arrivals within its last two days), mirrors them to Libre.fm, fetches
  tags for new artists, rebuilds the summary and commits to `master` as
  `github-actions[bot]`. Pull before editing any of those files.
  - It reads with the `LISTENBRAINZ_TOKEN` secret. The Libre.fm and tag steps
    are best-effort; Last.fm API reads now need Pro, so tags may not update.
    `tools/refresh_lastfm.py` is the retired Last.fm version.
  - Outside services get the site address as the contact in `User-Agent`,
    never an email address.
  - The export's timestamps have no zone. `LASTFM_TZ` (a repository variable,
    default `UTC`) says which zone they're in. Every run checks that setting
    against the CSV's last two days, and refuses to write anything if it
    doesn't match.
  - The Peloton CSV is still refreshed by hand.
- Chart.js is vendored at `assets/js/chart-4.4.0.umd.js`; don't switch back to
  a CDN (a failed CDN load blanks both dashboards).

## The downloadable CV (PDF)

`/cv/` links a PDF in a conventional single-column physician-CV layout: no
charts, cards or colour, real text, standard section headings, clickable
publication links, bookmarks and a tagged structure. Jekyll can't make PDFs,
so it is a **committed build artifact**, made from a separate print layout.

- **Content lives in two places.** `cv/index.html` is the web page;
  `tools/cv-pdf/cv.html` is the print layout (Jekyll skips that folder). When
  the CV's content changes, edit **both**, then rebuild and commit the PDF.
 
- **Rebuild:** build the site, serve `_site`, then
  `node tools/cv-pdf/build.mjs` (it takes the site URL, default
  `http://127.0.0.1:8123`; Playwright + Chromium as for the site check). It
  rewrites `cv/Kambiz-Kamrani-CV.pdf` and `tools/cv-pdf/source.sha256`.
  Commit both. It needs the Liberation Serif font and says so if it's missing.
- **The site check enforces it.** It fails if the link or PDF is missing, or if
  `source.sha256` no longer matches a fingerprint of the page's text and link
  targets (`tools/cv-pdf/source-hash.mjs`). Styling-only edits don't trigger
  it; nav and footer are left out of the fingerprint.
- **The PDF deliberately differs from the page in one way:** its publications
  are a bulleted list, not a numbered one. (Neither lists hospital privileges
  or call coverage: the user asked for them removed from both.) Medical licensure (Arizona #57305,
  California #199343 "Physician and Surgeon C") and the certifications (ABS,
  ATLS valid July 2024 – July 2028, AHA BLS valid November 2025 –
  November 2027) are on both, and the user confirmed the licences are theirs and
  active. Licence and certification dates change on renewal: update both
  files, rebuild the PDF, and ask the user for the new cards.
- **Operative Experience** (both files) summarises the surgeon's operating-room
  case log, Jan 11 2025 – Aug 15 2026: aggregate counts only, never case
  numbers or anything patient-level. The spreadsheet and the Procedure Report
  PDF it came from are not in the repo. The report (Nov 2023 – Nov 2025,
  procedure-level ICD-10-PCS counts, a different window and unit) is not merged
  in, because the two overlap. Yearly averages (counts ÷ 1.59 years) are given in the section's intro sentence only, not per row. Open cases are grouped so none is counted twice: abscess drainage is one "surgical debridement" line, all colectomies one line. Refresh
  both files and the PDF from a new log; ask the user for it.
- **Contact details are deliberately absent** (email, phone, address): none is
  on the site, and the PDF is public. Add them only if the user asks.
- **Never commit a DEA registration number.** Everything committed here is
  published, and a DEA number can be misused to forge prescriptions. If the
  user wants it on a CV, produce that version outside the repo and hand it to
  them directly. The page and PDF say only "DEA Registration: Active, number
  available on request" (the user's choice). References are deliberately unnamed: the page and PDF say
  "Available upon request".
- Keep the section headings' letter-spacing at `.08em` or less. Wider tracking
  makes some text extractors read "EDUCATION" as "E D U C AT I O N", which
  breaks résumé parsers.

## Config notes

- `_config.yml` has no theme and no Minima config. Its only `defaults` entry
  gives posts `layout: post` and the permalink `/blog/:year/:title/`.
- `tools/cv-pdf/` is under `exclude`: it holds the CV's print layout, which
  must not be published as a page.
- GitHub Pages renders Markdown files even without front matter, so any `.md`
  that shouldn't be public must be listed under `exclude` (as `README.md` and
  this file are).
- `CNAME` is empty; the site is served from the default `github.io` domain.
