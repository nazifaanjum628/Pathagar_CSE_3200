"""Non-functional measurement: search response time and cross-DB sync cost.

    python scripts/benchmark.py [N_RESOURCES] [--write]

--write stores the numbers in docs/BENCHMARK_RESULTS.md for the Test Report.
"""
import os
import platform
import statistics
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import create_app  # noqa: E402
from app import db, search_index, sync  # noqa: E402
from app.services import iso, utcnow  # noqa: E402

WORDS = ("operating systems networks database algorithms compiler learning vision security cloud "
         "embedded sensors theory graphs statistics circuits software testing mobile health web").split()
QUERIES = ["operating", "oper sys", "database", "learning vision", "algorithms graphs", "security", "zzzz-no-match", "softw test"]


def percentile(values, p):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p / 100 * (len(ordered) - 1))))]


def run(n_resources=2000, repeats=25):
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app({"TESTING": True, "SCHEDULER_ENABLED": False,
                          "DB_PATH": os.path.join(tmp, "b.db"), "SEARCH_DB_PATH": os.path.join(tmp, "b_s.db")})
        conn = db.connect(app.config["DB_PATH"])
        sconn = search_index.open_search_db(app.config["SEARCH_DB_PATH"])
        now = iso(utcnow())

        t0 = time.perf_counter()
        with db.tx(conn):
            for i in range(n_resources):
                w = [WORDS[(i * k + k) % len(WORDS)] for k in (1, 3, 7, 11)]
                cur = conn.execute(
                    "INSERT INTO resources (title, author, rtype, year, department, keywords, description, "
                    "copies_total, copies_available, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (" ".join(w[:2]).title() + " %d" % i, "Author %d" % (i % 97), "book", 1990 + i % 35, "CSE",
                     " ".join(w), "A study of " + " and ".join(w), 2, 2, now, now))
                sync.enqueue(conn, cur.lastrowid, "upsert")
        load_s = time.perf_counter() - t0

        t0 = time.perf_counter()
        processed = sync.process_outbox(conn, sconn, batch=n_resources + 10)
        sync_s = time.perf_counter() - t0
        report = sync.reconcile(conn, sconn)

        client = app.test_client()
        samples = []
        for _ in range(repeats):
            for q in QUERIES:
                t = time.perf_counter()
                res = client.get("/api/resources", query_string={"q": q})
                samples.append((time.perf_counter() - t) * 1000)
                assert res.status_code == 200
        conn.close(); sconn.close()

    return {
        "resources": n_resources, "queries": len(samples),
        "mean_ms": round(statistics.mean(samples), 2), "median_ms": round(statistics.median(samples), 2),
        "p95_ms": round(percentile(samples, 95), 2), "max_ms": round(max(samples), 2),
        "bulk_insert_s": round(load_s, 2), "index_sync_s": round(sync_s, 2), "indexed": processed,
        "consistent": report["consistent"],
    }


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    n = int(args[0]) if args else 2000
    r = run(n)
    for k, v in r.items():
        print("%-14s %s" % (k, v))
    if "--write" in sys.argv:
        path = os.path.join(ROOT, "docs", "BENCHMARK_RESULTS.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write("# Non-functional measurement (NFR-01)\n\n")
            f.write("Measured by `python scripts/benchmark.py %d --write` on %s, Python %s.\n\n" % (
                n, platform.platform(), platform.python_version()))
            f.write("Each request goes through the full Flask stack (test client): query -> FTS5 index -> "
                    "relational lookup -> JSON, plus the search-log write.\n\n")
            f.write("| Metric | Value |\n|---|---|\n")
            f.write("| Catalog size | %d resources |\n| Search requests timed | %d |\n" % (r["resources"], r["queries"]))
            f.write("| Mean | %s ms |\n| Median | %s ms |\n| 95th percentile | %s ms |\n| Max | %s ms |\n" % (
                r["mean_ms"], r["median_ms"], r["p95_ms"], r["max_ms"]))
            f.write("| Bulk insert of %d rows | %s s |\n| Index sync of %d rows | %s s |\n| Databases consistent afterwards | %s |\n\n" % (
                r["resources"], r["bulk_insert_s"], r["indexed"], r["index_sync_s"], r["consistent"]))
            f.write("**Target (NFR-01):** 95th percentile search time under 300 ms with 2,000 resources. ")
            f.write("**Result:** %s.\n" % ("PASS" if r["p95_ms"] < 300 else "FAIL"))
        print("wrote", path)
