"""
Committee documents: every file in every committee's bill folders, with its text.

    python -m pipeline.documents                     # all stages, resumable (multi-day)
    python -m pipeline.documents --stage list        # committee folder lists only
    python -m pipeline.documents --stage walk        # bill folders and their subfolders
    python -m pipeline.documents --stage pdf         # download PDFs (3 s apart) and extract text
    python -m pipeline.documents --stage index       # write pipeline/raw/documents/index.json (no requests)
    python -m pipeline.documents --committee 10 --limit 5

Structure (verified Dec 9, 2026 on House Education, id 10):
  /committee/document/2026/{cid}/Bill            li.folder links "H.37 - An act …" -> /Bill/{folder};
                                                 draft folders are named like "26-0768 - An act …"
  /committee/document/2026/{cid}/Bill/{folder}   li.folder subfolders ("Drafts, Amendments, and Legal
                                                 Documents", "Witness Documents", "Committee of Conference", …)
                                                 and li.date "Tuesday, May 26, 2026" > li.file: <a href=PDF>
                                                 "H.955: Label"</a> followed by the witness name
  PDFs: /Documents/2026/Workgroups/{Committee}/Bills/{BILL}/{Folder}/{BILL}~{Witness}~{Label}~{M-D-YYYY}.pdf
Folder pages are dynamic (30 s apart); files under /Documents/ are static (3 s apart). PDFs are deleted
once their text is saved. OCR is off: a scanned PDF gets text_available false and a link.

Draft folders are mapped to a bill when the draft's title matches exactly one bill's title
(mapped_by "title"); otherwise the documents stay under the draft number.
"""
import hashlib, json, re, sys, time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse
import requests
from bs4 import BeautifulSoup
from . import config, fetch
from .normalize import infer_position, record_of_action_tally
from .pdftext import pdf_to_text

D = config.RAW / "documents"
BILL_RE = re.compile(r"^((?:H|S|PR|J\.R\.[HS]|[HS]\.C\.R|[HS]\.R)\.\d+)\b")
DRAFT_RE = re.compile(r"^(\d{2}-\d{4})\b")

def _t(el): return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).replace(" Opens in a new window", "").strip() if el else ""
def _abs(h): return h if h.startswith("http") else config.BASE + "/" + h.lstrip("/")
def doc_id(url: str) -> str: return hashlib.sha1(url.encode()).hexdigest()[:12]

def folder_type(name: str) -> str:
    return config.FOLDER_TYPES.get(name) or re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_") or "other"

def _date(s):
    try: return datetime.strptime(re.sub(r"\s+", " ", s).strip(), "%A, %B %d, %Y").date().isoformat()
    except ValueError: return None

# ---- stage 1: committee folder lists ----
def list_committee(cid: int) -> list[dict]:
    p = D / "committees" / f"{cid}.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    try:
        s = BeautifulSoup(fetch.get(config.COMMITTEE_DOCS.format(session=config.SESSION, id=cid)), "lxml")
    except requests.HTTPError as e:   # one bad page must not end a multi-day run; not saved, so the next run retries it
        print(f"documents/list: committee {cid} skipped: {e}", flush=True); return []
    out = []
    for a in s.select("li.folder a[href]"):
        m = re.search(r"/Bill/(\d+)", a["href"]); lab = _t(a)
        if not m: continue
        b, dr = BILL_RE.match(lab), DRAFT_RE.match(lab)
        out.append({"committee": str(cid), "folder": m.group(1), "label": lab,
                    "bill": b.group(1) if b else None, "draft": dr.group(1) if dr else None,
                    "title": lab.split(" - ", 1)[1].strip() if " - " in lab else None})
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return out

