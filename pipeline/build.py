"""
Merge every raw source into the JSON the site reads (site/data/).

Inputs (each optional; the build uses what exists):
  raw/legiscan/{bills,people,votes}.json   pipeline.legiscan
  raw/rosters/rosters.json                 pipeline.rosters (already privacy-filtered)
  raw/bills/{BILL}.json                    pipeline.bills (status pages)
  raw/witnesses/{BILL}.json                pipeline.witnesses
  raw/billtext/summaries.json              pipeline.billtext
  raw/documents/index.json + text/*.txt    pipeline.documents
Outputs:
  meta.json (only "counts" and "generated_at" are written; every other key is hand-maintained),
  committees.json, legislators.json, bills/index.json, bills/{BILL}.json,
  testimony/index.json, testimony/{BILL}.json
"""
import json, re, shutil, stat, os, sys, unicodedata
from collections import Counter
from datetime import date
from pathlib import Path
from . import config
from .bills import committee_code
from .normalize import derive_status
from .witnesses import norm_name

R = config.RAW
LEGISLATOR_FIELDS = ["id", "name", "chamber", "party", "district", "town", "email", "current", "left_reason",
                     "served_until", "url", "committees", "role"]
PRIVATE = re.compile(r"^(home|mailing|work)", re.I)
MAX_TEXT = 120_000   # characters of extracted text kept per document

def _load(p: Path, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default

def _rm(func, path, exc):
    os.chmod(path, stat.S_IWRITE); func(path)

def _write(p: Path, obj, indent=None):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":")), encoding="utf-8")

def _ascii(s): return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()

def legiscan_to_person(ls_people: dict, roster: list[dict]) -> dict:
    """LegiScan people_id -> roster PersonID, by chamber + last name (+ first name when needed)."""
    out = {}
    for lid, p in ls_people.items():
        if p.get("committee_sponsor"):
            continue
        last = _ascii(p.get("last")); first = _ascii(p.get("first"))
        cands = [r for r in roster if r["chamber"] == p["chamber"] and _ascii(r["last"]) == last]
        if len(cands) > 1:
            cands = [r for r in cands if _ascii(r["first"])[:3] == first[:3]] or cands
        if len(cands) > 1:
            cands = [r for r in cands if r["current"]] or cands
        if len(cands) == 1:
            out[lid] = cands[0]["id"]
    return out

def referral_code(r: dict) -> str | None:
    ch = {"H": "House", "S": "Senate"}.get(r.get("chamber"), r.get("chamber"))
    return committee_code(f"{ch} Committee on {r.get('name') or ''}")

