"""
LegiScan dataset -> bills, people and roll calls for the Vermont session.

    python -m pipeline.legiscan            # API: getDatasetList -> getDataset (LEGISCAN_KEY in .env)
    python -m pipeline.legiscan --zip X    # a dataset zip downloaded by hand
    python -m pipeline.legiscan --check    # bill-number mapping round trip (first-run check 5)

LegiScan is the primary source for the bill list, sponsors, chamber-by-chamber
actions, roll calls (veto overrides included) and bill text links. It is CC BY 4.0:
keep the attribution on the About page.

Bill numbers: LegiScan writes H0955, S0325, JRS055, HCR155, PR0003; the Legislature
writes H.955, S.325, J.R.S.55, H.C.R.155, PR.3. Everything after this module uses the
Legislature's form; `legiscan_number` is kept on each bill so the mapping can be checked.
"""
import base64, io, json, os, re, sys, zipfile
from pathlib import Path
from . import config, fetch

# LegiScan prefix -> the Legislature's prefix. Longest first so "HCR" wins over "H".
PREFIXES = [("JRH", "J.R.H."), ("JRS", "J.R.S."), ("HCR", "H.C.R."), ("SCR", "S.C.R."),
            ("HR", "H.R."), ("SR", "S.R."), ("PR", "PR."), ("H", "H."), ("S", "S.")]

def to_leg(bill_number: str) -> str | None:
    """'H0955' -> 'H.955', 'JRS055' -> 'J.R.S.55', 'PR0003' -> 'PR.3'."""
    m = re.fullmatch(r"([A-Z]+)0*(\d+)", (bill_number or "").strip().upper())
    if not m:
        return None
    pre = dict(PREFIXES).get(m.group(1))
    return f"{pre}{int(m.group(2))}" if pre else None

def to_legiscan(bill: str, width: int) -> str | None:
    """'H.955' -> 'H0955' given LegiScan's zero-padding width for that prefix."""
    m = re.fullmatch(r"([A-Z.]+?)\.?(\d+)", bill or "")
    if not m:
        return None
    back = {v.rstrip("."): k for k, v in PREFIXES}
    pre = back.get(m.group(1).rstrip("."))
    return f"{pre}{int(m.group(2)):0{width}d}" if pre else None

def _load_members(z: zipfile.ZipFile) -> dict:
    out = {"bill": {}, "people": {}, "vote": {}}
    for name in z.namelist():
        parts = name.split("/")
        if len(parts) < 2 or not name.endswith(".json"):
            continue
        kind = parts[-2]
        if kind in out:
            data = json.loads(z.read(name))
            out[kind][parts[-1][:-5]] = next(iter(data.values())) if len(data) == 1 else data
    return out

def legiscan_key() -> str | None:
    key = os.environ.get("LEGISCAN_KEY")
    env = config.ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text().splitlines():
            if line.strip().startswith("LEGISCAN_KEY="):
                key = line.split("=", 1)[1].strip().strip("'\"")
    return key or None

def download_via_api() -> dict:
    key = legiscan_key()
    if not key:
        raise SystemExit("Put LEGISCAN_KEY=... in .env at the repo root (free key at https://legiscan.com/legiscan)")
    api = lambda op: config.LEGISCAN_API.format(key=key, op=op)
    lst = fetch.get_json(api("getDatasetList") + f"&state={config.LEGISCAN_STATE}", cache=False)
    ds = next((d for d in lst["datasetlist"] if d["session_name"] == config.LEGISCAN_SESSION), None)
    if not ds:
        raise SystemExit(f"No LegiScan dataset named {config.LEGISCAN_SESSION!r}: " + ", ".join(d["session_name"] for d in lst["datasetlist"]))
    got = fetch.get_json(api("getDataset") + f"&id={ds['session_id']}&access_key={ds['access_key']}", cache=False)
    raw = base64.b64decode(got["dataset"]["zip"])
    p = config.RAW / "legiscan" / f"legiscan_{config.LEGISCAN_STATE}_{config.SESSION}.zip"
    p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(raw)
    print(f"dataset {ds['session_name']} (session_id {ds['session_id']}, updated {ds.get('dataset_date')}): {len(raw)/1e6:.1f} MB zip")
    return _load_members(zipfile.ZipFile(io.BytesIO(raw)))

