"""Polite, cached HTTP for legislature.vermont.gov.

Rules (VTPLE-BRIEF.md, Matt's decisions of Dec 9, 2026):
  - robots.txt is re-read at the start of every run. If its Disallow list or Crawl-delay
    differs from config.ROBOTS_EXPECTED_*, the run stops (RobotsChanged) so Matt can review.
  - A path robots.txt disallows is never requested (Disallowed).
  - 30 s between requests to dynamic pages on legislature.vermont.gov, 3 s between static
    files under /Documents/. The time of the last request is kept on disk, so the interval
    holds across separate runs and across processes run one after another.
  - 429 or 403: wait (Retry-After, at least 5 minutes) and try once more; if it happens again
    the run stops (RateLimited). Never retry faster.
  - Network outage (DNS failure, dropped connection, timeout): wait 1, 2, 5, then 10 minutes
    between tries for up to an hour, printing one line each time; then stop (NetworkDown).
  - Everything is cached, so a re-run never fetches the same URL twice.
Other hosts (LegiScan's API, ljfo.vermont.gov) are not throttled here.
"""
import hashlib, json, re, sys, time
from pathlib import Path
from urllib.parse import urlparse
import requests
from . import config

class RobotsChanged(SystemExit): pass
class Disallowed(Exception): pass
class RateLimited(SystemExit): pass
class NetworkDown(SystemExit): pass

_session = requests.Session()
_session.headers["User-Agent"] = config.USER_AGENT
_robots = None   # {"disallow": [...], "crawl_delay": int|None, "text": str}

def _cache_path(url: str, ext: str) -> Path:
    h = hashlib.sha1(url.encode()).hexdigest()[:16]
    d = config.RAW / "http"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{h}.{ext}"

def _is_leg(url: str) -> bool:
    return urlparse(url).netloc.lower() in ("legislature.vermont.gov", "www.legislature.vermont.gov")

def _klass(url: str) -> str:
    return "static" if urlparse(url).path.startswith(config.STATIC_PREFIXES) else "dynamic"

# ---- interval bookkeeping, shared across runs ----
def _stamp_file() -> Path:
    p = config.RAW / "http" / "_last_request.json"; p.parent.mkdir(parents=True, exist_ok=True); return p

def _wait_turn(klass: str):
    """Dynamic page: 30 s after the last dynamic request and 3 s after the last static one.
    Static file under /Documents/: 3 s after the last request of either kind."""
    p = _stamp_file()
    try: stamps = json.loads(p.read_text())
    except Exception: stamps = {}
    d, s = stamps.get("dynamic", 0), stamps.get("static", 0)
    if klass == "dynamic":
        ready = max(d + config.DYNAMIC_DELAY_SECONDS, s + config.STATIC_DELAY_SECONDS)
    else:
        ready = max(d, s) + config.STATIC_DELAY_SECONDS
    wait = ready - time.time()
    if wait > 0:
        time.sleep(wait)

def _stamp(klass: str):
    p = _stamp_file()
    try: stamps = json.loads(p.read_text())
    except Exception: stamps = {}
    stamps[klass] = time.time()
    p.write_text(json.dumps(stamps))

# ---- robots.txt ----
def parse_robots(text: str) -> dict:
    """Disallow lines and Crawl-delay that apply to us (User-agent: *)."""
    groups, cur, in_rules = [], None, False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        k, v = [x.strip() for x in line.split(":", 1)]
        k = k.lower()
        if k == "user-agent":
            if cur is None or in_rules:
                cur = {"agents": [], "disallow": [], "crawl_delay": None}; groups.append(cur); in_rules = False
            cur["agents"].append(v.lower())
        elif cur is not None:
            in_rules = True
            if k == "disallow" and v: cur["disallow"].append(v)
            elif k == "crawl-delay":
                try: cur["crawl_delay"] = float(v)
                except ValueError: pass
    star = [g for g in groups if "*" in g["agents"]]
    return {"disallow": [d for g in star for d in g["disallow"]], "crawl_delay": next((g["crawl_delay"] for g in star if g["crawl_delay"] is not None), None)}

