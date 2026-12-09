"""
Legislators and committee rosters from legislature.vermont.gov.

    python -m pipeline.rosters

Sources:
  /people/loadAll/2026   JSON {"data": [...]}, one row per member who served this biennium
                         (verified Dec 9, 2026: 190 rows = 180 current members, 150 House and 30 Senate,
                         plus 10 who resigned, marked in TerminationReason "Resigned March 16, 2026").
  /committee/detail/2026/{id}  members as "Rep. Name, Chair" linking to /people/single/2026/{PersonID}.

PRIVACY (VTPLE-BRIEF.md). loadAll returns home addresses, home phones, personal emails and work
addresses. The response is fetched without the HTTP cache and filtered in memory; only
config.ROSTER_KEEP survives to disk, raw cache included. Email is kept only when it is an official
address (config.OFFICIAL_EMAIL_DOMAINS); on Dec 9, 2026 no row had one, so no email is kept.
The member's status is reduced to current / resigned and the date.

Output: pipeline/raw/rosters/rosters.json  {"people": [...], "committees": [...]}
"""
import json, re, sys
from datetime import datetime
from bs4 import BeautifulSoup
from . import config, fetch

PARTY_CODES = {"democrat": "D", "republican": "R", "independent": "I", "progressive": "P",
               "democrat/progressive": "D/P", "progressive/democrat": "P/D", "republican/democrat": "R/D",
               "democrat/republican": "D/R", "progressive/republican": "P/R", "republican/progressive": "R/P"}
PRIVATE = re.compile(r"^(Home|Mailing|Work)", re.I)   # never written; ROSTER_KEEP is the allowlist, this is the tripwire

def _official_email(v) -> str | None:
    v = (v or "").strip().lower()
    return v if v and v.endswith(config.OFFICIAL_EMAIL_DOMAINS) else None

def _left(reason: str) -> tuple[str | None, str | None]:
    """'Resigned Jan. 6, 2026' -> ('resigned', '2026-01-06')."""
    r = re.sub(r"\s+", " ", reason or "").strip()
    if not r:
        return None, None
    kind = "resigned" if r.lower().startswith("resign") else "died" if re.match(r"(died|deceased)", r, re.I) else "left"
    m = re.search(r"([A-Z][a-z]{2,8})\.? (\d{1,2}),? (\d{4})", r)
    months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    mon = m.group(1)[:3].lower() if m else ""
    date = f"{m.group(3)}-{months.index(mon) + 1:02d}-{int(m.group(2)):02d}" if m and mon in months else None
    return kind, date

def people() -> list[dict]:
    rows = fetch.get_json(config.PEOPLE_ALL.format(session=config.SESSION), cache=False)["data"]
    out, emails_dropped = [], 0
    for r in rows:
        kept = {k: (r.get(k) or "").strip() for k in config.ROSTER_KEEP}
        email = _official_email(kept.pop("Email"))
        emails_dropped += bool((r.get("Email") or "").strip()) and not email
        left, until = _left(r.get("TerminationReason"))
        name = " ".join(x for x in [kept["FirstName"], kept["MI"] and kept["MI"].rstrip(".") + ".", kept["LastName"], (r.get("NameSuffix") or "").strip()] if x)
        out.append({"id": kept["PersonID"], "name": name, "first": kept["FirstName"], "last": kept["LastName"],
                    "chamber": "Senate" if kept["Title"].lower().startswith("sen") else "House",
                    "party": PARTY_CODES.get(kept["Party"].lower(), kept["Party"] or None), "party_name": kept["Party"] or None,
                    "district": re.sub(r"\s+District$", "", kept["District"]) or None, "town": kept["Town"] or None,
                    "email": email, "current": left is None, "left_reason": left, "served_until": until,
                    "url": f"{config.BASE}/people/single/{config.SESSION}/{kept['PersonID']}"})
    del rows
    print(f"people: {len(out)} rows ({sum(p['current'] for p in out)} current: "
          f"{sum(p['current'] and p['chamber']=='House' for p in out)} House, {sum(p['current'] and p['chamber']=='Senate' for p in out)} Senate); "
          f"personal emails dropped: {emails_dropped}; official emails kept: {sum(1 for p in out if p['email'])}")
    return out

def committee(cid: int) -> dict:
    chamber, short = config.COMMITTEES[cid]
    s = BeautifulSoup(fetch.get(config.COMMITTEE_DETAIL.format(session=config.SESSION, id=cid)), "lxml")
    members, seen = [], set()
    for a in s.select("a[href*='people/single/']"):
        pid = re.search(r"people/single/\d+/(\d+)", a["href"]).group(1)
        if pid in seen:
            continue
        seen.add(pid)
        line = re.sub(r"\s+", " ", a.parent.parent.get_text(" ", strip=True))
        role = re.search(r",\s*(Chair|Vice Chair|Ranking Member|Clerk|Co-Chair)\b", line)
        members.append({"id": pid, "role": role.group(1) if role else "Member"})
    return {"code": str(cid), "name": f"{chamber} {short}", "short_name": short, "chamber": chamber,
            "full_name": f"{chamber} Committee on {short.replace(' & ', ' and ')}",
            "url": config.COMMITTEE_DETAIL.format(session=config.SESSION, id=cid), "members": members}

def _assert_private_dropped(obj):
    bad = set()
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if PRIVATE.match(k) or k == "HomeEmail": bad.add(k)
                walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk(obj)
    if bad:
        raise SystemExit(f"privacy drop list failed: {sorted(bad)} would be written; nothing saved")

def main():
    fetch.check_robots()
    ppl = people()
    coms = []
    for i, cid in enumerate(config.COMMITTEES):
        coms.append(committee(cid))
        print(f"  committee {cid} {coms[-1]['name']}: {len(coms[-1]['members'])} members", flush=True)
    out = {"people": ppl, "committees": coms}
    _assert_private_dropped(out)
    p = config.RAW / "rosters"; p.mkdir(parents=True, exist_ok=True)
    (p / "rosters.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"rosters: {len(ppl)} people, {len(coms)} committees, {sum(len(c['members']) for c in coms)} seats -> {p / 'rosters.json'}")

if __name__ == "__main__":
    main()
