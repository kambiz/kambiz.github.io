#!/usr/bin/env python3
"""
Append new ListenBrainz listens to the /music export.

Reads kambizkamrani_lastfm.csv (newest first, 4 columns, no header), asks the
ListenBrainz API for everything listened to since its newest row, and adds
the new plays in the same shape. Plays that reached ListenBrainz late, with
a time inside the last two days the CSV already covers, are slotted into
place too. Existing rows are never rewritten or dropped.

This replaced the Last.fm version (tools/refresh_lastfm.py) in Dec 2026,
when Last.fm began requiring a Pro subscription for API reads. ListenBrainz
reads are free; the user's own token is sent when available because
ListenBrainz's bot protection challenges unauthenticated datacenter IPs.

ListenBrainz may hold the same play twice (submitted directly by a
scrobbler and again by its Last.fm importer). Exact duplicates — same
timestamp, artist and track — are collapsed to one, preferring the
importer's album name so new rows match the CSV's historical naming.

Usage:
    export LISTENBRAINZ_TOKEN=...   # optional but recommended: https://listenbrainz.org/settings/
    python3 tools/refresh_listenbrainz.py   # LASTFM_TZ defaults to UTC

The export's timestamps carry no timezone, while the API reports UTC. So
each run first re-fetches the last couple of days the CSV already holds and
checks that converting them with LASTFM_TZ reproduces those rows exactly.
If it does not, the script writes nothing and exits non-zero, naming the
offset it did find, rather than appending plays on a different clock.

Exit status: 0 on success (whether or not anything was added), 1 on failure.
Prints `added=<n>` as its last line.
"""

import argparse
import collections
import csv
import datetime as dt
import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

# Overridable so the script can be exercised against a local stand-in; nothing
# but a test should ever set it.
API_ROOT = os.environ.get('LISTENBRAINZ_API_ROOT', 'https://api.listenbrainz.org/1/')
DEFAULT_CSV = 'kambizkamrani_lastfm.csv'
DEFAULT_USER = 'kambiz'

MIN_INTERVAL = 1.0            # ListenBrainz asks for at most 1 request/second
PAGE_SIZE = 1000              # the API maximum for user listens
OVERLAP = dt.timedelta(days=2)
MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
          'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def parse_ts(s):
    """'20 Sep 2026, 23:49' -> naive datetime (the export has no zone)."""
    return dt.datetime.strptime(s.strip(), '%d %b %Y, %H:%M')


def format_ts(d):
    # Spelled out rather than strftime('%b'), which follows the locale.
    return f'{d.day:02d} {MONTHS[d.month - 1]} {d.year}, {d.hour:02d}:{d.minute:02d}'


