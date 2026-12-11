# পাঠাগার (Pathagar) — RUET Central Library
### Digital Resource-Sharing & Search Platform

A web application that replaces a manual register for books and theses with **fast ranked search**, **borrow / return / renew tracking with automatic overdue detection**, and **usage analytics for the librarian**.

**Architecture in one line:** a *relational database* (SQLite — all transactions) + a separate *search database* (SQLite FTS5 — full-text index), kept consistent by a *sync/index service* (transactional outbox) and a *scheduler*; Flask REST API; plain HTML/CSS/JS frontend.

## Quick start

**Windows:** double-click `start.bat`  **Mac/Linux:** `./start.sh`
Then open **http://localhost:5000**.

Manual steps (any OS, Python 3.10+):
```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip ...
.venv/bin/python seed.py --with-loans          # demo data (25 resources, sample loans)
.venv/bin/python run.py                        # http://localhost:5000
```

### Upgrading an existing installation
Copy the new files over your project folder (keep your `data/` folder) and restart. The databases are upgraded **in place**
on start-up — no loans, members or books are touched. To add the demo genres, Bangla-literature books and cover art to a
database you already have, run once (safe to repeat, it only adds what is missing):
```bash
python seed.py
```

### Demo accounts (from `seed.py` — delete/change before real use)
| Username | Password | Role |
|---|---|---|
| `librarian` | `lib12345` | librarian |
| `student1` | `stud12345` | member |
| `faculty1` | `fac12345` | member (has an overdue demo loan) |

## What it does
| Area | Features |
|---|---|
| Search | Prefix + stemmed + ranked search over title/author/keywords/description (`oper sys` → *Operating Systems*), type and availability filters, live availability, degraded "basic mode" if the index fails |
| Loans | Borrow (3 max, no duplicates, none while overdue), return, renew once, librarian issues to a member, automatic overdue flagging |
| Genres | Sideways-scrolling genre strip on the search page (touch-swipe, drag, arrow buttons); filter results by genre; genre names (English + Bangla) are searchable |
| Admin portal (librarian) | One place with Overview, Catalog, **Genres** (add / rename / recolour / reorder / delete), **Members** (add, change role, reset password, disable), Loans and Search-index tabs |
| Covers | 40 original generated demo covers; librarians can upload PNG/JPEG/WebP covers (≤ 1 MB) per book |
| Catalog (librarian) | Add / edit / remove, validation, **CSV bulk import** of the old register |
| Analytics (librarian) | Most-searched terms, **searches with no results**, most-borrowed, overdue counts, avg search time |
| Index health (librarian) | Consistency report (missing / orphaned / stale), run sync, rebuild index |
| Security | Hashed passwords, HttpOnly/SameSite session, login throttling, parameterised SQL, escaped output, role checks |

## Project layout
```
app/
  __init__.py       app factory, start-up catch-up sync
  config.py         loan rules, paths, scheduler interval (env-overridable)
  db.py             relational schema, connections, tx() helper
  search_index.py   FTS5 search database
  sync.py           outbox -> index service, reconcile, reindex
  services.py       validation + loan business rules
  routes.py         REST API (/api/...)
  scheduler.py      background overdue + sync retry
  static/           index.html, app.js, style.css (frontend) + covers/ (demo cover art)
tests/              164 automated tests (unit / integration / system / non-functional)
scripts/            benchmark.py, make_traceability.py, make_covers.py (regenerates app/static/covers/)
docs/               SRS, design, technology note, test plan, RTM, guides ...
demo_data.py       demo genres + books (shared by seed.py and the cover generator)
seed.py  run.py  start.sh  start.bat
```

## Tests
```bash
python -m pytest                       # all tests
python scripts/make_traceability.py    # regenerate docs/TRACEABILITY_MATRIX.md (fails if an FR has no test)
python scripts/benchmark.py 2000       # search speed + consistency at 2,000 resources
```

## Configuration (environment variables)
`LIB_DB`, `LIB_SEARCH_DB` (database paths) · `LOAN_DAYS`=14 · `MAX_ACTIVE_LOANS`=3 · `MAX_RENEWALS`=1 · `SCHEDULER_INTERVAL`=60 · `SECRET_KEY` (otherwise a random key is generated into `data/.secret_key`) · `HOST`, `PORT`.

For other computers on the LAN set `HOST=0.0.0.0`. Do not expose to the internet without HTTPS.

## Backup / restore
Copy the `data/` folder (both databases, uploaded covers in `data/uploads/`, secret key).

## Documentation (course deliverables)
| File | Deliverable |
|---|---|
| `docs/01_PROBLEM_STATEMENT.md` | Approved problem statement (template to complete and sign) |
| `docs/02_LITERATURE_REVIEW.md` | Literature / background study (scaffold — verify and rewrite) |
| `docs/03_FIELD_SURVEY_KIT.md` | Field survey instruments, ethics, diary, report outline (**you collect the data**) |
| `docs/04_SRS.md` | SRS (IEEE 830 / 29148 structure) |
| `docs/05_DESIGN.md` | Design document with UML (Mermaid) |
| `docs/06_TECHNOLOGY_SELECTION.md` | Technology selection note |
| `docs/07_TEST_PLAN.md` | Test plan, report, UAT protocol, defect log |
| `docs/TRACEABILITY_MATRIX.md` | Requirement traceability matrix (generated) |
| `docs/BENCHMARK_RESULTS.md` | Non-functional measurement (generated) |
| `docs/08_LIBRARIAN_GUIDE.md` | Librarian guide |
| `docs/09_GIT_WORKFLOW_AND_BOARD.md` | Git workflow and GitHub Projects set-up |
| `docs/10_FINAL_REPORT_AND_DEMO.md` | Final report outline and demo script |

## Known limitations
Throttling is per-process memory; no password reset or HTTPS; SQLite has a single writer; search has prefix/stemming but no typo tolerance; digital file hosting, fines and notifications are out of scope (SRS §3.4).
## Team Contributions

### Afshara Tasnim – Circulation and Search Management

- Responsible for book borrowing, returning, and renewal management.
- Responsible for enforcing loan restrictions and borrowing rules.
- Responsible for full-text search using SQLite FTS5.
- Responsible for search index synchronization and background overdue checking.
- Responsible for testing and maintaining circulation and search functionalities.