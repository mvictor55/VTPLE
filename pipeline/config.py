"""
VT-PLE data pipeline: configuration and the URL patterns we rely on.

Every session identifier lives here and nowhere else. In January 2027 the
pipeline is re-pointed to the 2027–2028 biennium by changing SESSION ("2028"),
LEGISCAN_SESSION and the two labels below.
"""
from pathlib import Path

# The Legislature labels the 2025–2026 biennium "2026" in every URL.
SESSION = "2026"
LEGISCAN_STATE = "VT"
LEGISCAN_SESSION = "2025-2026 Session"   # as getDatasetList names it (checked Dec 9, 2026)
LEGISLATURE_LABEL = "2025–2026 Vermont General Assembly"
YEARS = "2025–2026"

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "pipeline" / "raw"       # cached downloads (gitignored)
OUT = ROOT / "site" / "data"          # what the site reads

BASE = "https://legislature.vermont.gov"

# ---- robots.txt (Matt's decision, Dec 9, 2026: honor it; do not lower these numbers) ----
ROBOTS_URL = BASE + "/robots.txt"
# The Disallow lines robots.txt had on Nov 7, 2026. Every run re-reads robots.txt; if its
# Disallow list or Crawl-delay differs from this, the run stops so Matt can review.
ROBOTS_EXPECTED_DISALLOW = [
    "/bill/loadBillDetailedStatus/",
    "/bill/loadBillRollCalls/",
    "/bill/loadBillRollCallDetails/",
    "/bill/loadBillsIntroduced/",
]
ROBOTS_EXPECTED_CRAWL_DELAY = 30
DYNAMIC_DELAY_SECONDS = 30     # between requests to dynamic pages on legislature.vermont.gov
STATIC_DELAY_SECONDS = 3       # between static files under /Documents/
STATIC_PREFIXES = ("/Documents/",)

# ---- legislature.vermont.gov patterns ----
PEOPLE_ALL = BASE + "/people/loadAll/{session}"                          # roster JSON (verified)
COMMITTEE_LIST = BASE + "/committee/list/{session}"
COMMITTEE_DETAIL = BASE + "/committee/detail/{session}/{id}"
COMMITTEE_DOCS = BASE + "/committee/document/{session}/{id}/Bill"        # per-committee list of bill folders
COMMITTEE_DOC_FOLDER = BASE + "/committee/document/{session}/{id}/Bill/{folder}"
COMMITTEE_AGENDA = BASE + "/committee/agenda/{session}/{id}"
BILL_STATUS = BASE + "/bill/status/{session}/{bill}"
BILL_WITNESSES = BASE + "/bill/print/{session}/{bill}/witnesses"
BILL_MEETINGS = BASE + "/bill/print/{session}/{bill}/meetings"
BILL_CONFERENCE = BASE + "/bill/print/{session}/{bill}/conference"

# Committees of reference for 2026 (ids verified Nov 7, 2026). Ethics and harassment
# panels (324, 326, 335, 340, 346) and LCAR (39) are not committees of reference.
HOUSE_COMMITTEES = {8: "Agriculture, Food Resiliency & Forestry", 9: "Appropriations", 10: "Education",
    11: "Commerce & Economic Development", 12: "Environment", 13: "General & Housing",
    14: "Government Operations & Military Affairs", 15: "Health Care", 16: "Human Services",
    17: "Corrections & Institutions", 18: "Judiciary", 19: "Energy & Digital Infrastructure",
    20: "Transportation", 21: "Ways & Means", 48: "Rules"}
SENATE_COMMITTEES = {22: "Agriculture", 23: "Appropriations", 24: "Education", 25: "Finance",
    26: "Government Operations", 27: "Health & Welfare", 28: "Institutions", 29: "Judiciary",
    30: "Natural Resources & Energy", 31: "Transportation",
    32: "Economic Development, Housing & General Affairs", 49: "Rules"}
COMMITTEES = {**{i: ("House", n) for i, n in HOUSE_COMMITTEES.items()},
              **{i: ("Senate", n) for i, n in SENATE_COMMITTEES.items()}}

# Committee document subfolders, by the name the folder pages show -> folder_type.
# Seen on Dec 9, 2026 (first-run check 4, House Education, H.37 and H.955): the first three.
# The others are the names the brief recorded; any unseen name becomes a slug of itself.
# PDF paths were seen as /Documents/2026/Workgroups/... (the brief also noted "WorkGroups").
FOLDER_TYPES = {
    "Drafts, Amendments, and Legal Documents": "drafts",
    "Witness Documents": "witness_documents",
    "Committee of Conference": "conference",
    "Witness Testimony": "witness_testimony",
    "Reports": "reports",
}

# ---- privacy (VTPLE-BRIEF.md: drop before anything is written to disk, raw cache included) ----
# Every Home* and Mailing* field and HomeEmail are dropped. Only these fields are kept.
ROSTER_KEEP = ["PersonID", "Title", "FirstName", "MI", "LastName", "Party", "District", "Town", "Email"]
OFFICIAL_EMAIL_DOMAINS = ("@vtleg.gov", "leg.state.vt.us")

# ---- LegiScan (free API key in .env; datasets are CC BY 4.0) ----
LEGISCAN_API = "https://api.legiscan.com/?key={key}&op={op}"

USER_AGENT = "VT-PLE data pipeline (civic, non-commercial, read-only public record)"