# ---- stage 2: folders ----
def parse_folder(html: str) -> dict:
    s = BeautifulSoup(html, "lxml")
    path = next((_t(li) for li in s.select("li.open-folder")), None)
    subs = [{"name": _t(a), "folder": re.search(r"/Bill/(\d+)", a["href"]).group(1)} for a in s.select("li.folder a[href]") if re.search(r"/Bill/(\d+)", a["href"])]
    files = []
    for d in s.select("li.date"):
        day = _date("".join(d.find_all(string=True, recursive=False)))
        for f in d.select("li.file"):
            a = f.find("a", href=True)
            if not a: continue
            label = _t(a)
            witness = re.sub(r"\s+", " ", f.get_text(" ", strip=True)).replace(" Opens in a new window", "")
            witness = witness[len(label):].strip() if witness.startswith(label) else witness.replace(label, "", 1).strip()
            files.append({"date": day, "label": re.sub(r"^\S+?:\s+", "", label) if BILL_RE.match(label) or DRAFT_RE.match(label) else label,
                          "witness": witness or None, "url": _abs(a["href"])})
    return {"path": path, "subfolders": subs, "files": files}

def walk_folder(cid: str, folder: str, depth=0) -> int:
    p = D / "folders" / cid / f"{folder}.json"
    if p.exists():
        d = json.loads(p.read_text(encoding="utf-8")); n = 0
    else:
        try:
            d = parse_folder(fetch.get(config.COMMITTEE_DOC_FOLDER.format(session=config.SESSION, id=cid, folder=folder), cache=False)); n = 1
        except requests.HTTPError as e:
            print(f"documents/walk: folder {cid}/{folder} skipped: {e}", flush=True); return 0
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    if depth < 3:
        for sub in d["subfolders"]:
            n += walk_folder(cid, sub["folder"], depth + 1)
    return n

def _folders_from_status() -> list[dict]:
    """Bill folders linked from crawled status pages, in case a committee's list omits one."""
    out = []
    for f in (config.RAW / "bills").glob("*.json"):
        b = json.loads(f.read_text(encoding="utf-8"))
        for x in b.get("document_folders", []):
            out.append({"committee": x["committee"], "folder": x["folder"], "label": b["bill"], "bill": b["bill"], "draft": None, "title": b.get("title")})
    return out

# ---- stage 3: PDFs -> text ----
def fetch_texts(entries: list[dict], limit=None):
    tdir = D / "text"; tdir.mkdir(parents=True, exist_ok=True)
    state_p = D / "text_state.json"
    state = json.loads(state_p.read_text(encoding="utf-8")) if state_p.exists() else {}
    todo = [e for e in entries if e["id"] not in state and urlparse(e["url"]).path.lower().endswith(".pdf")
            and urlparse(e["url"]).path.startswith(config.STATIC_PREFIXES) and fetch.allowed(e["url"])]
    if limit: todo = todo[:limit]
    print(f"documents/pdf: {len(todo)} PDFs to fetch, {len(state)} done (~{len(todo) * (config.STATIC_DELAY_SECONDS + 2) / 3600:.1f} h)", flush=True)
    for i, e in enumerate(todo, 1):
        try:
            pdf = fetch.get(e["url"], binary=True, cache=False)
            pp = tdir / f"{e['id']}.pdf"; pp.write_bytes(pdf)
            text = pdf_to_text(pp, layout=False); pp.unlink(missing_ok=True)
            if text.strip():
                (tdir / f"{e['id']}.txt").write_text(text, encoding="utf-8")
            state[e["id"]] = {"ok": True, "chars": len(text.strip())}
        except fetch.Disallowed:
            state[e["id"]] = {"ok": False, "error": "disallowed"}
        except Exception as ex:
            if isinstance(ex, SystemExit):
                state_p.write_text(json.dumps(state), encoding="utf-8"); raise
            state[e["id"]] = {"ok": False, "error": str(ex)[:120]}
        if i % 50 == 0 or i == len(todo):
            state_p.write_text(json.dumps(state), encoding="utf-8"); print(f"  {i}/{len(todo)} PDFs", flush=True)
    state_p.write_text(json.dumps(state), encoding="utf-8")