def check_robots(verbose=False) -> dict:
    """Fetch robots.txt (live, every run), compare it with what the brief recorded, and stop if it changed."""
    global _robots
    if _robots is not None:
        return _robots
    r = _request(config.ROBOTS_URL, "dynamic", True, 60)
    r.raise_for_status()
    rules = parse_robots(r.text); rules["text"] = r.text
    (config.RAW).mkdir(parents=True, exist_ok=True)
    (config.RAW / "robots.txt").write_text(r.text, encoding="utf-8")
    if verbose:
        print("---- robots.txt ----\n" + r.text.strip() + "\n--------------------", flush=True)
    same_dis = sorted(rules["disallow"]) == sorted(config.ROBOTS_EXPECTED_DISALLOW)
    same_delay = rules["crawl_delay"] is not None and int(rules["crawl_delay"]) == config.ROBOTS_EXPECTED_CRAWL_DELAY
    if not (same_dis and same_delay):
        raise RobotsChanged(
            "robots.txt has changed since Nov 7, 2026; stopping so Matt can review.\n"
            f"  Disallow now: {rules['disallow']}\n  expected:     {config.ROBOTS_EXPECTED_DISALLOW}\n"
            f"  Crawl-delay now: {rules['crawl_delay']} (expected {config.ROBOTS_EXPECTED_CRAWL_DELAY})")
    if rules["crawl_delay"] > config.DYNAMIC_DELAY_SECONDS:
        raise RobotsChanged(f"Crawl-delay {rules['crawl_delay']} exceeds DYNAMIC_DELAY_SECONDS; stopping.")
    _robots = rules
    return rules

def allowed(url: str) -> bool:
    if not _is_leg(url):
        return True
    path = urlparse(url).path
    return not any(path.startswith(d) for d in check_robots()["disallow"])

# ---- network outages ----
NET_ERRORS = (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError)
NET_WAITS = (60, 120, 300, 600)   # then 600 s each time
NET_GIVE_UP = 3600                # stop once an hour of waiting hasn't brought the network back

def _request(url: str, klass: str, leg: bool, timeout) -> requests.Response:
    """One GET that rides out a network outage (DNS failure, dropped connection, timeout): wait
    1, 2, 5, then 10 minutes between tries, for up to an hour, then stop (NetworkDown). Every try
    still waits its turn, so the 30 s / 3 s spacing holds when the network comes back. HTTP status
    codes are not handled here; the caller's 429/403 rule is unchanged."""
    waited, n = 0, 0
    while True:
        if leg: _wait_turn(klass)
        try:
            r = _session.get(url, timeout=timeout)
        except NET_ERRORS as ex:
            if leg: _stamp(klass)
            if waited >= NET_GIVE_UP:
                raise NetworkDown(f"network still down after {waited // 60} min ({type(ex).__name__}) on {url}; "
                                  "stopping. Re-run the same command to resume.") from ex
            w = min(NET_WAITS[min(n, len(NET_WAITS) - 1)], NET_GIVE_UP - waited)
            print(f"network down ({type(ex).__name__}), retrying in {w // 60} min: {url}", file=sys.stderr, flush=True)
            time.sleep(w); waited += w; n += 1
            continue
        if leg: _stamp(klass)
        return r

# ---- GET ----
def get(url: str, *, binary=False, refresh=False, cache=True, timeout=90) -> bytes | str:
    """GET with an on-disk cache. cache=False neither reads nor writes the cache (for responses the
    caller must filter before anything reaches disk, such as the roster)."""
    ext = "bin" if binary else "html"
    p = _cache_path(url, ext)
    if cache and p.exists() and not refresh:
        return p.read_bytes() if binary else p.read_text(encoding="utf-8", errors="replace")
    leg = _is_leg(url)
    if leg:
        check_robots()
        if not allowed(url):
            raise Disallowed(f"robots.txt disallows {urlparse(url).path}; not requesting it")
    klass = _klass(url)
    limited = 0
    for attempt in range(3):
        r = _request(url, klass, leg, timeout)
        if r.status_code in (429, 403):
            limited += 1
            if limited >= 2:
                raise RateLimited(f"{r.status_code} twice from {url}; stopping. Back off and ask Matt before retrying.")
            wait = max(300, int(r.headers.get("Retry-After", "0") or 0) if str(r.headers.get("Retry-After", "")).isdigit() else 300)
            print(f"{r.status_code} from {url}; waiting {wait} s before one retry", file=sys.stderr, flush=True)
            time.sleep(wait); continue
        if r.status_code >= 500 and attempt < 2:
            time.sleep(60 * (attempt + 1)); continue
        r.raise_for_status()
        break
    if binary:
        if cache: p.write_bytes(r.content)
        return r.content
    if "charset" not in (r.headers.get("content-type") or "").lower():
        r.encoding = "utf-8"
    if cache: p.write_text(r.text, encoding="utf-8")
    return r.text

def get_json(url: str, refresh=False, cache=True):
    return json.loads(get(url, refresh=refresh, cache=cache).lstrip("﻿"))
