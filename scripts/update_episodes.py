#!/usr/bin/env python3
"""Add new podcast episodes to index.html.

Reads the show's RSS feed (Spotify for Creators) and Apple's lookup API,
then updates the RAW episode list in index.html:
  - adds any episode in the feed that isn't on the site yet (newest first)
  - fills in Apple episode IDs that were missing (Apple often lists an
    episode a few hours or days after Spotify)

Quotes and guests for new episodes are left blank; add them by hand.
Run with no arguments. Use --rss FILE / --apple FILE to test offline.
"""
import json, re, sys, urllib.request, datetime, email.utils, html, unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

RSS_URL = "https://anchor.fm/s/f8078cf0/podcast/rss"
APPLE_URL = "https://itunes.apple.com/lookup?id=1753998154&entity=podcastEpisode&limit=200"
SLUG_PREFIX = "Revelations-of-Divine-Love-"
PAGE = Path(__file__).resolve().parent.parent / "index.html"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "uncle-colby-site-updater"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")


def norm(t):
    t = unicodedata.normalize("NFKD", html.unescape(t)).lower()
    return re.sub(r"[^a-z0-9]+", "", t)


def parse_title(title):
    """Return (episode, chapter, title, guest) from a feed title."""
    title = html.unescape(title).strip()
    m = re.match(r"Revelations of Divine Love\s+Ep\.?\s*(\d+)\s*-\s*Chapters?\s*([\d\s&and,]+?)\s*\((.*)\)+\s*$", title, re.I)
    if m:
        ch = re.sub(r"\s*(?:&|and)\s*", " & ", m.group(2).strip())
        return m.group(1), ch, m.group(3).strip(), ""
    m = re.match(r"Revelations of Divine Love\s*-?\s*Bonus Episode\s*(?:with\s+(.+?))?\s*(?:\.{2,}|-|:)\s*(.+)$", title, re.I)
    if m:
        return "B", "·", m.group(2).strip(), (m.group(1) or "").strip()
    m = re.match(r"Revelations of Divine Love\s*-?\s*Bonus Episode with\s+(.+)$", title, re.I)
    if m:
        return "B", "·", "A Conversation with " + m.group(1).strip(), m.group(1).strip()
    m = re.match(r"Revelations of Divine Love\s*-?\s*Ep\.?\s*(\d+)\s*-?\s*(.*)$", title, re.I)
    if m:
        return m.group(1), "", m.group(2).strip(" -") or title, ""
    return "B", "·", re.sub(r"^Revelations of Divine Love\s*-?\s*", "", title, flags=re.I), ""


def clean(s):
    return s.replace("|", "/").replace("\n", " ").replace("`", "'").strip()


def main(argv):
    args = dict(zip(argv[::2], argv[1::2]))
    rss = Path(args["--rss"]).read_text() if "--rss" in args else fetch(RSS_URL)
    apple = json.loads(Path(args["--apple"]).read_text() if "--apple" in args else fetch(APPLE_URL))
    page = Path(args.get("--page", PAGE))

    apple_by_title, apple_eps = {}, []
    for r in apple.get("results", []):
        if r.get("wrapperType") == "podcastEpisode":
            apple_by_title[norm(r["trackName"])] = str(r["trackId"])
            apple_eps.append(r)

    items = []
    for it in ET.fromstring(rss).iter("item"):
        title = it.findtext("title") or ""
        link = it.findtext("link") or ""
        slug = link.rstrip("/").rsplit("/", 1)[-1]
        if slug.startswith(SLUG_PREFIX):
            slug = slug[len(SLUG_PREFIX):]
        when = email.utils.parsedate_to_datetime(it.findtext("pubDate"))
        date = when.astimezone(datetime.timezone.utc).date().isoformat()
        aid = apple_by_title.get(norm(title), "")
        if not aid:  # fall back to matching the release time
            for r in apple_eps:
                rd = datetime.datetime.fromisoformat(r["releaseDate"].replace("Z", "+00:00"))
                if abs((rd - when).total_seconds()) < 3600:
                    aid = str(r["trackId"]); break
        items.append((title, slug, date, aid))

    src = page.read_text()
    m = re.search(r"const RAW=`(.*?)`", src, re.S)
    lines = m.group(1).split("\n")
    by_slug = {l.split("|")[5]: i for i, l in enumerate(lines)}

    added, filled = [], []
    for title, slug, date, aid in items:
        if not slug:
            continue
        if slug in by_slug:
            i = by_slug[slug]; f = lines[i].split("|")
            if not f[4] and aid:
                f[4] = aid; lines[i] = "|".join(f); filled.append(f[2])
            continue
        n, ch, t, g = parse_title(title)
        new = "|".join([n, ch, clean(t), date, aid, slug, clean(g), ""])
        added.append((date, new, t))

    if not added and not filled:
        print("No changes: site is up to date.")
        return 0

    added.sort(reverse=True)
    lines = [a[1] for a in added] + lines
    # keep the list newest first
    lines.sort(key=lambda l: l.split("|")[3], reverse=True)
    src = src[:m.start(1)] + "\n".join(lines) + src[m.end(1):]
    page.write_text(src)
    for _, _, t in added:
        print("Added:", t)
    for t in filled:
        print("Filled Apple link:", t)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
