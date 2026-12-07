"""
Experiment 1: B+-tree / GIN / partial / hash indexes and query plans.

For every experiment:  run the query with EXPLAIN (ANALYZE, BUFFERS) -> create the
index -> ANALYZE -> run again.  Each timing is the MEDIAN of RUNS executions
(first run discarded as a warm-up).  Outputs (in ../results):
    index_results.json, plans.txt, chart_index_speedup.png,
    chart_index_sizes.png, chart_scalability.png
"""
import json
import os
import re
import statistics

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from common import connect, RESULTS_DIR

RUNS = 7
BLUE, ORANGE, GRAY, INK = "#257de0", "#f47230", "#d9d9d9", "#191919"

conn = connect()
cur = conn.cursor()
plans_out = open(os.path.join(RESULTS_DIR, "plans.txt"), "w")


SECONDARY = ["idx_mg_genre", "idx_tv_status_start", "idx_tv_extra_gin", "idx_media_search"]


def drop_all_secondary():
    for ix in SECONDARY:
        cur.execute(f"DROP INDEX IF EXISTS {ix}")


def timed(sql, label):
    """Return (median exec ms, planning ms, top plan node, text plan of last run)."""
    times = []
    for i in range(RUNS):
        cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql)
        js = cur.fetchone()[0][0]
        if i > 0:
            times.append(js["Execution Time"])
    node = js["Plan"]
    while node["Node Type"] in ("Gather", "Gather Merge", "Sort", "Limit", "Aggregate",
                                "Finalize Aggregate", "Partial Aggregate", "Hash Join") and "Plans" in node:
        if node["Node Type"] == "Hash Join":
            break
        node = node["Plans"][0]
    cur.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql)
    text = "\n".join(r[0] for r in cur.fetchall())
    plans_out.write(f"===== {label} =====\n{sql}\n{text}\n\n")
    return statistics.median(times), js["Planning Time"], js["Plan"]["Node Type"], text


def index_size(name):
    cur.execute("SELECT pg_relation_size(%s::regclass)", (name,))
    return cur.fetchone()[0]


def scan_nodes(text):
    """The scan/join node types appearing in a plan (for the summary table)."""
    pat = re.compile(r"^\s*(?:->\s+)?(Parallel Seq Scan|Seq Scan|Bitmap Heap Scan|Bitmap Index Scan|"
                     r"Index Only Scan|Index Scan|Nested Loop|Parallel Hash Join|Hash Join|Merge Join)", re.M)
    seen = []
    for m in pat.findall(text):
        if m not in seen:
            seen.append(m)
    return ", ".join(seen)


cur.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
cur.execute("SELECT genre_id FROM genre WHERE name = 'Gourmet' AND kind = 'genre'")
GID = cur.fetchone()[0]

EXPERIMENTS = [
    dict(key="E1", name="B+-tree on media_genre(genre_id, media_id)",
         query=f"SELECT media_id FROM media_genre WHERE genre_id = {GID}",
         index="CREATE INDEX idx_mg_genre ON media_genre (genre_id, media_id)", idx_name="idx_mg_genre"),
    dict(key="E2", name="Composite B+-tree tv_detail(status, start_date)",
         query="SELECT media_id, start_date FROM tv_detail WHERE status = 'completed' "
               "AND start_date BETWEEN '2010-03-01' AND '2010-03-31' ORDER BY start_date",
         index="CREATE INDEX idx_tv_status_start ON tv_detail (status, start_date)",
         idx_name="idx_tv_status_start"),
    dict(key="E3", name="GIN on tv_detail.extra (JSONB, semi-structured topic)",
         query="SELECT media_id FROM tv_detail WHERE extra @> '{\"origin_country\": [\"KR\"]}'",
         index="CREATE INDEX idx_tv_extra_gin ON tv_detail USING GIN (extra)", idx_name="idx_tv_extra_gin"),
]

results = []
for e in EXPERIMENTS:
    drop_all_secondary()
    cur.execute("ANALYZE")
    b_ms, b_plan_ms, _, b_text = timed(e["query"], e["key"] + " BEFORE")
    for stmt in ([e["index"]] if isinstance(e["index"], str) else e["index"]):
        cur.execute(stmt)
    cur.execute("ANALYZE")
    a_ms, a_plan_ms, _, a_text = timed(e["query"], e["key"] + " AFTER")
    size = index_size(e["idx_name"])
    r = dict(key=e["key"], name=e["name"], query=e["query"], before_ms=round(b_ms, 3),
             after_ms=round(a_ms, 3), speedup=round(b_ms / a_ms, 1), index_bytes=size,
             before_plan=scan_nodes(b_text), after_plan=scan_nodes(a_text))
    results.append(r)
    print(f"{e['key']}: {b_ms:9.3f} ms -> {a_ms:8.3f} ms   x{b_ms/a_ms:7.1f}   "
          f"[{r['before_plan']}] -> [{r['after_plan']}]  idx={size/1024:.0f} KB")

