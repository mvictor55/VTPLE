"""
Fetch every bill's status page, /bill/status/2026/{BILL}, 30 s apart (robots.txt Crawl-delay).

    python -m pipeline.crawl_bills                 # all ~1,700 items; about 14 hours; resumable
    python -m pipeline.crawl_bills --only H.955 S.325
    python -m pipeline.crawl_bills --limit 20

The bill list is LegiScan's (pipeline/raw/legiscan/bills.json, from `python run.py legiscan`).
Bills come first, then joint resolutions, then the other resolutions, so useful data arrives early.
Each page is saved as pipeline/raw/status/{BILL}.html and skipped on the next run, so after an
interruption the same command picks up where it stopped. The status page carries everything this
pipeline needs from the Legislature: sponsors, text versions and Act number, fiscal notes, the
Committee of Conference, the witness list by committee, the committee meetings, and links to the
committee document folders. Its detailed-status table is filled by a disallowed endpoint and is
never requested; actions come from LegiScan.
"""
import json, sys, time
from . import config, fetch

STATUS_DIR = config.RAW / "status"
ORDER = ["H.", "S.", "J.R.H.", "J.R.S.", "PR.", "H.C.R.", "S.C.R.", "H.R.", "S.R."]

def bill_list() -> list[str]:
    p = config.RAW / "legiscan" / "bills.json"
    if not p.exists():
        sys.exit("Run `python run.py legiscan` first: the bill list comes from LegiScan.")
    bills = list(json.loads(p.read_text(encoding="utf-8")))
    def key(b):
        pre = b.rstrip("0123456789")
        return (ORDER.index(pre) if pre in ORDER else len(ORDER), pre, int(b[len(pre):]))
    return sorted(bills, key=key)

def run(only=None, limit=None, refresh=False):
    fetch.check_robots(verbose=True)
    STATUS_DIR.mkdir(parents=True, exist_ok=True)
    todo = only or bill_list()
    left = [b for b in todo if refresh or not (STATUS_DIR / f"{b}.html").exists()]
    if limit:
        left = left[:limit]
    have = len(todo) - len([b for b in todo if not (STATUS_DIR / f"{b}.html").exists()])
    print(f"crawl_bills: {len(todo)} items, {have} already saved, {len(left)} to fetch "
          f"(~{len(left) * config.DYNAMIC_DELAY_SECONDS / 3600:.1f} h at {config.DYNAMIC_DELAY_SECONDS} s apart)", flush=True)
    t0, n = time.time(), 0
    for b in left:
        html = fetch.get(config.BILL_STATUS.format(session=config.SESSION, bill=b), cache=False)
        tmp = STATUS_DIR / f"{b}.html.part"
        tmp.write_text(html, encoding="utf-8"); tmp.replace(STATUS_DIR / f"{b}.html")
        n += 1
        if n % 20 == 0 or n == len(left):
            rate = (time.time() - t0) / n
            print(f"  {n}/{len(left)} fetched (last {b}); about {(len(left) - n) * rate / 3600:.1f} h left", flush=True)
    print(f"crawl_bills: rows in {len(todo)}, fetched {n}, cache hits {len(todo) - len(left) if not limit else have}")

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*"); ap.add_argument("--limit", type=int); ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    run(a.only, a.limit, a.refresh)
