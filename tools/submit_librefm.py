#!/usr/bin/env python3
"""
Submit new ListenBrainz listens to Libre.fm.

Libre.fm is kept as a third listening archive. FastScrobbler no longer
offers a Libre.fm destination, so this script mirrors new plays there:
it asks Libre.fm for its newest scrobble, fetches ListenBrainz listens
after that moment, and submits the ones Libre.fm is missing. Exact
duplicates in ListenBrainz (same second, artist, track submitted by two
clients) are collapsed first. Running it when Libre.fm is already
current submits nothing, so it is safe to run daily and safe to re-run.

Usage:
    export LISTENBRAINZ_TOKEN=...     # https://listenbrainz.org/settings/
    export LIBREFM_API_KEY=...        # https://libre.fm/api
    export LIBREFM_SECRET=...
    export LIBREFM_SESSION=...        # session key from auth.getMobileSession
    python3 tools/submit_librefm.py   # --dry-run lists without submitting

Exit status: 0 on success (whether or not anything was submitted),
1 on failure. Prints `submitted=<n>` as its last line.
"""

import argparse
import datetime as dt
import hashlib
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

LB_API = 'https://api.listenbrainz.org/1/'
LF_API = 'https://libre.fm/2.0/'
LB_USER = os.environ.get('LISTENBRAINZ_USER') or 'kambiz'
LF_USER = os.environ.get('LIBREFM_USER') or 'kambiz'
UA = 'kambiz.github.io-scrobble-refresh/1.0 (+https://kambiz.github.io)'


def http_json(url, data=None, headers=None, timeout=60):
    req = urllib.request.Request(url, data=data,
                                 headers={'User-Agent': UA, **(headers or {})})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(5 * 2 ** attempt)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError,
                http.client.HTTPException):
            # Libre.fm is slow and sometimes drops connections outright.
            if attempt < 4:
                time.sleep(5 * 2 ** attempt)
                continue
            raise
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            if attempt < 4:
                time.sleep(5 * 2 ** attempt)
                continue
            raise RuntimeError(f'non-JSON response from {url.split("?")[0]}')
    raise RuntimeError('unreachable')


def librefm_latest_uts(api_key):
    """Timestamp of Libre.fm's newest scrobble, or 0 if none.

    Libre.fm's bot protection rejects some datacenter IPs outright
    (403), so a failed read returns None and the caller falls back to
    the mirrored-until state file.
    """
    qs = urllib.parse.urlencode({
        'method': 'user.getrecenttracks', 'user': LF_USER,
        'api_key': api_key, 'limit': '1', 'format': 'json'})
    try:
        payload = http_json(LF_API + '?' + qs)
    except Exception:
        return None
    tracks = payload.get('recenttracks', {}).get('track', [])
    if isinstance(tracks, dict):
        tracks = [tracks]
    for t in tracks:
        if 'date' in t:
            return int(t['date']['uts'])
    return 0


STATE_FILE = os.environ.get('LIBREFM_STATE') or 'librefm_mirrored_until.json'


def read_state():
    try:
        with open(STATE_FILE) as f:
            return int(json.load(f)['uts'])
    except Exception:
        return 0


def write_state(uts):
    with open(STATE_FILE, 'w') as f:
        json.dump({'uts': uts}, f)
        f.write('\n')


def fetch_lb_listens(token, since_uts):
    """ListenBrainz listens after since_uts as (uts, artist, album, track),
    exact duplicates collapsed (Last.fm importer's album name preferred)."""
    by_key = {}
    max_ts = None
    while True:
        params = {'min_ts': str(since_uts), 'count': '1000'}
        if max_ts is not None:
            params['max_ts'] = str(max_ts)
        url = LB_API + f'user/{LB_USER}/listens?' + urllib.parse.urlencode(params)
        headers = {'Accept': 'application/json'}
        if token:
            headers['Authorization'] = f'Token {token}'
        payload = http_json(url, headers=headers)
        listens = payload.get('payload', {}).get('listens', [])
        if not listens:
            break
        for item in listens:
            uts = int(item['listened_at'])
            if uts <= since_uts:
                continue
            meta = item.get('track_metadata', {})
            artist = meta.get('artist_name', '')
            album = meta.get('release_name', '') or ''
            track = meta.get('track_name', '')
            client = (meta.get('additional_info', {})
                      .get('submission_client', '') or '')
            key = (uts, artist, track)
            prev = by_key.get(key)
            if prev is None or ('lastfm importer' in client.lower()
                                and 'lastfm importer' not in prev[4].lower()):
                by_key[key] = (uts, artist, album, track, client)
        oldest = min(int(i['listened_at']) for i in listens)
        if len(listens) < 1000 or oldest <= since_uts:
            break
        max_ts = oldest
        time.sleep(1.05)
    return sorted((u, a, al, n) for u, a, al, n, _ in by_key.values())