# ---- stage 4: index ----
def _bill_titles() -> dict:
    p = config.RAW / "legiscan" / "bills.json"
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower().replace("’", "'")).strip()
    if not p.exists(): return {}, norm
    by = {}
    for n, b in json.loads(p.read_text(encoding="utf-8")).items():
        by.setdefault(norm(b.get("title")), []).append(n)
    return {k: v[0] for k, v in by.items() if len(v) == 1}, norm

def entries() -> list[dict]:
    titles, norm = _bill_titles()
    out, seen = [], set()
    for lf in sorted((D / "committees").glob("*.json")):
        for bf in json.loads(lf.read_text(encoding="utf-8")) + [x for x in _folders_from_status() if x["committee"] == lf.stem]:
            bill, mapped = bf["bill"], None
            if not bill and bf.get("draft"):
                bill = titles.get(norm(bf.get("title"))); mapped = "title" if bill else None
            stack = [(bf["folder"], None)]
            while stack:
                fid, ftype = stack.pop()
                p = D / "folders" / bf["committee"] / f"{fid}.json"
                if not p.exists(): continue
                d = json.loads(p.read_text(encoding="utf-8"))
                stack += [(s["folder"], s["name"]) for s in d["subfolders"]]
                for f in d["files"]:
                    i = doc_id(f["url"])
                    if i in seen: continue
                    seen.add(i)
                    kind = "record_of_action" if re.search(r"record of action", f["label"] or "", re.I) else folder_type(ftype) if ftype else "bill_folder"
                    out.append({"id": i, "committee": bf["committee"], "bill": bill, "draft": bf.get("draft"), "mapped_by": mapped,
                                "folder_type": kind, "folder_label": ftype, "path": d["path"], **f})
    return out

def build_index():
    es = entries()
    state_p = D / "text_state.json"
    state = json.loads(state_p.read_text(encoding="utf-8")) if state_p.exists() else {}
    for e in es:
        tp = D / "text" / f"{e['id']}.txt"
        text = tp.read_text(encoding="utf-8") if tp.exists() else None
        e["text_available"] = bool(text and text.strip())
        e["text_fetched"] = e["id"] in state
        if text and e["folder_type"] in ("witness_testimony", "witness_documents"):
            pos = infer_position(text)
            if pos: e["position"], e["position_source"] = pos, "inferred"
        if text and e["folder_type"] == "record_of_action":
            e["tally"] = record_of_action_tally(text)
    (D / "index.json").write_text(json.dumps(es, indent=1, ensure_ascii=False), encoding="utf-8")
    by_type = {}
    for e in es: by_type[e["folder_type"]] = by_type.get(e["folder_type"], 0) + 1
    print(f"documents/index: {len(es)} documents on {len({e['bill'] or e['draft'] for e in es})} bills/drafts; "
          f"text {sum(e['text_available'] for e in es)}, inferred positions {sum(1 for e in es if e.get('position'))}; by folder {by_type}")
    return es

def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["list", "walk", "pdf", "index", "all"], default="all")
    ap.add_argument("--committee", type=int, nargs="*"); ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    cids = a.committee or list(config.COMMITTEES)
    if a.stage != "index":
        fetch.check_robots(verbose=True)
    if a.stage in ("list", "walk", "all"):
        for cid in cids:
            fl = list_committee(cid)
            print(f"documents/list: committee {cid}: {len(fl)} bill folders", flush=True)
    if a.stage in ("walk", "all"):
        for cid in cids:
            fl = list_committee(cid) + [x for x in _folders_from_status() if x["committee"] == str(cid)]
            done = {x["folder"] for x in fl if (D / "folders" / str(cid) / f"{x['folder']}.json").exists()}
            left = [x for x in {x["folder"]: x for x in fl}.values()]
            if a.limit: left = left[:a.limit]
            n = 0
            for x in left:
                n += walk_folder(str(cid), x["folder"])
            print(f"documents/walk: committee {cid}: {len(left)} bill folders, {n} pages fetched, {len(done)} already saved", flush=True)
    if a.stage in ("pdf", "all"):
        fetch_texts(entries(), a.limit)
    build_index()

if __name__ == "__main__":
    main()
