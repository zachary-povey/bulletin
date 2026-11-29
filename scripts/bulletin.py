#!/usr/bin/env python3
"""Bulletin tooling: topic selection, validation and static site build.

  uv run scripts/bulletin.py topics [due|all|<id> ...]   # JSON list of topics to update
  uv run scripts/bulletin.py feeds <id> [--since YYYY-MM-DD]  # recent items from the topic's RSS feeds
  uv run scripts/bulletin.py check                       # validate topics/ and updates/
  uv run scripts/bulletin.py build [--out _site]         # render the static site
"""
import argparse
import datetime as dt
import html
import json
import re
import shutil
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TOPICS_DIR = ROOT / "topics"
UPDATES_DIR = ROOT / "updates"
SITE_DIR = ROOT / "site"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def read_doc(path):
    """Return (front matter dict, markdown body) for a file with YAML front matter."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        raise ValueError(f"{path.relative_to(ROOT)}: missing YAML front matter")
    try:
        _, fm, body = text.split("---", 2)
    except ValueError:
        raise ValueError(f"{path.relative_to(ROOT)}: unterminated front matter")
    meta = yaml.safe_load(fm) or {}
    if not isinstance(meta, dict):
        raise ValueError(f"{path.relative_to(ROOT)}: front matter must be a mapping")
    return meta, body.strip()


def load_topics():
    topics = []
    for path in sorted(TOPICS_DIR.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        meta, body = read_doc(path)
        if not meta.get("title"):
            raise ValueError(f"{path.relative_to(ROOT)}: front matter needs a 'title'")
        topics.append({
            "id": path.stem,
            "title": str(meta["title"]),
            "cadence_days": int(meta.get("cadence_days", 1)),
            "order": meta.get("order", 100),
            "enabled": bool(meta.get("enabled", True)),
            "feeds": [str(f) for f in (meta.get("feeds") or [])],
            "brief": body,
            "updates": load_updates(path.stem),
        })
    topics.sort(key=lambda t: (t["order"], t["title"]))
    return topics


def load_updates(topic_id):
    """Updates for a topic, newest first."""
    updates = []
    for path in sorted((UPDATES_DIR / topic_id).glob("*.md"), reverse=True):
        if not DATE_RE.match(path.stem):
            raise ValueError(f"{path.relative_to(ROOT)}: file name must be YYYY-MM-DD.md")
        meta, body = read_doc(path)
        if not body:
            raise ValueError(f"{path.relative_to(ROOT)}: empty update")
        updates.append({
            "date": dt.date.fromisoformat(path.stem),
            "headline": str(meta.get("headline", "")).strip(),
            "covers_from": str(meta.get("covers_from", "")).strip(),
            "body": body,
        })
    return updates


# ---------------------------------------------------------------- topics

def cmd_topics(args):
    topics = load_topics()
    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    by_id = {t["id"]: t for t in topics}
    sel = args.selection or ["due"]
    if sel == ["all"]:
        chosen = [t for t in topics if t["enabled"]]
    elif sel == ["due"]:
        chosen = [
            t for t in topics if t["enabled"] and (
                not t["updates"]
                or (today - t["updates"][0]["date"]).days >= t["cadence_days"])
        ]
    else:
        unknown = [s for s in sel if s not in by_id]
        if unknown:
            sys.exit(f"Unknown topic(s): {', '.join(unknown)}. Known: {', '.join(by_id)}")
        chosen = [by_id[s] for s in sel]
    out = []
    for t in chosen:
        # Previous update before today (a same-day rerun replaces today's file).
        prev = next((u for u in t["updates"] if u["date"] < today), None)
        out.append({
            "id": t["id"],
            "title": t["title"],
            "topic_file": f"topics/{t['id']}.md",
            "output_file": f"updates/{t['id']}/{today.isoformat()}.md",
            "previous_update": f"updates/{t['id']}/{prev['date'].isoformat()}.md" if prev else None,
            # Window to research: from the previous update, or three days back on first run.
            "covers_from": (prev["date"] if prev else today - dt.timedelta(days=3)).isoformat(),
            "date": today.isoformat(),
        })
    print(json.dumps(out, indent=2))


def cmd_check(_args):
    topics = load_topics()
    ids = {t["id"] for t in topics}
    problems = []
    for d in UPDATES_DIR.iterdir() if UPDATES_DIR.exists() else []:
        if d.is_dir() and d.name not in ids:
            problems.append(f"updates/{d.name}/ has no matching topics/{d.name}.md")
    for t in topics:
        for u in t["updates"]:
            where = f"updates/{t['id']}/{u['date']}.md"
            if not u["headline"]:
                problems.append(f"{where}: missing 'headline' in front matter")
            if "](http" not in u["body"]:
                problems.append(f"{where}: no source links found")
    if problems:
        sys.exit("\n".join(problems))
    print(f"OK: {len(topics)} topics, {sum(len(t['updates']) for t in topics)} updates")


# ----------------------------------------------------------------- feeds

FEED_UA = "bulletin-feed-reader/1.0 (personal RSS reader)"


def _text(el):
    """Plain text of an XML element, with any embedded HTML stripped."""
    if el is None:
        return ""
    raw = "".join(el.itertext())
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(raw)))).strip()


def _parse_date(value):
    from email.utils import parsedate_to_datetime
    value = (value or "").strip()
    if not value:
        return None
    try:
        d = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            d = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def fetch_feed(url, timeout=20):
    """Return a list of {title, link, summary, published} from an RSS or Atom feed."""
    import urllib.request
    import xml.etree.ElementTree as ET
    req = urllib.request.Request(url, headers={"User-Agent": FEED_UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        root = ET.fromstring(resp.read())
    for el in root.iter():  # drop XML namespaces so RSS, RDF and Atom look alike
        el.tag = el.tag.rsplit("}", 1)[-1]
    items = []
    for it in list(root.iter("item")) + list(root.iter("entry")):
        link = _text(it.find("link"))
        if not link:  # Atom: <link href="..."/>
            links = it.findall("link")
            alt = [l for l in links if l.get("rel", "alternate") == "alternate"] or links
            link = alt[0].get("href", "") if alt else ""
        summary = _text(it.find("description")) or _text(it.find("summary")) or _text(it.find("content"))
        date = next((d for d in (_parse_date(_text(it.find(t)))
                                 for t in ("pubDate", "published", "updated", "date")) if d), None)
        items.append({"title": _text(it.find("title")), "link": link,
                      "summary": summary[:400], "published": date})
    return items


def cmd_feeds(args):
    from urllib.parse import urlparse
    topic = next((t for t in load_topics() if t["id"] == args.topic), None)
    if not topic:
        sys.exit(f"Unknown topic: {args.topic}")
    since = (dt.datetime.fromisoformat(args.since).replace(tzinfo=dt.timezone.utc)
             if args.since else dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2))
    if not topic["feeds"]:
        print(f"No feeds configured in topics/{topic['id']}.md")
    for url in topic["feeds"]:
        host = urlparse(url).netloc
        try:
            items = fetch_feed(url)
        except Exception as e:  # one dead feed must not stop the rest
            print(f"\n## {host}: FAILED ({type(e).__name__}: {e})\n   {url}")
            continue
        recent = [i for i in items if i["published"] is None or i["published"] >= since]
        recent.sort(key=lambda i: i["published"] or since, reverse=True)
        print(f"\n## {host}: {len(recent)} item(s) since {since.date()}")
        for i in recent[:args.limit]:
            when = i["published"].strftime("%Y-%m-%d %H:%M") if i["published"] else "undated"
            print(f"- [{when}] {i['title']}\n  {i['link']}")
            if i["summary"] and not args.titles:
                print(f"  {i['summary']}")


# ----------------------------------------------------------------- build

MERMAID_RE = re.compile(r'<pre><code class="language-mermaid">(.*?)</code></pre>', re.S)

# Mermaid renders ```mermaid blocks (e.g. xychart-beta charts) in the browser. The series
# palette matches the .chart-key legend colours in style.css, for light and dark mode.
MERMAID_JS = """<script type="module">
import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.esm.min.mjs";
const dark = matchMedia("(prefers-color-scheme: dark)").matches;
const palette = dark ? "#338ced,#e76624,#00a888,#d28e05,#e24d8b,#0aac23,#9887ef,#eb6263"
                     : "#257de0,#f47230,#00b894,#f2a600,#ee7fac,#008a17,#6a4ce2,#ec4647";