def sign(params, secret):
    base = ''.join(f'{k}{params[k]}' for k in sorted(params))
    return hashlib.md5((base + secret).encode('utf-8')).hexdigest()


def scrobble_batch(batch, api_key, secret, session):
    """Submit up to 50 plays; returns the number Libre.fm accepted."""
    params = {'method': 'track.scrobble', 'api_key': api_key, 'sk': session}
    for i, (uts, artist, album, track) in enumerate(batch):
        params[f'artist[{i}]'] = artist
        params[f'track[{i}]'] = track
        params[f'timestamp[{i}]'] = str(uts)
        if album:
            params[f'album[{i}]'] = album
    params['api_sig'] = sign(params, secret)
    params['format'] = 'json'
    payload = http_json(LF_API, data=urllib.parse.urlencode(params).encode())
    if 'error' in payload:
        sys.exit(f"Libre.fm error {payload['error']}: {payload.get('message')}")
    accepted = payload.get('scrobbles', {}).get('@attr', {}).get('accepted', 0)
    return int(accepted)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dry-run', action='store_true',
                    help='list what would be submitted, submit nothing')
    args = ap.parse_args()

    lb_token = os.environ.get('LISTENBRAINZ_TOKEN', '').strip()
    api_key = os.environ.get('LIBREFM_API_KEY', '').strip()
    secret = os.environ.get('LIBREFM_SECRET', '').strip()
    session = os.environ.get('LIBREFM_SESSION', '').strip()
    if not api_key:
        sys.exit('LIBREFM_API_KEY is not set.')

    latest = librefm_latest_uts(api_key)
    state = read_state()
    if latest is None:
        latest = state
        print('Libre.fm read unavailable; using mirrored-until state.')
    latest = max(latest, state)
    print(f'Libre.fm newest scrobble: '
          f'{dt.datetime.fromtimestamp(latest, dt.timezone.utc):%Y-%m-%d %H:%M} UTC')
    plays = fetch_lb_listens(lb_token, latest)
    print(f'{len(plays):,} ListenBrainz listens after that')
    if not plays:
        print('Libre.fm is current.')
        print('submitted=0')
        return
    if args.dry_run:
        for uts, a, al, n in plays[:10]:
            print(f'  {dt.datetime.fromtimestamp(uts, dt.timezone.utc):%Y-%m-%d %H:%M} {a} - {n}')
        if len(plays) > 10:
            print(f'  ... and {len(plays) - 10:,} more')
        print('submitted=0')
        return
    if not secret or not session:
        sys.exit('LIBREFM_SECRET and LIBREFM_SESSION must be set to submit.')

    total = 0
    remaining = plays
    while remaining:
        batch, remaining = remaining[:50], remaining[50:]
        try:
            total += scrobble_batch(batch, api_key, secret, session)
        except Exception:
            # A dropped response leaves acceptance unknown: re-check what
            # Libre.fm now holds and drop anything already there.
            latest = librefm_latest_uts(api_key)
            if latest is None:
                raise
            remaining = [p for p in batch + remaining if p[0] > latest]
            if not remaining:
                break
            continue
        time.sleep(1.0)
    if plays:
        write_state(max(p[0] for p in plays))
    print(f'Submitted {total:,} plays to Libre.fm.')
    print(f'submitted={total}')


if __name__ == '__main__':
    main()