def api_get(path, token, timeout=30):
    # Retry transient/bot-check failures longer, and if authenticated
    # requests keep failing, fall back to unauthenticated (reads are public).
    for attempt in range(8):
        use_token = token if attempt < 4 else None
        headers = {
            'User-Agent': 'kambiz.github.io-scrobble-refresh/1.0 (+https://kambiz.github.io)',
            'Accept': 'application/json',
        }
        if use_token:
            headers['Authorization'] = f'Token {use_token}'
        req = urllib.request.Request(API_ROOT + path, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as exc:
            if attempt < 7 and exc.code in (401, 403, 429, 500, 502, 503, 504):
                time.sleep(min(60, 5 * 2 ** attempt)); continue
            sys.exit(f'HTTP {exc.code} from ListenBrainz for {path}: {exc.reason}')
        except (urllib.error.URLError, TimeoutError):
            if attempt < 7:
                time.sleep(min(60, 5 * 2 ** attempt)); continue
            raise
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            if attempt < 7:
                time.sleep(min(60, 5 * 2 ** attempt)); continue
            sys.exit('ListenBrainz returned a non-JSON response (bot check?).')
    raise RuntimeError('unreachable')

def fetch_listens(user, token, since_uts):
    """Every listen at or after since_uts, as (uts, artist, album, track).

    Exact duplicates (same second, artist, track) submitted by two clients
    are collapsed, preferring the Last.fm importer's album name.
    """
    by_key = {}
    max_ts = None
    while True:
        tick = time.time()
        params = {'min_ts': str(since_uts), 'count': str(PAGE_SIZE)}
        if max_ts is not None:
            params['max_ts'] = str(max_ts)
        payload = api_get(f'user/{urllib.parse.quote(user)}/listens?'
                          + urllib.parse.urlencode(params), token)
        listens = payload.get('payload', {}).get('listens', [])
        if not listens:
            break
        for item in listens:
            uts = int(item['listened_at'])
            meta = item.get('track_metadata', {})
            artist = meta.get('artist_name', '')
            album = meta.get('release_name', '') or ''
            track = meta.get('track_name', '')
            client = (meta.get('additional_info', {})
                      .get('submission_client', '') or '')
            key = (uts, artist, track)
            prev = by_key.get(key)
            if prev is None:
                by_key[key] = (uts, artist, album, track, client)
            elif 'lastfm importer' in client.lower() and \
                    'lastfm importer' not in prev[4].lower():
                by_key[key] = (uts, artist, album, track, client)
        oldest = min(int(i['listened_at']) for i in listens)
        if len(listens) < PAGE_SIZE or oldest <= since_uts:
            break
        max_ts = oldest
        elapsed = time.time() - tick
        if elapsed < MIN_INTERVAL:
            time.sleep(MIN_INTERVAL - elapsed)
    return [(u, a, al, n) for u, a, al, n, _ in by_key.values()]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--csv', default=DEFAULT_CSV)
    ap.add_argument('--user', default=os.environ.get('LISTENBRAINZ_USER') or DEFAULT_USER)
    ap.add_argument('--tz', default=os.environ.get('LASTFM_TZ') or 'UTC',
                    help='IANA zone the export is written in (default: UTC)')
    args = ap.parse_args()

    token = os.environ.get('LISTENBRAINZ_TOKEN', '').strip()
    tz = ZoneInfo(args.tz)

    with open(args.csv, encoding='utf-8-sig', newline='') as fh:
        text = fh.read()
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        sys.exit(f'{args.csv} is empty; there is nothing to anchor a refresh on.')
    newest = parse_ts(rows[0][3])
    window_start = newest - OVERLAP

    # The CSV's own tail of the overlap window, keyed on what survives a
    # round trip through the API. Album is left out: sources name it
    # differently (e.g. "Blackoak - Single" vs "Blackoak").
    have = collections.Counter()
    for r in rows:
        t = parse_ts(r[3])
        if t < window_start:
            break
        have[(r[0], r[2], t)] += 1

    # Ask from well before the window: until the zone is confirmed, the
    # window's start in UTC is only known to within a day.
    since = int(window_start.replace(tzinfo=dt.timezone.utc).timestamp()) - 86400
    fetched = fetch_listens(args.user, token, since)
    print(f'{len(fetched):,} listens fetched since '
          f'{dt.datetime.fromtimestamp(since, dt.timezone.utc):%Y-%m-%d %H:%M} UTC')

    def local(uts):
        # Floored to the minute: the export has no seconds.
        return dt.datetime.fromtimestamp(uts, tz).replace(tzinfo=None, second=0)

    # 1. Confirm the zone: the overlap must reproduce the CSV's recent rows.
    got = collections.Counter((a, n, local(u)) for u, a, _, n in fetched
                              if window_start <= local(u) <= newest)
    matched = sum((have & got).values())
    need = sum(have.values())
    print(f'overlap check ({args.tz}): {matched}/{need} recent CSV rows reproduced')
    if matched < max(1, round(0.9 * need)):
        # Say which offset would have lined up, if any.
        keys = {(a, n): t for (a, n, t) in have}
        offsets = collections.Counter()
        for u, a, _, n in fetched:
            if (a, n) in keys:
                utc = dt.datetime.fromtimestamp(u, dt.timezone.utc).replace(tzinfo=None, second=0)
                offsets[keys[(a, n)] - utc] += 1
        hint = ''
        if offsets:
            off, _ = offsets.most_common(1)[0]
            hours = off.total_seconds() / 3600
            zone = 'UTC' if hours == 0 else 'the IANA zone for that (e.g. America/Los_Angeles)'
            hint = (f' The CSV looks like UTC{hours:+g} around {newest:%Y-%m-%d}; '
                    f'set LASTFM_TZ to {zone}.')
        print(f'Refusing to write: {args.tz} does not reproduce the export\'s '
              f'recent timestamps.{hint}', file=sys.stderr)
        sys.exit(1)

    # 2. What the CSV doesn't hold yet: everything after its newest row, plus
    #    plays inside the overlap that reached ListenBrainz late (an offline
    #    phone submits its backlog when it reconnects) or share the newest
    #    minute.
    missing = collections.Counter((a, n, local(u)) for u, a, _, n in fetched
                                  if local(u) >= window_start) - have
    fresh = []
    for u, a, al, n in sorted(fetched, key=lambda s: s[0], reverse=True):
        key = (a, n, local(u))
        if missing[key] > 0:
            missing[key] -= 1
            fresh.append([a, al, n, format_ts(key[2])])
    if not fresh:
        print('No new listens.')
        print('added=0')
        return

    # Merge into the overlap rows, newest first. At equal minutes the existing
    # row stays first. Everything older than the overlap is carried over as
    # text, untouched. The file's own line terminator is preserved (the
    # Dec 2026 manual upload rewrote it with CRLF).
    terminator = '\r\n' if '\r\n' in text[:4096] else '\n'
    def serialize(rs):
        buf = io.StringIO()
        csv.writer(buf, lineterminator=terminator).writerows(rs)
        return buf.getvalue()
    k = sum(have.values())
    head = serialize(rows[:k])
    if not text.startswith(head):
        sys.exit('The CSV does not round-trip through the csv module; refusing to '
                 'rewrite its head. Re-save it as plain RFC 4180 with \\n line endings.')
    merged = sorted([(parse_ts(r[3]), 0, i, r) for i, r in enumerate(rows[:k])] +
                    [(parse_ts(r[3]), 1, i, r) for i, r in enumerate(fresh)],
                    key=lambda x: (x[0], -x[1], -x[2]), reverse=True)
    tmp = args.csv + '.tmp'
    with open(tmp, 'w', encoding='utf-8-sig', newline='') as fh:
        fh.write(serialize([m[3] for m in merged]) + text[len(head):])
    os.replace(tmp, args.csv)     # atomic: an interrupted run never truncates the file

    late = sum(1 for r in fresh if parse_ts(r[3]) <= newest)
    print(f'Added {len(fresh):,} listens, {fresh[-1][3]} to {fresh[0][3]} ({args.tz})'
          + (f', {late} of them inside the previous export\'s range.' if late else '.'))
    print(f'added={len(fresh)}')


if __name__ == '__main__':
    main()
