"""
Vermont vocabulary: LegiScan actions -> the status the site shows, and position inference
from document text.

Statuses the site understands: enacted, vetoed, held, died, withdrawn, pending.
The display label follows VTPLE-BRIEF.md: Introduced -> In committee -> Reported by committee ->
Passed House / Passed Senate -> Proposal of amendment -> Committee of Conference -> Passed both
chambers -> Delivered to Governor -> Signed (Act N) / Became law without signature / Vetoed ->
Veto overridden / Veto sustained. After sine die, a bill with no action after referral "Died in
committee"; anything else unfinished "Died at adjournment". Vermont bills do not carry over.

Action wording below was taken from the 2025-2026 LegiScan dataset (Dec 9, 2026), e.g.
"Signed by Governor on June 18, 2026", "Allowed to become law without the signature of the
Governor on June 5, 2025", "Vetoed by the Governor on May 28, 2026", "Veto of the Governor
sustained by a vote of ...", "Delivered to the Governor on June 12, 2026",
"Committee of Conference report adopted", "Read and adopted in concurrence".
"""
import re
from datetime import datetime
from . import config

SESSION_ENDED = True   # the 2025-2026 biennium adjourned sine die; set False while a session is running

def _any(acts, pat):
    return [a for a in acts if re.search(pat, a["action"] or "", re.I)]

def _act(n):
    return f" (Act {n})" if n else ""

def _when(h: dict) -> str | None:
    """The date a governor action states ("Signed by Governor on March 31, 2025"). LegiScan dates the
    row by the journal that recorded it, often days off, so the stated date wins when there is one."""
    m = re.search(r"\bon (\w+ \d{1,2}, \d{4})", h["action"] or "")
    try: return datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat() if m else h["date"]
    except ValueError: return h["date"]

def derive_status(history: list[dict], bill: str, act_number: str | None = None) -> tuple[str, str, str | None]:
    """(status, label, date of that status) from LegiScan's action history (oldest first)."""
    acts = [h for h in history if h.get("action")]
    if not acts:
        return ("died" if SESSION_ENDED else "pending"), ("Died in committee" if SESSION_ENDED else "Introduced"), None
    last = lambda pat: (_any(acts, pat) or [None])[-1]
    is_res = not re.match(r"^[HS]\.\d", bill)   # resolutions and proposals
    if (h := last(r"allowed to become law without|became law without")):
        return "enacted", f"Became law without signature{_act(act_number)}", _when(h)
    if (v := last(r"vetoed|governor.s veto")):
        if (h := last(r"veto (of the governor )?(was )?sustained|sustain(ed)? the (governor.s )?veto")):
            return "vetoed", "Veto sustained", h["date"]
        if act_number or last(r"overrid|passed,? notwithstanding the governor"):
            return "enacted", f"Veto overridden{_act(act_number)}", v["date"]
        return "vetoed", "Vetoed", _when(v)
    if (h := last(r"signed by (the )?governor|governor approved")):
        return "enacted", f"Signed by Governor{_act(act_number)}", _when(h)
    if is_res:
        if (h := last(r"adopted in concurrence|read and adopted in concurrence|adopted in concurrence per joint rule")):
            return "enacted", "Adopted by both chambers", h["date"]
        if (h := last(r"\badopted\b|read (&|and) adopted")) and re.match(r"^[HS]\.R\.", bill):
            return "enacted", "Adopted", h["date"]
    if (h := last(r"delivered to (the )?governor")):
        return "held", "Delivered to Governor", _when(h)
    end = "Died at adjournment" if SESSION_ENDED else None
    stage = None
    if last(r"as passed by (senate and house|house and senate)|passed in concurrence(?! with proposal)|proposal of amendment concurred in|conference (committee )?report adopted|report of committee of conference adopted|adopted in concurrence"):
        stage = "Passed both chambers"
    elif last(r"committee of conference"):
        stage = "Committee of Conference"
    elif last(r"proposal of amendment"):
        stage = "Proposal of amendment"
    elif last(r"read (third|3rd) time (&|and) (passed|adopted)|passed in concurrence|^passed$"):
        chambers = {h["chamber"] for h in _any(acts, r"read (third|3rd) time (&|and) (passed|adopted)|passed in concurrence|^passed$")}
        stage = "Passed House" if chambers == {"H"} else "Passed Senate" if chambers == {"S"} else "Passed both chambers"
    elif last(r"favorable report|report of committee|recommendation of amendment by committee|proposal of amendment by committee|committee bill for second reading|unfavorable report"):
        stage = "Reported by committee"
    elif last(r"referred to (the )?committee|& referred|and referred"):
        stage = "In committee"
    if SESSION_ENDED:
        if stage in (None, "In committee"):
            return "died", "Died in committee", acts[-1]["date"]
        return "died", f"{end} ({stage[0].lower() + stage[1:] if stage != 'Committee of Conference' else stage})" if stage != "Passed both chambers" else end, acts[-1]["date"]
    return "pending", stage or "Introduced", acts[-1]["date"]

# ---- positions, inferred from document text only (always position_source "inferred") ----
_BILL = r"(?:[hs]\.?\s?\d{1,4}|j\.?r\.?[hs]\.?\s?\d+|bill|legislation|proposal)"
POSITION_TEXT_PATTERNS = [
    (rf"\bplease (support|pass|fund)\b|\b(we|i) (strongly |fully )?support {_BILL}\b|\b(we|i) (strongly |fully )?support (this|the) (bill|legislation|proposal)\b|\bin (strong |full )?support of {_BILL}\b|\btestifying in support\b|\burge (you|the committee) to (support|pass|advance)\b", "support"),
    (rf"\bplease (oppose|reject|vote no|vote against)\b|\b(we|i) (strongly )?oppose {_BILL}\b|\b(we|i) (strongly )?oppose (this|the) (bill|legislation|proposal)\b|\bin (strong )?opposition to {_BILL}\b|\btestifying (in opposition|against)\b|\burge (you|the committee) to (oppose|reject|vote against)\b", "oppose"),
    (r"\bneither for nor against\b|\btestifying neither\b|\bneither in support nor in opposition\b", "neutral"),
]

def infer_position(text: str | None) -> str | None:
    """Best-effort reading of the opening and the closing ask. Callers label it position_source
    'inferred'; Vermont records no position, so nothing here is ever shown as stated."""
    if not text:
        return None
    head = text.lower() if len(text) <= 2300 else (text[:1500] + " \n " + text[-800:]).lower()
    head = re.sub(r"\s+", " ", head)
    hits = {}
    for pat, pos in POSITION_TEXT_PATTERNS:
        m = re.search(pat, head)
        if m:
            hits[pos] = min(hits.get(pos, 10**9), m.start())
    if not hits:
        return None
    best = sorted(hits.items(), key=lambda kv: kv[1])
    if len(best) > 1 and best[0][1] == best[1][1]:
        return None
    return best[0][0]

# ---- Record of Action tallies ("8-3-0") ----
def record_of_action_tally(text: str | None) -> dict | None:
    """A committee vote from a Record of Action document, when the pattern is clear: a single
    'Vote: 8-3-0' style tally (yes-no-absent). Otherwise None, and the site shows the document."""
    if not text:
        return None
    found = re.findall(r"\bvote[sd]?\b[^0-9\n]{0,40}(\d{1,2})\s*-\s*(\d{1,2})\s*-\s*(\d{1,2})\b", text, re.I)
    if len(set(found)) != 1:
        return None
    y, n, a = (int(x) for x in found[0])
    return {"yes": y, "no": n, "absent": a}
