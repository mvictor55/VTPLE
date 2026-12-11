"""
A summary for each bill, from the Legislature's own documents (static PDFs, 3 s apart).

    python -m pipeline.billtext            # every parsed bill; resumable
    python -m pipeline.billtext H.955

Vermont bills have no Revisor summary. In order of preference:
  1. the Legislative Counsel "Act Summary" (ACTS/ACT{n}/ACT{n} Act Summary.pdf) when the bill became law;
  2. the "Statement of purpose of bill as introduced" paragraph on page 1 of the As Introduced PDF.
Resolutions have neither; their title is their summary.

Output: pipeline/raw/billtext/summaries.json  {BILL: {summary, source, url, official}}
"""
import json, re, sys
from . import config, fetch
from .pdftext import pdf_to_text

OUT = config.RAW / "billtext"

# Running page headers and footers, removed with the blank lines around them so a paragraph
# that crosses a page break stays one paragraph:
#   bill:  "BILL AS INTRODUCED H.107" / "2025 Page 2 of 6" / "VT LEG #379563 v.1"
#   act:   "Act No. 54 Page 2 of 2" / "2025" / "VT LEG #390148 v.5"
PAGE_FURNITURE = re.compile(r"\n[ \t]*(?:BILL AS INTRODUCED[^\n]*\n[ \t]*\d{4}[ \t]+Page \d+ of \d+"
                            r"|Act No\. [\w-]+[ \t]+Page \d+ of \d+[ \t]*\n[ \t]*\d{4})[ \t]*\n(?:[ \t]*\n)*(?:[ \t]*VT LEG #[^\n]*\n)?")

def _unpage(t: str) -> str:
    return PAGE_FURNITURE.sub("\n", "\n" + t.replace("\r", ""))

def _clean(t: str) -> str:
    t = _unpage(t)
    t = re.sub(r"(?m)^\s*(VT LEG #\S+.*|Page \d+ of \d+|\d+)\s*$", "", t)   # page footers and line numbers
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()

def statement_of_purpose(text: str) -> str | None:
    t = re.sub(r"(?m)^\s*\d{1,2}\s+", "", _unpage(text))          # line numbers at the start of each line
    t = re.sub(r"(?m)\s+\d{1,2}\s*$", "", t)              # ... or at the end (H.381)
    m = re.search(r"statement of purpose(?: of bill as introduced)?\s*:?\s*(.+?)(?=\n\s*\n|An act relating to|It is hereby enacted|\Z)", t, re.I | re.S)
    if not m:
        return None
    s = re.sub(r"\s+", " ", m.group(1)).strip()
    return s if len(s) > 20 else None

def act_summary(text: str) -> str | None:
    t = _clean(text)
    paras = [re.sub(r"\s*\n\s*", " ", p).strip() for p in re.split(r"\n\s*\n", t)]
    paras = [p for p in paras if len(p) > 40 and not re.match(r"^(this (act )?summary|disclaimer|prepared by|vt leg)", p, re.I)]
    # "Act No. 170 (H.955). An act relating to … Subjects: …" repeats the page header; start at "This act …"
    if paras and re.match(r"^Act No\.", paras[0]):
        m = re.search(r"\bTh(?:is|e) act\b", paras[0])
        paras[0] = paras[0][m.start():] if m else paras[0]
    return "\n\n".join(paras) if paras else None

def _pdf_text(url: str, name: str) -> str:
    tp = OUT / "text" / f"{name}.txt"
    if tp.exists():
        return tp.read_text(encoding="utf-8")
    pdf = fetch.get(url, binary=True, cache=False)
    pp = OUT / "text" / f"{name}.pdf"; pp.write_bytes(pdf)
    text = pdf_to_text(pp, layout=False); pp.unlink(missing_ok=True)
    tp.write_text(text, encoding="utf-8")
    return text

def run(only=None):
    (OUT / "text").mkdir(parents=True, exist_ok=True)
    sp = OUT / "summaries.json"
    out = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    files = [config.RAW / "bills" / f"{b}.json" for b in only] if only else sorted((config.RAW / "bills").glob("*.json"))
    n = hits = 0
    for f in files:
        b = json.loads(f.read_text(encoding="utf-8"))
        key = b["bill"]
        if b.get("missing") or not re.match(r"^[HS]\.\d", key):
            continue
        if key in out and out[key].get("summary") and not only:
            hits += 1; continue
        rec = None
        try:
            if b.get("act_summary_url"):
                s = act_summary(_pdf_text(b["act_summary_url"], f"{key}_act_summary"))
                if s: rec = {"summary": s, "source": f"Act Summary (Act {b.get('act_number')}), Office of Legislative Counsel", "url": b["act_summary_url"], "official": True}
            if not rec and b.get("introduced_url"):
                s = statement_of_purpose(_pdf_text(b["introduced_url"], f"{key}_introduced"))
                if s: rec = {"summary": s, "source": "Statement of purpose of bill as introduced", "url": b["introduced_url"], "official": True}
        except fetch.Disallowed as e:
            rec = {"error": str(e)}
        except Exception as e:
            if isinstance(e, SystemExit): raise
            rec = {"error": str(e)[:150]}
        out[key] = rec or {"summary": None}
        n += 1
        if n % 25 == 0:
            sp.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8"); print(f"  {n} bills", flush=True)
        if only:
            print(key, json.dumps(out[key], ensure_ascii=False)[:1500])
    sp.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    ok = sum(1 for v in out.values() if v.get("summary"))
    print(f"billtext: rows in {len(files)}, processed {n}, cache hits {hits}, summaries {ok} of {len(out)}")

if __name__ == "__main__":
    run(sys.argv[1:] or None)