const ink = dark ? "#e8e6e1" : "#1d1c1a", muted = dark ? "#9a968d" : "#6b675f";
mermaid.initialize({startOnLoad: true, theme: "base",
  themeVariables: {xyChart: {plotColorPalette: palette, backgroundColor: "transparent",
    titleColor: ink, xAxisLabelColor: muted, yAxisLabelColor: muted, xAxisTitleColor: muted,
    yAxisTitleColor: muted, xAxisLineColor: muted, yAxisLineColor: muted,
    xAxisTickColor: muted, yAxisTickColor: muted}},
  xyChart: {width: 720, height: 420}});
</script>"""


def render_md(text):
    import markdown
    out = markdown.markdown(
        text, extensions=["extra", "sane_lists", "smarty"], output_format="html5")
    return MERMAID_RE.sub(r'<pre class="mermaid">\1</pre>', out)


def fmt_date(d):
    return f"{d.strftime('%A')} {d.day} {d.strftime('%B %Y')}"


def page(title, body, depth, generated):
    rel = "../" * depth
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{html.escape(title)}</title>
<link rel="stylesheet" href="{rel}style.css">
{MERMAID_JS if 'class="mermaid"' in body else ""}
</head>
<body>
<header class="site">
  <a class="brand" href="{rel}index.html">The Bulletin</a>
  <nav><a href="{rel}index.html">Latest</a><a href="{rel}archive/index.html">Archive</a><a href="{rel}topics/index.html">Topics</a></nav>
</header>
<main>
{body}
</main>
<footer>Compiled by Claude from public news sources. Summaries may contain errors &mdash; follow the source links. Built {generated}.</footer>
</body>
</html>
"""


