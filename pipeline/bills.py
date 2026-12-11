"""
Parse saved status pages (pipeline/raw/status/{BILL}.html) into pipeline/raw/bills/{BILL}.json.

    python -m pipeline.bills            # every saved page
    python -m pipeline.bills H.955      # one, printed

From each page (structure verified on H.955, Dec 9, 2026):
  .bill-title h1 "H.955 <span>(Act 170)</span>", h2.charge = title
  #bill-sponsors-list        committee sponsors (/committee/detail/2026/{id}) and members
                             (/people/single/2026/{PersonID}), in <!-- COMMITTEE SPONSORS -->,
                             <!-- LEAD SPONSORS --> and <!-- CO-SPONORS --> sections
  ul.bill-path               text versions: "As Introduced", "As Passed By the House" (Official |
                             Unofficial), ..., "As Enacted" | "Act Summary"
  #fiscal-information        fiscal notes (ljfo.vermont.gov)
  #conference-members        Committee of Conference members (PersonID links); #conference-report
  #committee-activity-documents   committee document folders /committee/document/2026/{cid}/Bill/{folder}
The witness list and meetings on the same page are parsed by pipeline.witnesses.
A page without .bill-title is an empty shell (no such bill) and is marked missing.
"""
import json, re, sys
from bs4 import BeautifulSoup, Comment
from . import config

STATUS_DIR = config.RAW / "status"
OUT_DIR = config.RAW / "bills"

def _t(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).replace(" Opens in a new window", "").strip() if el else ""

def _abs(href: str) -> str:
    if href.startswith("http"): return href
    return config.BASE + "/" + href.lstrip("/")

def norm_committee(name: str) -> str:
    n = re.sub(r"\s+", " ", name or "").strip().rstrip(",").lower()
    return re.sub(r",|&| and ", " ", n).replace("  ", " ").strip()

_COM_BY_NAME = {}
for cid, (ch, short) in config.COMMITTEES.items():
    for form in (f"{ch} Committee on {short}", f"{ch} {short}", f"{ch} {short} Committee"):
        _COM_BY_NAME[re.sub(r"\s+", " ", norm_committee(form))] = str(cid)

def committee_code(name: str) -> str | None:
    """'House Committee on Corrections and Institutions' -> '17'; 'Committee of Conference' -> 'conference'."""
    if re.match(r"\s*committee of conference", name or "", re.I):
        return "conference"
    return _COM_BY_NAME.get(re.sub(r"\s+", " ", norm_committee(name)))

def _sponsors(soup):
    ul = soup.select_one("#bill-sponsors-list")
    out, section = [], "lead"
    if not ul:
        return out
    for node in ul.children:
        if isinstance(node, Comment):
            c = node.lower()
            section = "committee" if "committee" in c else "cosponsor" if "co-spon" in c or "cospon" in c else "lead"
            continue
        if getattr(node, "name", None) != "li":
            continue
        a = node.find("a", href=True)
        if not a:
            continue
        m = re.search(r"committee/detail/\d+/(\d+)", a["href"])
        p = re.search(r"people/single/\d+/(\d+)", a["href"])
        if m:
            out.append({"type": "committee", "committee": m.group(1), "name": _t(a)})
        elif p:
            out.append({"type": "cosponsor" if section == "cosponsor" else "lead", "id": p.group(1), "name": _t(a)})
    return out

def _versions(soup):
    ul = soup.select_one("ul.bill-path")
    out = []
    if not ul:
        return out
    for li in ul.find_all("li", recursive=False):
        div = li.find("div") or li
        lead = re.sub(r"\s+", " ", "".join(s for s in div.find_all(string=True, recursive=False))).strip(" |")
        for a in div.find_all("a", href=True):
            lab = _t(a)
            if lab in ("Official", "Unofficial") and lead:
                lab = f"{lead} ({lab})"
            out.append({"label": lab, "url": _abs(a["href"])})
    return out

def parse(html: str, bill: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    head = soup.select_one(".bill-title")
    if not head:
        return {"bill": bill, "missing": True}
    h1 = head.find("h1")
    act = re.search(r"\(Act\s*((?:M-)?\d+)\)", _t(h1) or "")
    title = _t(head.select_one("h2.charge"))
    versions = _versions(soup)
    act_summary = next((v["url"] for v in versions if v["label"].lower() == "act summary"), None)
    introduced = next((v["url"] for v in versions if v["label"].lower() == "as introduced"), None)
    # "H.955 (Act 170) – An act relating to …, As Enacted" -> "As Enacted"
    fiscal = []
    for a in soup.select("#fiscal-information li a[href]"):
        lab = _t(a)
        short = lab.split(title, 1)[1].lstrip(" ,") if title and title in lab else ""
        fiscal.append({"label": short or lab, "full_label": lab, "url": _abs(a["href"])})
    conf = soup.select_one("#committee-of-conference")
    conference = None
    if conf:
        members = []
        for a in conf.select("#conference-members a[href*='people/single/']"):
            name = _t(a)
            members.append({"id": re.search(r"people/single/\d+/(\d+)", a["href"]).group(1), "name": name,
                            "chamber": "Senate" if name.startswith("Sen.") else "House"})
        rep = conf.select_one("#conference-report a[href]")
        if members or rep:
            conference = {"house": [m["id"] for m in members if m["chamber"] == "House"],
                          "senate": [m["id"] for m in members if m["chamber"] == "Senate"],
                          "members": members, "url": _abs(rep["href"]) if rep else None}
    folders = []
    for a in soup.select("#committee-activity-documents a[href*='/committee/document/']"):
        m = re.search(r"/committee/document/\d+/(\d+)/Bill/(\d+)", a["href"])
        if m:
            folders.append({"committee": m.group(1), "folder": m.group(2), "name": _t(a)})
    last = soup.select_one("#bill-last-recorded-action")
    blk = _t(last.parent) if last else ""
    last_action = re.split(r"\s*(?:Bill/Resolution Text|NOTE:|Status Committee Activity)", blk.split("Last Recorded Action", 1)[1])[0].strip() if "Last Recorded Action" in blk else None
    return {"bill": bill, "title": title, "act_number": act.group(1) if act else None,
            "sponsors": _sponsors(soup), "versions": versions, "act_summary_url": act_summary,
            "introduced_url": introduced, "fiscal_notes": fiscal, "conference": conference,
            "document_folders": folders, "last_action": last_action,
            "source": config.BILL_STATUS.format(session=config.SESSION, bill=bill)}

def run(only=None):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(STATUS_DIR.glob("*.html"))
    if only:
        files = [STATUS_DIR / f"{b}.html" for b in only]
    n = missing = 0
    for f in files:
        b = parse(f.read_text(encoding="utf-8"), f.stem)
        (OUT_DIR / f"{f.stem}.json").write_text(json.dumps(b, indent=1, ensure_ascii=False), encoding="utf-8")
        n += 1; missing += bool(b.get("missing"))
        if only:
            print(json.dumps(b, indent=1, ensure_ascii=False))
    print(f"bills: rows in {len(files)}, parsed {n}, missing pages {missing}")

if __name__ == "__main__":
    run(sys.argv[1:] or None)
