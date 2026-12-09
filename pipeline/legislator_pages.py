"""
Derived per-legislator and per-committee files (the "pages" step; run after build).

    python -m pipeline.legislator_pages

  site/data/legislators/{PersonID}.json  {"votes": [...]}  every roll call the member is recorded on,
                                         with the tally, newest first
  site/data/committees/{id}.json         {"bills": [{bill, witnesses, documents}], "meetings": [...]}
                                         bills heard with this committee's witness and document counts,
                                         and its meetings on those bills by date
No requests; reads site/data/bills/*.json written by pipeline.build.
"""
import json, shutil, stat, os
from . import config

def _rm(func, path, exc):
    os.chmod(path, stat.S_IWRITE); func(path)

def run():
    bdir = config.OUT / "bills"
    if not (bdir / "index.json").exists():
        raise SystemExit("pages: run `python run.py build` first")
    for sub in ("legislators", "committees"):
        if (config.OUT / sub).exists(): shutil.rmtree(config.OUT / sub, onerror=_rm)
    votes, coms = {}, {}
    files = [p for p in bdir.glob("*.json") if p.name != "index.json"]
    for p in files:
        b = json.loads(p.read_text(encoding="utf-8"))
        for r in b.get("roll_calls", []):
            for v in r.get("votes", []):
                votes.setdefault(v["id"], []).append({"bill": b["bill"], "date": r["date"], "chamber": r["chamber"], "title": b["title"],
                    "motion": r["motion"], "vote": v["vote"], "yea": r["yea"], "nay": r["nay"], "result": r["result"]})
        for code in b.get("committees_heard_in", []):
            c = coms.setdefault(code, {"bills": [], "meetings": []})
            c["bills"].append({"bill": b["bill"], "witnesses": sum(1 for w in b.get("witnesses", []) if w["committee"] == code),
                               "documents": sum(1 for d in b.get("documents", []) if d["committee"] == code)})
        for m in b.get("meetings", []):
            for code in m.get("committee_codes") or []:
                if code and code != "conference":
                    coms.setdefault(code, {"bills": [], "meetings": []})["meetings"].append({**{k: m[k] for k in ("date", "time", "topic")}, "bill": b["bill"], "witnesses": len(m.get("witnesses", []))})
    for pid, vs in votes.items():
        if pid.startswith("ls-"): continue
        vs.sort(key=lambda v: v["date"] or "", reverse=True)
        out = config.OUT / "legislators" / f"{pid}.json"; out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"votes": vs}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for code, c in coms.items():
        c["bills"].sort(key=lambda x: -x["witnesses"]); c["meetings"].sort(key=lambda m: (m["date"], m["time"] or ""))
        out = config.OUT / "committees" / f"{code}.json"; out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(c, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"pages: rows in {len(files)} bill files -> {len([p for p in votes if not p.startswith('ls-')])} legislator files, {len(coms)} committee files")

if __name__ == "__main__":
    run()
