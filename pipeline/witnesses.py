"""
Witnesses who testified, per bill, from the saved status pages (no extra requests).

    python -m pipeline.witnesses            # every saved status page
    python -m pipeline.witnesses H.955      # one, printed

The status page's "Witnesses Who Testified" tab (#committee-activity-witnesses) lists every
witness as "Name, Title, Organization" under an <h5> per committee, the Committee of Conference
included; it is the same list as /bill/print/2026/{BILL}/witnesses, so that page is not fetched.
The "Meeting Full List" (#committee-meeting-full-list) gives each meeting's date, committee,
topic and the witnesses who appeared, so each witness also gets the dates they testified.

Output: pipeline/raw/witnesses/{BILL}.json
  {"bill", "witnesses": [{name, title, organization, text, committee, committee_name, dates}],
   "meetings": [{date, time, committees, topic, witnesses}]}
"""
import json, re, sys
from datetime import datetime
from bs4 import BeautifulSoup, NavigableString
from . import config
from .bills import committee_code

STATUS_DIR = config.RAW / "status"
OUT_DIR = config.RAW / "witnesses"

# "House Committee on Agriculture, Food Resiliency, and Forestry, Senate Committee on ...": split only
# where the next committee starts, because some committee names contain commas.
COMMITTEE_SPLIT = re.compile(r",\s+(?=(?:House|Senate|Joint|Committee)\b)")

def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().strip(",").strip()

def split_witness(line: str) -> dict:
    """'Jane Doe, Executive Director, Vermont School Boards Association' -> name, title, organization.
    Two parts are name and organization; three or more are name, title, and the rest as organization."""
    parts = [p.strip() for p in _clean(line).split(", ") if p.strip()]
    if not parts:
        return {"name": None, "title": None, "organization": None}
    if len(parts) == 1:
        return {"name": parts[0], "title": None, "organization": None}
    if len(parts) == 2:
        return {"name": parts[0], "title": None, "organization": parts[1]}
    return {"name": parts[0], "title": parts[1], "organization": ", ".join(parts[2:])}

def norm_name(n: str) -> str:
    n = re.sub(r"^(rep|sen|representative|senator|dr|mr|ms|mrs)\.?\s+", "", (n or "").strip(), flags=re.I)
    return re.sub(r"[^a-z]", "", n.lower())

def _date(s: str) -> str | None:
    try:
        return datetime.strptime(_clean(s), "%A, %B %d, %Y").date().isoformat()
    except ValueError:
        return None

def meetings(soup) -> list[dict]:
    box = soup.select_one("#committee-meeting-full-list")
    out = []
    if not box:
        return out
    for h5 in box.find_all("h5"):
        day = _date(h5.get_text(" ", strip=True))
        if not day:
            continue
        dl = h5.find_next_sibling("dl")
        if not dl:
            continue
        coms, time = [], None
        for el in dl.find_all(["dt", "dd"], recursive=False):
            if el.name == "dt":
                label = _clean(el.get_text(" ", strip=True))
                time = None if label.lower().startswith("committee") else label
                continue
            if time is None and not el.find("p"):
                coms = [c for c in (_clean(x) for x in COMMITTEE_SPLIT.split(el.get_text(" ", strip=True))) if c]
                continue
            em = el.find("em")
            lines = [_clean(str(x)) for x in el.children if isinstance(x, NavigableString) and _clean(str(x))]
            out.append({"date": day, "time": time, "committees": coms, "committee_codes": [committee_code(c) for c in coms],
                        "topic": _clean(em.get_text(" ", strip=True)) if em else None, "witnesses": lines})
    return out

def parse(html: str, bill: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    if not soup.select_one(".bill-title"):
        return {"bill": bill, "missing": True, "witnesses": [], "meetings": []}
    mts = meetings(soup)
    rows = []
    box = soup.select_one("#committee-activity-witnesses .witness-list")
    for h5 in (box.find_all("h5") if box else []):
        cname = _clean(h5.get_text(" ", strip=True))
        code = committee_code(cname)
        ul = h5.find_next_sibling("ul")
        for li in (ul.find_all("li") if ul else []):
            text = _clean(li.get_text(" ", strip=True))
            w = split_witness(text)
            key = norm_name(w["name"])
            dates = sorted({m["date"] for m in mts if code in m["committee_codes"]
                            and any(norm_name(split_witness(x)["name"]) == key for x in m["witnesses"])})
            rows.append({**w, "text": text, "committee": code, "committee_name": cname, "dates": dates})
    return {"bill": bill, "witnesses": rows, "meetings": mts}

def run(only=None):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    files = [STATUS_DIR / f"{b}.html" for b in only] if only else sorted(STATUS_DIR.glob("*.html"))
    n = w = dated = 0
    for f in files:
        d = parse(f.read_text(encoding="utf-8"), f.stem)
        (OUT_DIR / f"{f.stem}.json").write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        n += 1; w += len(d["witnesses"]); dated += sum(1 for x in d["witnesses"] if x["dates"])
        if only:
            print(json.dumps({**d, "meetings": d["meetings"][:2]}, indent=1, ensure_ascii=False)[:3000])
    print(f"witnesses: rows in {len(files)} pages, out {w} witness rows ({dated} with meeting dates) on {n} bills")

if __name__ == "__main__":
    run(sys.argv[1:] or None)