def run():
    if not (R / "legiscan" / "bills.json").exists():
        sys.exit("build: run `python run.py legiscan` first")
    ls_bills = _load(R / "legiscan" / "bills.json", {})
    ls_people = _load(R / "legiscan" / "people.json", {})
    ls_votes = _load(R / "legiscan" / "votes.json", {})
    rosters = _load(R / "rosters" / "rosters.json", {"people": [], "committees": []})
    summaries = _load(R / "billtext" / "summaries.json", {})
    docs_all = _load(R / "documents" / "index.json", [])
    roster = rosters["people"]
    ls2p = legiscan_to_person(ls_people, roster)

    # ---- committees and legislators
    committees = [{k: c[k] for k in ("code", "name", "chamber", "full_name", "url", "members")} for c in rosters["committees"]]
    seats = {}
    for c in committees:
        for m in c["members"]:
            seats.setdefault(m["id"], []).append({"code": c["code"], "role": m["role"]})
    legislators = []
    for p in roster:
        row = {**{k: p.get(k) for k in LEGISLATOR_FIELDS if k in p}, "committees": seats.get(p["id"], [])}
        legislators.append({k: row.get(k) for k in LEGISLATOR_FIELDS if k in row})
    leg_ids = {l["id"] for l in legislators}

    # ---- documents by bill
    docs_by_bill = {}
    for d in docs_all:
        if d.get("bill"):
            docs_by_bill.setdefault(d["bill"], []).append(d)

    out_bills, index, tindex, n_w = {}, [], [], 0
    for key, lb in ls_bills.items():
        sp = _load(R / "bills" / f"{key}.json", {})
        if sp.get("missing"): sp = {}
        wp = _load(R / "witnesses" / f"{key}.json", {"witnesses": [], "meetings": []})
        act = sp.get("act_number")
        status, label, sdate = derive_status(lb["history"], key, act)
        # sponsors: the status page has PersonIDs; LegiScan is the fallback
        sponsors = sp.get("sponsors") or []
        lead = [s["id"] for s in sponsors if s["type"] == "lead" and s["id"] in leg_ids]
        cos = [s["id"] for s in sponsors if s["type"] == "cosponsor" and s["id"] in leg_ids]
        com_sp = next((s["committee"] for s in sponsors if s["type"] == "committee"), None)
        if not sponsors:
            ordered = sorted(lb["sponsors"], key=lambda s: s.get("order") or 99)
            lead = [ls2p[s["people_id"]] for s in ordered if s.get("type") == 1 and s["people_id"] in ls2p]
            cos = [ls2p[s["people_id"]] for s in ordered if s.get("type") != 1 and s["people_id"] in ls2p]
            if not lead and any(s.get("committee_sponsor") for s in ordered):
                cs = next(s for s in ordered if s.get("committee_sponsor"))
                com_sp = committee_code(f"{'House' if key.startswith('H') else 'Senate'} Committee on {cs['name']}")
        # witnesses and documents
        docs = docs_by_bill.get(key, [])
        witnesses = []
        for w in wp["witnesses"]:
            witnesses.append({"name": w["name"], "title": w["title"], "organization": w["organization"], "committee": w["committee"],
                              "date": (w["dates"] or [None])[0], "dates": w["dates"], "document_ids": []})
        for d in docs:
            if not d.get("witness"): continue
            k = norm_name(d["witness"])
            same = [w for w in witnesses if norm_name(w["name"]) == k]
            hit = next((w for w in same if w["committee"] == d["committee"]), None)
            if hit: hit["document_ids"].append(d["id"])
        heard = []
        # heard = a listed witness, a meeting, or submitted testimony; a document folder alone (often just the
        # bill's text) or a referral is not a hearing
        for c in [w["committee"] for w in witnesses] + [c for m in wp.get("meetings", []) for c in m["committee_codes"]] \
                + [d["committee"] for d in docs if d["folder_type"] in ("witness_testimony", "witness_documents")]:
            if c and c != "conference" and c not in heard: heard.append(c)
        referred = [c for c in (referral_code(r) for r in lb.get("referrals", [])) if c]
        texts = {}
        bdocs = []
        for d in docs:
            tp = R / "documents" / "text" / f"{d['id']}.txt"
            if d.get("text_available") and tp.exists():
                texts[d["id"]] = tp.read_text(encoding="utf-8")[:MAX_TEXT]
            bdocs.append({k: d.get(k) for k in ("id", "committee", "date", "label", "folder_label", "folder_type", "witness", "url",
                                                 "text_available", "position", "position_source", "tally") if d.get(k) is not None or k == "text_available"})
            assert d.get("position_source") in (None, "inferred"), f"{d['id']}: position_source {d.get('position_source')}"
            w = next((w for w in witnesses if d["id"] in w["document_ids"]), None)
            tindex.append({k: v for k, v in {"i": d["id"], "n": d.get("witness"), "o": w["organization"] if w else None, "d": d.get("date"),
                           "b": key, "c": d["committee"], "lb": d.get("label"), "u": d["url"],
                           "p": {"support": "s", "oppose": "o", "neutral": "n"}.get(d.get("position")),
                           "ps": d.get("position_source"), "x": 1 if d["id"] in texts else 0}.items() if v is not None})
        n_w += len(witnesses)
        positions = {k: sum(1 for d in docs if d.get("position") == k) for k in ("support", "neutral", "oppose")}
        summ = summaries.get(key) or {}
        conf = sp.get("conference")
        rolls = []
        for rid in lb["roll_call_ids"]:
            v = ls_votes.get(rid)
            if not v: continue
            rolls.append({"id": v["id"], "date": v["date"], "chamber": v["chamber"], "motion": v["motion"], "yea": v["yea"], "nay": v["nay"],
                          "result": v["result"], "url": v["url"],
                          "votes": [{"id": ls2p.get(x["people_id"], f"ls-{x['people_id']}"), "vote": x["vote"]} for x in v["votes"]]})
        rolls.sort(key=lambda r: (r["date"] or "", r["id"]))
        intro = next((h["date"] for h in lb["history"]), None)
        bill = {"bill": key, "title": sp.get("title") or lb["title"], "description": lb.get("description"),
                "sponsor_id": lead[0] if lead else None, "cosponsor_ids": lead[1:] + cos, "sponsor_committee": com_sp,
                "committees_heard_in": heard, "referred_to": referred,
                "status": status, "status_label": label, "final_disposition": {"label": label, "date": sdate},
                "act_number": act, "introduced": intro,
                "summary": {"text": summ["summary"], "source": summ.get("source"), "url": summ.get("url"), "official": summ.get("official", False)} if summ.get("summary") else {"text": lb.get("description") if lb.get("description") != lb.get("title") else None, "source": "LegiScan description" if lb.get("description") and lb.get("description") != lb.get("title") else None},
                "witnesses": witnesses, "documents": bdocs,
                "versions": sp.get("versions") or [{"label": t["type"], "url": t["url"]} for t in lb["texts"]],
                "fiscal_notes": [{"label": f["label"], "url": f["url"]} for f in sp.get("fiscal_notes", [])],
                "conference": {"house": conf["house"], "senate": conf["senate"], "url": conf.get("url")} if conf else None,
                "meetings": wp.get("meetings", []),
                "chamber_actions": [{"date": h["date"], "chamber": {"H": "House", "S": "Senate"}.get(h["chamber"], h["chamber"]), "action": h["action"]} for h in lb["history"]],
                "roll_calls": rolls,
                "amendments": [{"id": a["title"], "status": "Adopted" if a.get("adopted") else "", "url": a["url"]} for a in lb.get("amendments", [])],
                "tags": lb.get("subjects", []),
                "sources": [u for u in dict.fromkeys((sp.get("source") or config.BILL_STATUS.format(session=config.SESSION, bill=key), lb.get("url"))) if u]}
        out_bills[key] = (bill, texts)
        index.append({k: v for k, v in {"bill": key, "title": bill["title"], "sponsor_id": bill["sponsor_id"], "cosponsor_ids": bill["cosponsor_ids"] or None,
                      "sponsor_committee": com_sp, "committees": heard or None, "status": status, "status_label": label,
                      "final_date": sdate, "introduced": intro, "act_number": act, "witness_count": len(witnesses),
                      "committee_witnesses": dict(Counter(w["committee"] for w in witnesses if w["committee"])) or None,
                      "document_count": len(docs), "positions": positions if any(positions.values()) else None,
                      "tags": bill["tags"][:6] or None}.items() if v is not None})

    # ---- write (meta.json is merged, never replaced)
    for sub in ("bills", "testimony"):
        if (config.OUT / sub).exists(): shutil.rmtree(config.OUT / sub, onerror=_rm)
    for key, (bill, texts) in out_bills.items():
        _write(config.OUT / "bills" / f"{key}.json", bill)
        if texts: _write(config.OUT / "testimony" / f"{key}.json", texts)
    _write(config.OUT / "bills" / "index.json", index)
    _write(config.OUT / "testimony" / "index.json", tindex)
    _write(config.OUT / "committees.json", committees, indent=1)
    _write(config.OUT / "legislators.json", legislators, indent=1)
    mp = config.OUT / "meta.json"
    meta = _load(mp, {})
    cur = [l for l in legislators if l.get("current")]
    meta["counts"] = {"bills_loaded": len(index), "bills_introduced": len(ls_bills), "legislators": len(cur),
                      "house": sum(l["chamber"] == "House" for l in cur), "senate": sum(l["chamber"] == "Senate" for l in cur),
                      "former": len(legislators) - len(cur), "committees": len(committees), "witnesses": n_w, "witness_people": len({norm_name(w["name"]) for b, _ in out_bills.values() for w in b["witnesses"]}),
                      "documents": len(tindex),
                      "summaries": sum(1 for k in out_bills if (summaries.get(k) or {}).get("summary"))}
    meta["generated_at"] = date.today().isoformat()
    _write(mp, meta, indent=1)
    # privacy tripwire: no home/mailing/work field anywhere in what we wrote about people
    for l in legislators:
        bad = [k for k in l if PRIVATE.match(k) or k == "HomeEmail"]
        if bad: sys.exit(f"build: private fields {bad} in legislators.json")
    print(f"build: rows in {len(ls_bills)} bills, {len(roster)} people, {len(docs_all)} documents -> "
          f"{len(index)} bill files, {len(legislators)} legislators, {len(committees)} committees, "
          f"{n_w} witnesses, {len(tindex)} documents ({sum(1 for t in tindex if t.get('x'))} with text); "
          f"LegiScan people matched to roster {len(ls2p)}/{sum(1 for p in ls_people.values() if not p.get('committee_sponsor'))}")

if __name__ == "__main__":
    run()
