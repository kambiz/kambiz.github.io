# kambiz.github.io

This is a repository to host my homepage, https://kambiz.github.io/

## Downloadable CV

`/cv/` links a plain, print-style PDF of the CV (`cv/Kambiz-Kamrani-CV.pdf`). It's built from
`tools/cv-pdf/cv.html`, a separate single-column layout with the same content as the web page.
After changing the CV, update both files and rebuild the PDF:

```sh
bundle exec ruby -e "require 'jekyll'; Jekyll::Commands::Build.process({})"
(cd _site && python3 -m http.server 8123 &)
node tools/cv-pdf/build.mjs        # needs Playwright + Chromium and the Liberation Serif font
```

Commit the PDF and `tools/cv-pdf/source.sha256` together. The site check fails if the PDF is
missing or doesn't match the page.

## Writing a blog post

Add a Markdown file to `_posts/` named `YYYY-MM-DD-slug.md`:

```markdown
---
title: "The post's title"
description: "Optional. One sentence for search results and link previews."
---
The first paragraph doubles as the preview text when there's no description.
```

It's published at `/blog/<year>/<slug>/` in the site's own style, with dark mode
and link previews, and listed on `/blog/`. While `_posts/` is empty the blog
hides itself: no Blog link in the nav, no mention on the home page, and `/blog/`
is marked `noindex`. The first post brings all of that back.

## Data pages

Two pages draw data kept at the repo root. `/exercise` fetches its CSV and
processes it in the browser, so refreshing it is just replacing the file. It
caches the result in `localStorage`, keyed on the file's `Last-Modified`.
`/music` draws a summary built ahead of time from its CSV (see below).

| Page | Data file | Source |
|---|---|---|
| [`/exercise`](https://kambiz.github.io/exercise/) | `kambizkamrani_workouts.csv` | Peloton profile export |
| [`/music`](https://kambiz.github.io/music/) | `kambizkamrani_lastfm.csv` → `lastfm_summary.json` | Last.fm export, extended from ListenBrainz |

### Refreshing the music data

This happens automatically. The **Refresh listening data** workflow
(`.github/workflows/refresh-lastfm.yml`) runs daily at 09:17 UTC:

1. `tools/refresh_listenbrainz.py` adds everything listened to since the CSV's
   newest row. Plays that arrived late (from an offline phone, say) are slotted
   in if they fall within the last two days the CSV covers. Existing rows are
   never rewritten or dropped.
2. `tools/submit_librefm.py` mirrors new listens to Libre.fm.
3. `tools/fetch_lastfm_tags.py` fetches genre tags for new artists.
4. `tools/build_music_summary.mjs` rebuilds `lastfm_summary.json`.
5. The changes are committed to `master`, which redeploys the site.

Steps 2 and 3 are best-effort: a failure there doesn't block the commit. To run
it on demand, use *Actions → Refresh listening data → Run workflow*.

Settings, under *Settings → Secrets and variables → Actions*:

- **Secret** `LISTENBRAINZ_TOKEN`: authenticates the reads. ListenBrainz's bot
  protection otherwise challenges requests from datacenters.
- **Secrets** `LIBREFM_API_KEY`, `LIBREFM_SECRET`, `LIBREFM_SESSION`: for the
  Libre.fm mirror.
- **Secret** `LASTFM_API_KEY`: for artist tags. Last.fm now requires a Pro
  subscription for API reads, so this step may fail.
- **Variable** `LASTFM_TZ` (optional): the IANA zone the CSV's times are in,
  default `UTC`. The export carries no zone, so every run re-fetches the last
  two days the CSV holds and writes nothing if they don't match.

Locally: `LISTENBRAINZ_TOKEN=... python3 tools/refresh_listenbrainz.py`, then
`node tools/build_music_summary.mjs`.

A full re-export still works too. Replace the file, rebuild the summary and
commit both. The expected shape is four columns, no header, newest first:

```
artist,album,track,"20 Sep 2026, 23:49"
```

### Genre labels (optional)

`/music` doesn't read the CSV itself: it draws `lastfm_summary.json`, which
the daily job rebuilds. After editing the CSV, the tags or the script by hand,
run `node tools/build_music_summary.mjs` and commit the result. The site check
fails if the summary is out of date.

The scrobble export has no genre column — Last.fm attaches genre to the
*artist*, as community tags. `/music` therefore resolves each artist to a single
genre in this order:

1. A hand-curated list inside `tools/build_music_summary.mjs` (~220 artists, about 55% of plays).
   It deliberately overrides the crowd, which is unreliable exactly where it
   matters: short artist names collide, and non-Western music gets flattened
   into "world".
2. `lastfm_artist_tags.json`, if present — top tags from the Last.fm API, mapped
   through the taxonomy in the same script and resolved to the highest-weighted tag
   that maps to anything.
3. `Unclassified`, stated plainly rather than guessed at.

That JSON is optional; without it the genre charts still work, on the curated
list alone, and the page reports its own coverage. To generate it:

```sh
export LASTFM_API_KEY=...        # free: https://www.last.fm/api/account/create
python3 tools/fetch_lastfm_tags.py
```

The run is rate-limited, resumable and incremental — it only fetches artists it
does not already have, so re-running after a new export is cheap. It stores raw
tags rather than genres, so the taxonomy can be changed there without
re-fetching anything. Commit the JSON next to the CSV.

The API key is read from the environment and is never written to the file. Only
the `api_key` is needed; `artist.getTopTags` is a read method, so the account's
shared secret is not used.