# ---- storage: the two B+-tree indexes ----
drop_all_secondary()
cur.execute("CREATE INDEX idx_mg_genre ON media_genre (genre_id, media_id)")
cur.execute("CREATE INDEX idx_tv_status_start ON tv_detail (status, start_date)")
cur.execute("SELECT pg_relation_size('media_genre'), pg_relation_size('tv_detail')")
tbl_user_media, tbl_media_item = cur.fetchone()
sizes = {"media_genre(genre_id, media_id)": index_size("idx_mg_genre"),
         "tv_detail(status, start_date)": index_size("idx_tv_status_start")}
print("sizes:", {k: f"{v/1024/1024:.1f} MB" for k, v in sizes.items()}, "| media_genre", f"{tbl_user_media/1024/1024:.1f} MB",
      "| tv_detail", f"{tbl_media_item/1024/1024:.1f} MB")
drop_all_secondary()

# ---- scalability: lookup time vs table size, with and without index ----
scal = []
for n in [100_000, 250_000, 500_000, 850_000]:
    cur.execute("DROP TABLE IF EXISTS scal_t")
    cur.execute(f"CREATE TABLE scal_t AS SELECT * FROM media_genre LIMIT {n}")
    cur.execute("ANALYZE scal_t")
    no_ms, *_ = timed(f"SELECT * FROM scal_t WHERE genre_id = {GID}", f"SCAL {n} no index")
    cur.execute("CREATE INDEX idx_scal ON scal_t (genre_id)")
    cur.execute("ANALYZE scal_t")
    ix_ms, *_ = timed(f"SELECT * FROM scal_t WHERE genre_id = {GID}", f"SCAL {n} index")
    scal.append(dict(rows=n, no_index_ms=round(no_ms, 3), index_ms=round(ix_ms, 3)))
    print(f"scalability {n:>9,} rows: seq {no_ms:8.3f} ms | index {ix_ms:6.3f} ms")
cur.execute("DROP TABLE IF EXISTS scal_t")
plans_out.close()

json.dump(dict(experiments=results, sizes=sizes, table_bytes=dict(media_genre=tbl_user_media,
           media_item=tbl_media_item), scalability=scal),
          open(os.path.join(RESULTS_DIR, "index_results.json"), "w"), indent=2)


# ------------------------------- charts -------------------------------
def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#999999")
    ax.tick_params(colors="#666666", labelsize=9)
    ax.yaxis.grid(True, color="#ececec", linewidth=0.8)
    ax.set_axisbelow(True)


fig, ax = plt.subplots(figsize=(8, 4.2))
x = range(len(results))
w = 0.38
ax.bar([i - w / 2 for i in x], [r["before_ms"] for r in results], w, color=BLUE, label="Before index", zorder=3)
ax.bar([i + w / 2 for i in x], [r["after_ms"] for r in results], w, color=ORANGE, label="After index", zorder=3)
for i, r in enumerate(results):
    ax.text(i, max(r["before_ms"], r["after_ms"]) * 1.25, f"{r['speedup']}x", ha="center", fontsize=9, color=INK)
ax.set_yscale("log")
ax.set_xticks(list(x))
ax.set_xticklabels([r["key"] for r in results])
ax.set_ylabel("Execution time (ms, log scale)", color="#666666")
ax.set_title("Query execution time before vs after indexing (median of 6 runs)", fontsize=11, color=INK, loc="left", pad=22)
ax.legend(frameon=False, fontsize=9, ncol=2, loc="lower left", bbox_to_anchor=(0, 1.0))
style(ax)
fig.tight_layout()
fig.savefig(os.path.join(RESULTS_DIR, "chart_index_speedup.png"), dpi=170)

fig, ax = plt.subplots(figsize=(7.2, 2.6))
names = list(sizes)
vals = [sizes[n] / 1024 / 1024 for n in names]
ax.barh(names[::-1], vals[::-1], color=BLUE, height=0.5, zorder=3)
for i, v in enumerate(vals[::-1]):
    ax.text(v + 0.3, i, f"{v:.1f} MB" if v >= 0.1 else f"{v*1024:.0f} KB", va="center", fontsize=9, color=INK)
ax.set_xlabel("Index size (MB)", color="#666666")
ax.set_title("Index storage cost", fontsize=11, color=INK, loc="left")
ax.xaxis.grid(True, color="#ececec")
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
ax.set_axisbelow(True)
ax.tick_params(colors="#666666", labelsize=9)
fig.tight_layout()
fig.savefig(os.path.join(RESULTS_DIR, "chart_index_sizes.png"), dpi=170)

fig, ax = plt.subplots(figsize=(6.4, 3.8))
ns = [s["rows"] / 1000 for s in scal]
ax.plot(ns, [s["no_index_ms"] for s in scal], color=BLUE, marker="o", markersize=7, linewidth=2, label="No index (seq scan)")
ax.plot(ns, [s["index_ms"] for s in scal], color=ORANGE, marker="o", markersize=7, linewidth=2, label="B+-tree index")
ax.set_xlabel("Rows in table (thousands)", color="#666666")
ax.set_ylabel("Lookup time (ms)", color="#666666")
ax.set_title("Scalability: equality lookup vs table size", fontsize=11, color=INK, loc="left")
ax.legend(frameon=False, fontsize=9)
style(ax)
fig.tight_layout()
fig.savefig(os.path.join(RESULTS_DIR, "chart_scalability.png"), dpi=170)
print("charts + json saved")
