"""
Run the VT-PLE pipeline in order (Windows, macOS, Linux).
    python run.py              # every default step
    python run.py rosters      # one step by name
Every step caches what it fetched and resumes after an interruption: run the same
command again. crawl_bills and documents take many hours (30 s between dynamic pages,
per robots.txt); run them in a plain PowerShell window, not inside Claude Code.
"""
import os, subprocess, sys
from pathlib import Path

PY = sys.executable
STEPS = [
    ("legiscan",    [PY, "-m", "pipeline.legiscan"]),          # bill list, sponsors, actions, roll calls, text links
    ("rosters",     [PY, "-m", "pipeline.rosters"]),           # /people/loadAll (privacy drop list) + committee pages
    ("crawl_bills", [PY, "-m", "pipeline.crawl_bills"]),       # /bill/status pages, 30 s apart, resumable (~14 h)
    ("bills",       [PY, "-m", "pipeline.bills"]),             # parse status pages: sponsors, versions, Act, fiscal notes, conference, folders
    ("billtext",    [PY, "-m", "pipeline.billtext"]),          # Act Summary, else statement of purpose from the As Introduced PDF
    ("witnesses",   [PY, "-m", "pipeline.witnesses"]),         # witness lists by committee, with dates from the meeting list
    ("documents",   [PY, "-m", "pipeline.documents"]),         # committee document folders + PDFs + text; multi-day
    ("build",       [PY, "-m", "pipeline.build"]),             # -> site/data
    ("pages",       [PY, "-m", "pipeline.legislator_pages"]),  # per-legislator votes, per-committee bills and meetings
    # Maine phase-2 modules, kept as reference for Vermont's phase 2; not in DEFAULT_STEPS.
    ("profiles",    [PY, "-m", "pipeline.profiles"]),
    ("lobbying",    [PY, "-m", "pipeline.lobbying", "build"]),
    ("finance",     [PY, "-m", "pipeline.finance", "2024"]),
    ("districts",   [PY, "-m", "pipeline.districts"]),
    ("synthesis",   [PY, "-m", "pipeline.synthesis", "build"]),
]
DEFAULT_STEPS = ["legiscan", "rosters", "crawl_bills", "bills", "billtext", "witnesses", "documents", "build", "pages"]

def main():
    only = sys.argv[1:] or DEFAULT_STEPS
    unknown = [s for s in only if s not in dict(STEPS)]
    if unknown:
        sys.exit(f"unknown step(s): {', '.join(unknown)}. Steps: {', '.join(n for n, _ in STEPS)}")
    root = Path(__file__).resolve().parent
    for name, cmd in STEPS:
        if name not in only:
            continue
        print(f"\n=== {name}: {' '.join(cmd[1:])} ===", flush=True)
        r = subprocess.run(cmd, cwd=root, env={**os.environ, "PYTHONUTF8": "1"})
        if r.returncode != 0:
            sys.exit(f"step '{name}' failed (exit {r.returncode}); fix it and re-run: python run.py {name}")
    print("\nDone." + (" Deploy the site/ folder." if "build" in only else ""))

if __name__ == "__main__":
    main()