def convert(ds: dict) -> tuple[dict, dict, dict, list]:
    """(bills by Legislature number, people by LegiScan id, roll calls by id, unmapped bill numbers)."""
    people = {}
    for p in ds["people"].values():
        people[str(p["people_id"])] = {
            "legiscan_id": p["people_id"], "name": p["name"], "first": p.get("first_name"), "middle": p.get("middle_name"),
            "last": p.get("last_name"), "suffix": p.get("suffix"), "party": p.get("party"),
            "chamber": "Senate" if p.get("role") == "Sen" else "House", "district": p.get("district"),
            "committee_sponsor": bool(p.get("committee_sponsor")), "committee_id": p.get("committee_id") or None,
        }
    bills, unmapped = {}, []
    for b in ds["bill"].values():
        num = to_leg(b.get("bill_number"))
        if not num:
            unmapped.append(b.get("bill_number")); continue
        bills[num] = {
            "bill": num, "legiscan_number": b.get("bill_number"), "legiscan_id": b["bill_id"],
            "bill_type": b.get("bill_type"), "title": b.get("title"), "description": b.get("description"),
            "status_code": b.get("status"), "status_date": b.get("status_date"),
            "sponsors": [{"people_id": str(s["people_id"]), "name": s.get("name"), "type": s.get("sponsor_type_id"),
                          "order": s.get("sponsor_order"), "committee_sponsor": bool(s.get("committee_sponsor")),
                          "committee_id": s.get("committee_id") or None} for s in b.get("sponsors", [])],
            "history": [{"date": h.get("date"), "chamber": h.get("chamber"), "action": h.get("action"),
                         "importance": h.get("importance")} for h in b.get("history", [])],
            "referrals": [{"date": r.get("date"), "committee_id": r.get("committee_id"), "chamber": r.get("chamber"),
                           "name": r.get("name")} for r in b.get("referrals", [])],
            "committee": b.get("committee") or None,
            "subjects": [s["subject_name"] for s in b.get("subjects", [])],
            "texts": [{"type": t.get("type"), "date": t.get("date"), "url": t.get("state_link") or t.get("url")} for t in b.get("texts", [])],
            "amendments": [{"title": a.get("title"), "date": a.get("date"), "adopted": a.get("adopted"), "chamber": a.get("chamber"),
                            "url": a.get("state_link") or a.get("url")} for a in b.get("amendments", [])],
            "roll_call_ids": [str(v["roll_call_id"]) for v in b.get("votes", [])],
            "url": b.get("state_link"),
        }
    votes = {}
    for v in ds["vote"].values():
        votes[str(v["roll_call_id"])] = {
            "id": str(v["roll_call_id"]), "bill_legiscan_id": v.get("bill_id"), "date": v.get("date"), "chamber": v.get("chamber"),
            "motion": v.get("desc"), "yea": v.get("yea"), "nay": v.get("nay"), "nv": v.get("nv"), "absent": v.get("absent"),
            "total": v.get("total"), "result": "Passed" if v.get("passed") else "Failed", "url": v.get("state_link") or v.get("url"),
            "votes": [{"people_id": str(x["people_id"]), "vote": x.get("vote_text")} for x in v.get("votes", [])],
        }
    return bills, people, votes, unmapped

def check(bills: dict):
    """First-run check 5: the mapping round-trips for H0955, S0325, JRS055, HCR155 and a PR item."""
    by_ls = {b["legiscan_number"]: n for n, b in bills.items()}
    widths = {}
    for b in bills.values():
        m = re.fullmatch(r"([A-Z]+)(\d+)", b["legiscan_number"]); widths.setdefault(m.group(1), set()).add(len(m.group(2)))
    print("LegiScan zero-padding by prefix:", {k: sorted(v) for k, v in sorted(widths.items())})
    pr = sorted(x for x in by_ls if x.startswith("PR"))
    ok = True
    for ls in ["H0955", "S0325", "JRS055", "HCR155"] + pr[:1]:
        leg = to_leg(ls)
        back = to_legiscan(leg, len(re.sub(r"^[A-Z]+", "", ls)))
        present = ls in by_ls
        good = back == ls and present and bills[leg]["legiscan_number"] == ls
        ok &= good
        print(f"  {ls:8} -> {leg:10} -> {back:8}  in dataset: {present}  {'OK' if good else 'FAIL'}")
    if not pr:
        print("  no PR item in the dataset"); ok = False
    return ok

def main():
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument("--zip"); ap.add_argument("--check", action="store_true"); a = ap.parse_args()
    out = config.RAW / "legiscan"; out.mkdir(parents=True, exist_ok=True)
    if a.check and (out / "bills.json").exists() and not a.zip:
        sys.exit(0 if check(json.loads((out / "bills.json").read_text(encoding="utf-8"))) else 1)
    ds = _load_members(zipfile.ZipFile(a.zip)) if a.zip else download_via_api()
    bills, people, votes, unmapped = convert(ds)
    for name, obj in (("bills", bills), ("people", people), ("votes", votes)):
        (out / f"{name}.json").write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    kinds = {}
    for n in bills: kinds[re.sub(r"\d+$", "", n)] = kinds.get(re.sub(r"\d+$", "", n), 0) + 1
    print(f"legiscan: {len(ds['bill'])} items in -> bills={len(bills)} people={len(people)} roll_calls={len(votes)} "
          f"unmapped={len(unmapped)}{' ' + str(unmapped[:10]) if unmapped else ''}; by prefix {kinds}")
    if a.check:
        sys.exit(0 if check(bills) else 1)

if __name__ == "__main__":
    main()
