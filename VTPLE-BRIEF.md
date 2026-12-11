# VT-PLE build brief

VT-PLE is the Vermont Platform for Legislative Engagement: a free, nonpartisan,
read-only public record of the Vermont General Assembly, built the same way as
MEPLE (Maine). Same static site shell, same data-driven architecture, same
Netlify deploy, same attribution rules. The work here is a Vermont pipeline and
Vermont vocabulary, not a new site.

This file is the plan. Read all of it before writing code. When something in
the live record contradicts it, the live record wins; update this file and tell
Matt what changed.

Written Nov 7, 2026; revised Dec 9, 2026 with Matt's decisions, the current
shape of the MEPLE repo, and lessons from running the MEPLE build on Windows.

## Matt's decisions (Dec 9, 2026)

- **Crawl speed: honor robots.txt.** 30 seconds between requests to dynamic
  pages on legislature.vermont.gov; 3 seconds between static PDFs under
  `/Documents/`. Both numbers live in `pipeline/config.py`. Do not lower them.
- **Steward line: none for now.** `STEWARD_LINE` in `meta.json` is an empty
  string. When it is empty, the shell hides the steward line and the whole
  home-page steward card (`.steward` in MEPLE's `index.html`). Do not ship
  "A project of Partners in Democracy" or any other placeholder there. The
  About page attribution below still names MAPLE and Partners in Democracy as
  the source of the code; that is a credit, not a steward line.
- **Bill page leads with witnesses.** "Witnesses who testified" comes first,
  grouped by committee, with document links and inline text. Any inferred
  stance summary goes below the witness list, labeled as inferred with the
  asterisk caveat. No stance bar at the top of the page.

## What the live record showed (first-run checks, Dec 9, 2026)

Where these differ from the rest of this file, these win.

- robots.txt is unchanged: `Crawl-delay: 30` and the same four Disallow lines.
- `/people/loadAll/2026` returns 190 rows: the 180 current members (150 House, 30
  Senate) plus 10 who resigned, marked in `TerminationReason` ("Resigned March 16,
  2026"). Party is spelled out ("Democrat/Progressive", "Republican/Democrat"), not
  coded; rosters.py maps it to D, R, I, D/P, P/D, R/D. Besides the Home* and Mailing*
  fields there are Work* fields (WorkAddress1, WorkEmail, …); the keep list drops them
  too. No row has a `@vtleg.gov` or `leg.state.vt.us` address in `Email` (the 43
  non-blank ones are personal), so no email is published.
- The bill status page carries the whole witness list by committee (8 groups on
  H.955, Committee of Conference included), the full meeting list with each meeting's
  witnesses, the conference members (PersonID links), fiscal notes and the links to
  each committee's document folder for the bill. `witnesses.py` parses the saved
  status page, so `/bill/print/.../witnesses` is not fetched and the crawl is one page
  per bill.
- Committee document folders are two levels deep: the bill folder holds typed
  subfolders ("Drafts, Amendments, and Legal Documents", "Witness Documents",
  "Committee of Conference"), and those hold dated entries with the witness name.
  PDF paths use `Workgroups`. H.37's folder has a single document (As Introduced).
- LegiScan names the dataset "2025-2026 Session" (not "Regular Session"): 1,717
  items, 148 roll calls. The bill-number mapping round-trips for H0955, S0325,
  JRS055 and HCR155. There are no PR items this biennium (LegiScan has none and
  `/bill/status/2026/PR.1` is an empty page).
- Veto overrides are not recorded in LegiScan's actions; a vetoed bill whose status
  page shows an Act number is labeled "Veto overridden (Act N)".

## Where this runs

- Matt's Windows PC. VT-PLE lives at `C:\Users\matth\vtple`, outside OneDrive
  on purpose: OneDrive syncing tens of thousands of crawled files slowed the
  MEPLE build and used up memory.
- MEPLE lives at `C:\Users\matth\OneDrive\Documents\MEPLE` (GitHub:
  `mvictor55/MEPLE`, public). Read from it; never write to it.
- GitHub: `mvictor55/vtple`, private. Netlify site name `vt-ple`, no build
  command, publish directory `site`.
- Use `python run.py <step>`, not `run.sh`.
- **Long steps run in a plain PowerShell window, not inside Claude Code.**
  During the MEPLE build, Claude Code stopped long-running background jobs
  when memory got tight. For `crawl_bills` and `documents`, Claude Code
  prepares everything, then gives Matt one command to paste into a separate
  PowerShell window opened in this folder (activate the venv, run the step).
  Every step must resume cleanly after an interruption, so if the window
  closes Matt can paste the same command again.

## MEPLE has grown since Nov 7

The MEPLE repo now has more than the phase-1 pipeline this brief was written
against. As of its latest commit it contains, beyond the phase-1 modules:
`agencies.py`, `districts.py`, `finance.py`, `legislator_pages.py`,
`lobbying.py`, `profiles.py`, `synthesis.py`, `synthesis_manual/` (LD 676,
LD 1822, LD 1840 and `stance_overrides.json`), `PHASE2.md`,
`phase2/index.scaffold.html`, and a ~2,900-line `site/index.html` with bill
tabs (Overview, Testimony, History & votes, Lobbying, Text & summary), a
27-term glossary built from Maine's Joint Rules, CSV downloads, district
pages and about a hundred Maine-specific strings and URL builders
(`legislature.maine.gov`, "LD" numbers, "Joint Rule 310" divided reports,
"132nd").

How to treat that in VT-PLE phase 1:

- Copy only the files MEPLE tracks in git (`git -C <MEPLE> ls-files`), minus
  `site/data/`. That leaves out `.env`, the venv, `pipeline/raw/` and caches
  without having to list them.
- Leave out `synthesis_manual/` (Maine bill content). Keep the Maine
  phase-2 modules in the repo as reference for Vermont's phase 2, but take
  `profiles`, `lobbying`, `finance`, `districts` and `synthesis` out of
  `DEFAULT_STEPS` in `run.py`.
- MEPLE's step names (`crawl`, `tindex`, `textract`) give way to the Vermont
  step names in this brief (`crawl_bills`, `witnesses`, `documents`).
- In `site/index.html`, every feature with no Vermont data yet (Lobbying tab,
  district pages, profiles, synthesis panels, Maine glossary terms) is turned
  off by a feature flag in `meta.json`, not deleted, so the two shells can be
  reunified later. The glossary terms move into `meta.json`; VT ships with an
  empty glossary until Vermont terms are written from Vermont sources.
- Keep MEPLE's accessibility work (AA contrast, skip link, focus styles), the
  phone-width fixes, both themes, and the CSV downloads for lists that have
  Vermont data.

## Decisions already made (Nov 7)

- Build on the completed 2025–2026 biennium. The Legislature labels it `2026`
  in every URL; LegiScan calls it "2025-2026 Regular Session". The 2027–2028
  biennium convenes in January 2027 (Vermont's Constitution sets the first
  Wednesday after the first Monday in January). In January the pipeline is
  re-pointed to `2028`, so every session identifier lives in `pipeline/config.py`
  and nowhere else.
- Start from a copy of the MEPLE repo. Keep `site/index.html` state-agnostic:
  every Maine-specific string moves into `site/data/meta.json` so the two state
  shells can be reunified into one core later. Replace Maine pipeline modules
  with Vermont ones of the same shape.
- Static site, no backend, hosted on Netlify, publish directory `site`, no build
  command. `site/data` is committed so deploys are plain static.
- LegiScan is the primary source for bill lists, sponsors, action history, roll
  calls and bill text links. The Legislature's own site is used only for what
  LegiScan does not have: witness lists, committee meetings, committee
  documents (testimony PDFs), fiscal notes, conference committees, legislator
  roster details.
- Honor `https://legislature.vermont.gov/robots.txt`. As of Nov 7, 2026 it says
  `Crawl-delay: 30` and disallows `/bill/loadBillDetailedStatus/`,
  `/bill/loadBillRollCalls/`, `/bill/loadBillRollCallDetails/` and
  `/bill/loadBillsIntroduced/`. Do not call those four endpoints. Re-read
  robots.txt at the start of every run and refuse any path it disallows.
  Wait 30 seconds between requests to dynamic pages on legislature.vermont.gov.
  Static PDFs under `/Documents/` are fetched at a 3-second interval (Matt
  confirmed both numbers on Dec 9). Cache everything so re-runs never re-fetch.
- Testimony: index every witness and every committee document with a link to
  the official PDF, and extract the text so it can be shown inside VT-PLE.
- Positions: Vermont records no for/against position anywhere. Every position
  shown is either `inferred` (from document text, rendered with the asterisk
  caveat exactly as MEPLE does) or absent. The bill page leads with who
  testified and what they submitted, not with a stance bar. If a stance summary
  is shown at all it is below the witness list and labeled as inferred.
- Privacy: `/people/loadAll/2026` returns home addresses, home phones and
  personal emails. Drop every `Home*` and `Mailing*` field and `HomeEmail`
  before writing anything to disk, including the raw cache. Keep only name,
  PersonID, chamber, party, district, town, and the official `Email` if it is a
  `@vtleg.gov` or `leg.state.vt.us` address. No profiles for private
  individuals; organization and public-official profiles only (same rule as
  MEPLE).
- Attribution on the About page: bill data cross-checked against LegiScan
  (legiscan.com), CC BY 4.0; testimony, witness lists and committee records
  from the Vermont General Assembly (legislature.vermont.gov); VT-PLE is an
  adaptation of MAPLE, an open-source project of Partners in Democracy.
- Steward line: `STEWARD_LINE` in `meta.json`, empty for now (see Matt's
  decisions above).

## Repo layout (unchanged from MEPLE)

```
site/            Netlify publish dir
  index.html     hash-routed app, reads ./data/*.json, no build step
  data/          generated; committed
    meta.json, committees.json, legislators.json
    bills/index.json            one compact row per bill
    bills/{BILL}.json           everything about one bill (e.g. H.955.json)
    testimony/index.json        one row per document, no text
    testimony/{BILL}.json       extracted text for every document on that bill
pipeline/        Python; pulls the public record, writes site/data
run.py / run.sh  the whole thing in order; every step caches and resumes
.env             LEGISCAN_KEY=...   (never committed; .env.example is)
VTPLE-BRIEF.md   this file
```

Bill identifiers in file names use the Legislature's own form with the dot:
`H.955`, `S.325`, `J.R.S.55`, `H.C.R.155`, `PR.3`. The URL form is the same.

## Vermont sources

| Source | Gives us | Access | Status |
|---|---|---|---|
| LegiScan dataset, VT 2025-2026 Regular Session (`getDatasetList` → `getDataset`) | every bill and resolution, sponsors with ids, chamber-by-chamber actions with dates, roll calls with per-member votes, text version links, subjects | `LEGISCAN_KEY` in `.env`; same key as MEPLE | verified: 1,717 items, 4.9 MB JSON |
| `legislature.vermont.gov/people/loadAll/2026` | roster: PersonID, Title, FirstName, MI, LastName, Party (`D`, `R`, `P`, `D/P`, `I`), District, Town, plus personal contact fields to drop | public JSON, not disallowed | verified |
| `legislature.vermont.gov/bill/status/2026/{BILL}` | sponsors (incl. committee sponsors), text versions and Act number, fiscal-note links (LJFO), Committee of Conference members, "Witnesses Who Testified" grouped by committee, links to committee document folders | HTML, 30 s delay | verified structure; detailed status table on this page is loaded by a disallowed endpoint, so take actions from LegiScan |
| `legislature.vermont.gov/bill/print/2026/{BILL}/witnesses` | witness list as plain text: "Name, Title, Organization", grouped by committee | HTML, 30 s delay | verified |
| `legislature.vermont.gov/bill/print/2026/{BILL}/meetings` and `/conference` | committee meetings on the bill (committee, date, time, topic, presenters); conferees | HTML, 30 s delay | pattern verified, content unverified |
| `legislature.vermont.gov/committee/list/2026` and `/committee/detail/2026/{id}` | committee ids, names, membership, chair/vice/ranking | HTML | verified ids: House 8–21 & 48, Senate 22–32 & 49; see table below |
| `legislature.vermont.gov/committee/document/2026/{committeeId}/Bill` → `/Bill/{folderId}` | per-committee, per-bill document folders; entries dated, labeled, with witness name; PDFs under `/Documents/2026/WorkGroups/{Committee}/Bills/{BILL}/{Folder}/...` (also seen as `Workgroups`) | HTML, server-rendered; 30 s delay on folder pages, 3 s on PDFs | folder listing verified; entry/PDF URL format unverified (site rate-limited the research session) |
| `legislature.vermont.gov/bill/bills-in-out-committee/2026` | which bills each committee received and reported | HTML | unverified |
| `legislature.vermont.gov/committee/meetings/2026`, `/committee/weeklyAgendas/2026`, `/committee/agenda/2026/{id}` | agendas with witnesses and bills by day | HTML | pattern verified (Open States scrapes these) |
| `legislature.vermont.gov/committee/streaming` and committee YouTube archives | hearing video | links only | unverified |
| `ljfo.vermont.gov` | fiscal notes, linked from the bill page | PDF links only | verified on H.955 |
| `lobbying.vermont.gov/publicsearch` | Search Registrants / Compensation / Filed Reports / by Subject Matter / Expenditures / Gifts / Contracts | JS app; endpoint discovery needed | phase 2 |
| `campaignfinance.vermont.gov` | candidate reports | JS app; discovery needed. New system started Jan 2025, so the 2024 cycle that seated this Legislature may live in the legacy system | phase 2 |

Committee ids (2026): House — Agriculture, Food Resiliency & Forestry 8;
Appropriations 9; Education 10; Commerce & Economic Development 11;
Environment 12; General & Housing 13; Government Operations & Military Affairs
14; Health Care 15; Human Services 16; Corrections & Institutions 17; Judiciary
18; Energy & Digital Infrastructure 19; Transportation 20; Ways & Means 21;
Rules 48. Senate — Agriculture 22; Appropriations 23; Education 24; Finance 25;
Government Operations 26; Health & Welfare 27; Institutions 28; Judiciary 29;
Natural Resources & Energy 30; Transportation 31; Economic Development, Housing
& General Affairs 32; Rules 49. Ethics and harassment panels (324, 326, 335,
340, 346) are not committees of reference; skip them. LCAR is 39.

## Pipeline modules (Maine → Vermont)

Keep MEPLE's caching behavior. Replace internals. Step names are the Vermont
ones below.

| MEPLE module | VT-PLE module | What changes |
|---|---|---|
| `legiscan.py` | `legiscan.py` | state `VT`, session "2025-2026 Regular Session". Map LegiScan `bill_number` (`H0955`) to the Legislature form (`H.955`); resolutions `JRS055` → `J.R.S.55`, `HCR155` → `H.C.R.155`, `PR003` → `PR.3`. Roll calls come from here, including veto overrides. |
| `crawl_bills.py` / `bills.py` | `crawl_bills.py` / `bills.py` | crawl `/bill/status/2026/{BILL}` for every item (30 s apart; ~1,700 pages ≈ 14 h; resumable). Parse sponsors, versions + Act number, fiscal-note links, conference members, witnesses-by-committee, and the committee document folder links. Do not parse the status table; it is empty server-side. |
| `billtext.py` | `billtext.py` | Vermont bills have no Revisor summary. Use the Legislative Counsel "Act Summary" when the bill became law; otherwise the "Statement of purpose of bill as introduced" paragraph from the As Introduced PDF (it is on page 1 of every bill). |
| `rosters.py` | `rosters.py` | `/people/loadAll/2026` with the privacy drop list; committee membership from `/committee/detail/2026/{id}`. 150 House, 30 Senate; multi-member districts in both chambers, so `district` is a label, never a unique key. |
| `testimony.py` | `witnesses.py` + `documents.py` | `witnesses.py`: per bill, parse `/bill/print/2026/{BILL}/witnesses` into rows (name, title, organization, committee). `documents.py`: for each committee, list `/committee/document/2026/{id}/Bill`, open each bill folder, record every entry (date, label, witness, PDF URL, folder type such as Witness Testimony / Witness Documents / Drafts / Reports), download the PDFs under `/Documents/`, extract text (pdftotext or pypdf; OCR off by default). Join documents to witnesses by (bill, normalized name). Draft folders named like `26-0768` are committee bills; map them to a bill number via the bill page's draft reference when one exists, otherwise keep them as drafts. |
| `normalize.py` | `normalize.py` | Vermont vocabulary (below). Position inference rules apply to document text only and always yield `position_source: inferred`. |
| `build.py` | `build.py` | same outputs; add `witnesses[]` to each bill file, `documents[]` with `text_available`, `committees_heard_in[]`, `act_number`, `fiscal_notes[]`, `conference{}`. |
| `pages` step | `pages` step | derived legislator and committee records: sponsorship, roll-call table with tally, committees served; committee: bills heard with witness and document counts, meetings by date. |

### Vermont vocabulary for normalize.py

- Chambers: `H` House, `S` Senate. Resolutions: `J.R.H.`, `J.R.S.`, `H.C.R.`,
  `S.C.R.`, `H.R.`, `S.R.`; constitutional proposals `PR.`.
- Site statuses to derive from LegiScan actions, in order: Introduced →
  In committee → Reported by committee (favorable / favorable with proposal of
  amendment) → Passed House / Passed Senate → Proposal of amendment (other
  chamber) → Committee of Conference → Passed both chambers → Delivered to
  Governor → Signed (Act N) / Became law without signature / Vetoed → Veto
  overridden / Veto sustained. Anything with no action after referral at
  sine die is "Died in committee"; anything else unfinished is "Died at
  adjournment". Vermont bills do not carry over between biennia.
- Vermont committees do not issue Maine-style divided reports with signers.
  Committee votes, where they appear, are in the committee's own "Record of
  Action" documents (seen in Witness Testimony folders, e.g. "Record of Action
  Sarita Austin"). Index those documents under `folder_type: record_of_action`
  and parse a tally from the text when the pattern is clear; otherwise show
  the document, not a number.
- "Heard in" means the bill appears in a committee's witness list or document
  folder. There is no separate public-hearing notice to key off.

### Site changes (site/index.html, keep it generic)

- Move every state string into `meta.json`: state name, abbreviation, site
  name, legislature name, biennium label, bill-number pattern, steward line,
  source labels, the testimony vocabulary ("Witnesses" for VT, "Testimony" for
  ME), the official-site URL patterns, glossary terms, and feature flags for
  the Maine-only features listed above.
- Bill page order for VT: title and summary → status line with Act number →
  sponsors → committees heard in → Witnesses who testified (grouped by
  committee, with document links and inline text) → roll calls → fiscal notes
  → conference → texts. Inferred stance summary, if shown, after the witness
  list with the asterisk caveat. If MEPLE's bill tabs are kept, the first tab
  is the witness list.
- Legislator page: party, district, town, committees, sponsored bills, roll
  calls with tally. Official email only. No home address, ever.
- Committee page: members, bills heard with witness counts, meetings by date.
- About page with the attribution block above and the inferred-positions note.
- Keep both themes and the phone-width fixes from MEPLE.

## Run order

```
python run.py legiscan        # dataset pull; prints bill count (expect ~1,700 items)
python run.py rosters         # loadAll + committee pages; check the privacy drop list ran
python run.py crawl_bills     # status pages, 30 s apart, resumable; ~14 h; plain PowerShell window
python run.py bills
python run.py billtext
python run.py witnesses
python run.py documents       # folder listing 30 s apart, PDFs 3 s apart; multi-day; plain PowerShell window
python run.py build
python run.py pages
```

`run.py` with no arguments runs all of them in order. Every step must be safe
to re-run after an interruption. Print a one-line summary per step (rows in,
rows out, cache hits).

## First-run checks, in order

1. `robots.txt`: fetch it, print it, confirm the disallow list matches this
   file. If it changed, stop and tell Matt.
2. `people/loadAll/2026`: confirm 180 people; confirm no `Home*`, `Mailing*`
   or `HomeEmail` key survives into `pipeline/raw/` or `site/data/`.
3. One bill page (`H.955`): confirm the parser gets 8 committee groups of
   witnesses, Act 170, the conference members and fiscal-note links.
4. One committee document folder (House Education, id 10, folder for H.37 at
   `/committee/document/2026/10/Bill/561010`): print the first five entries
   and their PDF URLs; fix `documents.py` to match what the page actually
   returns, and record the real folder-name variants in `config.py`.
5. LegiScan: confirm the bill-number mapping round-trips for `H0955`, `S0325`,
   `JRS055`, `HCR155` and a `PR` item.
Then run the pipeline.

## What the full crawl showed (Dec 11, 2026)

- Charter acts are numbered "Act M-1" to "Act M-12"; 191 acts in all.
- LegiScan dates governor actions by the journal that recorded them. The site
  uses the date stated in the action ("Signed by Governor on March 31, 2025").
- A document folder alone is not a hearing: "Heard in" needs a listed witness,
  a meeting, or submitted testimony.
- Committee pages count the witnesses that committee listed, not the bill total.
- LegiScan has no amendment records for Vermont, so the amendments tile is hidden.
- `/committee/agenda/2026/{id}` is not keyed by committee id (404). Committee
  pages link to `/committee/weeklyAgendas/2026`.
- Two of 148 roll calls differ by one between the action text and the tally; the
  tally matches the member-by-member votes and is the one shown.
- `counts.documents` or `counts.summaries` of 0 in meta.json makes the site say
  they are still being collected.

## Verification before pushing site/data

- Serve `site/` locally. Open: home, `#/bill/H.955`, `#/bill/S.325`, one
  resolution, one bill that died in committee, the witness archive, one
  legislator, one committee, About.
- Check every outbound link on those pages resolves (200) with a 30 s delay
  for dynamic pages.
- Grep `site/data` for `HomeAddress`, `HomePhone`, `HomeEmail`, `Mailing`.
  Must be zero hits.
- Grep `site/index.html` and `site/data/meta.json` for `Maine`, `maine.gov`,
  `LD ` and `Joint Rule`. Any hit outside a disabled feature is a bug.
- Confirm no position is labeled anything other than `inferred` or null.
- Confirm the steward card and steward line are hidden.
- Commit `site/data` and push. Netlify redeploys on push.

## Phase 2 (after phase 1 is live and reviewed)

- Lobbying: discover `lobbying.vermont.gov` endpoints with Playwright
  (`python -m pipeline.lobbying discover`), index 2025–26 registrants,
  compensation and "Subject Matter" entries, join to bills where the filing
  names a bill number. Same display rules as MEPLE: filings do not state a
  position, compensation is per employer per period and never shown as a
  per-bill dollar figure, every panel links to its source.
- Campaign finance: discover `campaignfinance.vermont.gov` exports; determine
  whether the 2024 cycle is in the legacy system. Legislator page only, never
  beside a vote.
- Hearing video: committee YouTube archives in the "Watch and read" slot.
- Testimony synthesis for the 50 bills with the most documents, same prompt
  and attribution rules as MEPLE (including the layered approach now used on
  MEPLE's LD 676 page); organization profiles for organizations with two or
  more appearances; public-official profiles (agency secretaries,
  commissioners) but no private-individual profiles.
- Vermont glossary terms, written from Vermont's own published sources.

## When to stop and ask Matt

- robots.txt changes, or any page returns 429/403 repeatedly (back off, then
  ask; never retry faster).
- A source turns out to need a login or a form submission.
- Anything that would publish a private individual's contact details or a
  profile of a private individual.
- A choice between two reasonable data models (ask with a concrete example).
