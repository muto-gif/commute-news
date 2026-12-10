#!/usr/bin/env python3
"""Fetch news listed in sources.toml and build the static site into dist/.

Standard library only (Python 3.11+). A source that fails is skipped and
recorded in the output; the build fails only when every source fails, so the
previously deployed page stays online in that case.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tomllib
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
DIST_DIR = ROOT / "dist"
CONFIG = ROOT / "sources.toml"
UA = "Mozilla/5.0 (compatible; commute-news/1.0)"
HN_API = "https://hacker-news.firebaseio.com/v0"


# ---------- helpers ----------

def http_get(url: str, timeout: float) -> bytes:
    req = Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urlopen(req, timeout=timeout) as res:
        return res.read()


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def find_child(el: ET.Element, name: str) -> ET.Element | None:
    for c in el:
        if local_name(c.tag) == name:
            return c
    return None


def child_text(el: ET.Element, *names: str) -> str:
    for name in names:
        c = find_child(el, name)
        if c is not None and c.text and c.text.strip():
            return c.text.strip()
    return ""


def clean_text(s: str) -> str:
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", s).strip()


def parse_date(s: str) -> datetime | None:
    if not s:
        return None
    dt = None
    try:
        dt = parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        try:
            dt = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_http_url(url: str) -> bool:
    return url.startswith("https://") or url.startswith("http://")


def iso(dt: datetime | None) -> str | None:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


# ---------- fetchers ----------

def parse_feed(data: bytes) -> list[dict]:
    root = ET.fromstring(data)
    items = []
    if local_name(root.tag) == "feed":  # Atom
        for entry in root:
            if local_name(entry.tag) != "entry":
                continue
            link = ""
            for l in entry:
                if local_name(l.tag) != "link":
                    continue
                href = l.get("href", "")
                if l.get("rel", "alternate") == "alternate":
                    link = href
                    break
                link = link or href
            items.append({
                "title": clean_text(child_text(entry, "title")),
                "url": link.strip(),
                "published": parse_date(child_text(entry, "published", "updated")),
            })
    else:  # RSS 2.0 / RSS 1.0 (RDF)
        for item in root.iter():
            if local_name(item.tag) != "item":
                continue
            link = child_text(item, "link")
            if not link:
                guid = find_child(item, "guid")
                if guid is not None and guid.text and guid.get("isPermaLink", "true") != "false":
                    link = guid.text
            items.append({
                "title": clean_text(child_text(item, "title")),
                "url": link.strip(),
                "published": parse_date(child_text(item, "pubDate", "date", "published", "updated")),
            })
    return items


def fetch_rss(src: dict, settings: dict) -> list[dict]:
    items = parse_feed(http_get(src["url"], settings["timeout_sec"]))
    max_age = settings.get("max_age_days", 0)
    if max_age:
        cutoff = datetime.now(timezone.utc) - timedelta(days=max_age)
        items = [i for i in items if i["published"] is None or i["published"] >= cutoff]
    items.sort(key=lambda i: i["published"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return items


def fetch_hackernews(src: dict, settings: dict) -> list[dict]:
    timeout = settings["timeout_sec"]
    limit = src.get("limit", settings["max_items_per_source"])
    ids = json.loads(http_get(f"{HN_API}/topstories.json", timeout))[: limit + 5]

    def get_item(i: int) -> dict | None:
        try:
            return json.loads(http_get(f"{HN_API}/item/{i}.json", timeout))
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=8) as ex:
        raw = list(ex.map(get_item, ids))
    items = []
    for it in raw:
        if not it or it.get("deleted") or it.get("dead") or not it.get("title"):
            continue
        discussion = f"https://news.ycombinator.com/item?id={it['id']}"
        items.append({
            "title": clean_text(it["title"]),
            "url": it.get("url") or discussion,
            "published": datetime.fromtimestamp(it.get("time", 0), timezone.utc),
            "points": it.get("score", 0),
            "comments": it.get("descendants", 0),
            "discussion": discussion,
        })
    return items


FETCHERS = {"rss": fetch_rss, "hackernews": fetch_hackernews}


def run_source(src: dict, settings: dict) -> tuple[dict, list[dict], str | None]:
    try:
        fetcher = FETCHERS[src.get("type", "rss")]
        items = fetcher(src, settings)
        items = [i for i in items if i["title"] and is_http_url(i["url"])]
        items = items[: src.get("limit", settings["max_items_per_source"])]
        if not items:
            return src, [], "記事が0件でした"
        return src, items, None
    except Exception as e:  # keep going whatever happens
        return src, [], f"{type(e).__name__}: {e}"[:300]


# ---------- build ----------

def main() -> int:
    config = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    settings = {
        "max_items_per_source": 10, "max_age_days": 14, "timeout_sec": 20, "new_badge_hours": 24,
        **config.get("settings", {}),
    }
    categories = config.get("categories", [])
    cat_ids = {c["id"] for c in categories}
    sources = [s for s in config.get("sources", []) if s.get("enabled", True)]
    for s in sources:
        if s.get("category") not in cat_ids:
            print(f"[warn] {s.get('name')}: unknown category {s.get('category')!r}", file=sys.stderr)

    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(lambda s: run_source(s, settings), sources))

    items, errors, seen = [], [], set()
    for src, src_items, err in results:
        if err:
            errors.append({"source": src["name"], "category": src.get("category"), "message": err})
            print(f"[skip] {src['name']}: {err}", file=sys.stderr)
            continue
        print(f"[ok]   {src['name']}: {len(src_items)} items")
        for rank, it in enumerate(src_items):
            if it["url"] in seen:
                continue
            seen.add(it["url"])
            items.append({
                "title": it["title"],
                "url": it["url"],
                "source": src["name"],
                "category": src.get("category"),
                "published": iso(it["published"]),
                "rank": rank,
                **{k: it[k] for k in ("points", "comments", "discussion") if k in it},
            })

    if sources and len(errors) == len(sources):
        print("[error] every source failed; not building.", file=sys.stderr)
        return 1

    generated_at = datetime.now(timezone.utc)
    data = {
        "generated_at": iso(generated_at),
        "new_badge_hours": settings["new_badge_hours"],
        "categories": [{"id": c["id"], "label": c["label"], "sort": c.get("sort", "date")} for c in categories],
        "sources": [{"name": s["name"], "category": s.get("category")} for s in sources],
        "items": items,
        "errors": errors,
    }

    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    DIST_DIR.mkdir(parents=True)
    payload = json.dumps(data, ensure_ascii=False)
    version = generated_at.strftime("%Y%m%d%H%M")
    page = (SRC_DIR / "index.html").read_text(encoding="utf-8")
    page = page.replace("__NEWS_DATA__", payload.replace("</", "<\\/")).replace("__VERSION__", version)
    (DIST_DIR / "index.html").write_text(page, encoding="utf-8")
    (DIST_DIR / "news.json").write_text(payload, encoding="utf-8")
    for name in ("style.css", "app.js", "icon.svg"):
        shutil.copy2(SRC_DIR / name, DIST_DIR / name)
    (DIST_DIR / ".nojekyll").write_text("", encoding="utf-8")
    print(f"built dist/ with {len(items)} items, {len(errors)} skipped source(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