def update_article(topic, update, rel, heading="h2", link_title=True):
    url = f"{rel}topics/{topic['id']}/{update['date']}.html"
    title = html.escape(topic["title"])
    if link_title:
        title = f'<a href="{url}">{title}</a>'
    covers = f" &middot; covering from {html.escape(update['covers_from'])}" if update["covers_from"] else ""
    headline = f'<p class="headline">{html.escape(update["headline"])}</p>' if update["headline"] else ""
    return f"""<article class="update" id="{topic['id']}">
<{heading} class="topic-title">{title}</{heading}>
<p class="meta">{fmt_date(update['date'])}{covers} &middot; <a href="{rel}topics/{topic['id']}/index.html">earlier updates</a></p>
{headline}
<div class="content">
{render_md(update['body'])}
</div>
</article>"""


def cmd_build(args):
    out = Path(args.out).resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copy(SITE_DIR / "style.css", out / "style.css")
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    (out / ".nojekyll").write_text("")
    generated = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    topics = load_topics()
    live = [t for t in topics if t["updates"]]

    def write(relpath, title, body):
        dest = out / relpath
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(page(title, body, relpath.count("/"), generated), encoding="utf-8")

    # Home: the newest update of every topic.
    if live:
        newest = max(t["updates"][0]["date"] for t in live)
        toc = "".join(
            f'<li><a href="#{t["id"]}"><strong>{html.escape(t["title"])}</strong></a>'
            f'<span class="when">{t["updates"][0]["date"].strftime("%-d %b")}</span>'
            f'<span class="hl">{html.escape(t["updates"][0]["headline"])}</span></li>'
            for t in live)
        body = (f'<h1>Latest bulletin</h1><p class="meta">Most recent update: {fmt_date(newest)}</p>'
                f'<ul class="toc">{toc}</ul>'
                + "\n".join(update_article(t, t["updates"][0], "") for t in live))
    else:
        body = "<h1>Latest bulletin</h1><p>No updates published yet.</p>"
    write("index.html", "The Bulletin", body)

    # Archive: every update grouped by date.
    by_date = {}
    for t in live:
        for u in t["updates"]:
            by_date.setdefault(u["date"], []).append((t, u))
    body = "<h1>Archive</h1>"
    for d in sorted(by_date, reverse=True):
        items = "".join(
            f'<li><a href="../topics/{t["id"]}/{u["date"]}.html"><strong>{html.escape(t["title"])}</strong></a>'
            f'<span class="hl">{html.escape(u["headline"])}</span></li>' for t, u in by_date[d])
        body += f'<h2>{fmt_date(d)}</h2><ul class="toc">{items}</ul>'
    write("archive/index.html", "Archive · The Bulletin", body)

    # Topics: the briefs driving the research, plus per-topic history and update pages.
    body = "<h1>Topics</h1><p>These briefs are the configuration for the bulletin (<code>topics/*.md</code>).</p>"
    for t in topics:
        state = "" if t["enabled"] else " (disabled)"
        body += (f'<article class="update"><h2 class="topic-title"><a href="{t["id"]}/index.html">'
                 f'{html.escape(t["title"])}</a>{state}</h2>'
                 f'<p class="meta">Every {t["cadence_days"]} day(s) &middot; {len(t["updates"])} update(s)</p>'
                 f'<div class="content">{render_md(t["brief"])}</div></article>')
    write("topics/index.html", "Topics · The Bulletin", body)

    for t in topics:
        items = "".join(
            f'<li><a href="{u["date"]}.html"><strong>{fmt_date(u["date"])}</strong></a>'
            f'<span class="hl">{html.escape(u["headline"])}</span></li>' for u in t["updates"])
        body = (f'<h1>{html.escape(t["title"])}</h1>'
                + (f'<ul class="toc">{items}</ul>' if items else "<p>No updates yet.</p>"))
        write(f"topics/{t['id']}/index.html", f"{t['title']} · The Bulletin", body)
        for u in t["updates"]:
            write(f"topics/{t['id']}/{u['date']}.html", f"{t['title']} · {u['date']}",
                  update_article(t, u, "../../", heading="h1", link_title=False))
    print(f"Built {sum(1 for _ in out.rglob('*.html'))} pages in {out}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("topics")
    t.add_argument("selection", nargs="*", help="due (default), all, or topic ids")
    t.add_argument("--today", help="override today's date (YYYY-MM-DD)")
    t.set_defaults(fn=cmd_topics)
    f = sub.add_parser("feeds")
    f.add_argument("topic")
    f.add_argument("--since", help="only items published on or after YYYY-MM-DD (default: last 2 days)")
    f.add_argument("--limit", type=int, default=25, help="max items per feed")
    f.add_argument("--titles", action="store_true", help="omit summaries")
    f.set_defaults(fn=cmd_feeds)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    b = sub.add_parser("build")
    b.add_argument("--out", default=str(ROOT / "_site"))
    b.set_defaults(fn=cmd_build)
    args = p.parse_args()
    try:
        args.fn(args)
    except ValueError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
