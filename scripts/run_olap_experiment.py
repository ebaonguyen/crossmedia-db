"""
Experiment 2: OLAP queries (ROLLUP, CUBE, window functions) and a materialized view.

For each query: EXPLAIN (ANALYZE) x RUNS, first run discarded, median reported.
Compared pairs:
    ROLLUP genre count, CUBE, window queries (top 10 per type, works per year) and the materialized view
Outputs (in ../results): olap_results.json, olap_plans.txt, chart_olap.png
"""
import json
import os
import statistics
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from common import connect, RESULTS_DIR

RUNS = 7
BLUE, ORANGE, INK = "#257de0", "#f47230", "#191919"
conn = connect()
cur = conn.cursor()
plans = open(os.path.join(RESULTS_DIR, "olap_plans.txt"), "w")

Q = {}
Q["rollup_genre"] = """SELECT m.media_type, g.kind, g.name, count(DISTINCT m.media_id) AS works
FROM media_item m JOIN media_genre mg USING (media_id) JOIN genre g USING (genre_id)
GROUP BY ROLLUP (m.media_type, g.kind, g.name)"""
Q["cube"] = """SELECT media_type, episode_bucket, status, count(*) AS works, round(avg(avg_rating), 2) AS avg_rating, sum(rating_count) AS votes
FROM v_work_facts WHERE media_type IN ('anime', 'tv') AND episode_bucket IS NOT NULL AND rating_count >= 100
GROUP BY CUBE (media_type, episode_bucket, status)"""
Q["top10"] = """SELECT * FROM (SELECT media_type, title, avg_rating, rating_count,
 RANK() OVER (PARTITION BY media_type ORDER BY avg_rating DESC, rating_count DESC) AS rk
 FROM media_item WHERE rating_count >= 1000) t WHERE rk <= 10"""
Q["over_time"] = """WITH y AS (SELECT media_type, start_year, count(*) AS works FROM v_work_facts
 WHERE start_year BETWEEN 1980 AND 2023 GROUP BY media_type, start_year)
SELECT media_type, start_year, works, SUM(works) OVER (PARTITION BY media_type ORDER BY start_year) AS cumulative_works FROM y"""
Q["mv_lookup"] = """SELECT episode_bucket, works, avg_rating FROM mv_length_cube
WHERE media_type = 'anime' AND status IS NULL AND episode_bucket IS NOT NULL AND grouping_id = 1"""


def run(key):
    sql = Q[key]
    ts = []
    for i in range(RUNS):
        cur.execute("EXPLAIN (ANALYZE, FORMAT JSON) " + sql)
        js = cur.fetchone()[0][0]
        if i:
            ts.append(js["Execution Time"])
    cur.execute("EXPLAIN (ANALYZE) " + sql)
    text = "\n".join(r[0] for r in cur.fetchall())
    plans.write(f"===== {key} =====\n{sql}\n{text}\n\n")
    cur.execute(sql)
    rows = len(cur.fetchall())
    ms = round(statistics.median(ts), 3)
    print(f"{key:<11} {ms:>9.3f} ms  rows={rows}")
    return dict(ms=ms, rows=rows)


R = {}
for k in ("rollup_genre", "cube", "top10", "over_time"):
    R[k] = run(k)

cur.execute("DROP MATERIALIZED VIEW IF EXISTS mv_length_cube")
t0 = time.perf_counter()
cur.execute("""CREATE MATERIALIZED VIEW mv_length_cube AS
SELECT media_type, episode_bucket, status, count(*) AS works, round(avg(avg_rating), 2) AS avg_rating,
       sum(rating_count) AS votes, GROUPING(media_type, episode_bucket, status) AS grouping_id
FROM v_work_facts WHERE media_type IN ('anime', 'tv') AND episode_bucket IS NOT NULL AND rating_count >= 100
GROUP BY CUBE (media_type, episode_bucket, status)""")
build_ms = round((time.perf_counter() - t0) * 1000, 1)
cur.execute("ANALYZE mv_length_cube")
cur.execute("SELECT pg_total_relation_size('mv_length_cube'), (SELECT count(*) FROM mv_length_cube)")
mv_bytes, mv_rows = cur.fetchone()
R["mv_lookup"] = run("mv_lookup")
cur.execute("SELECT count(*) FROM v_work_facts")
facts = cur.fetchone()[0]
print(f"materialized view: {mv_rows} rows, {mv_bytes/1024:.0f} KB, build {build_ms} ms, facts={facts}")

cur.execute(Q["rollup_genre"] + " ORDER BY 1,2,4 DESC")
rg = cur.fetchall()
rollup_types = [(r[0] or "ALL", r[3]) for r in rg if r[1] is None and r[2] is None]
rollup_kinds = [(r[0] or "ALL", r[1], r[3]) for r in rg if r[0] is not None and r[1] is not None and r[2] is None]
top_genres = {}
for r in rg:
    if r[0] and r[1] == "genre" and r[2]:
        top_genres.setdefault(r[0], []).append((r[2], r[3]))
top_genres = {k: sorted(v, key=lambda x: -x[1])[:3] for k, v in top_genres.items()}
cur.execute(Q["top10"] + " ORDER BY media_type, rk")
top10 = [(r[0], r[1], float(r[2]), r[3], r[4]) for r in cur.fetchall()]
ORDER = ["1 ep", "2-13", "14-26", "27-100", "100+"]
cur.execute("SELECT media_type, episode_bucket, works, avg_rating FROM mv_length_cube WHERE grouping_id = 1 AND media_type IS NOT NULL AND episode_bucket IS NOT NULL")
length = {}
for t, b, w, r in cur.fetchall():
    length.setdefault(t, {})[b] = (w, float(r))
length = {t: [(b, v[0], v[1]) for b, v in sorted(d.items(), key=lambda x: ORDER.index(x[0]))] for t, d in length.items()}
cur.execute("SELECT media_type, status, works, avg_rating FROM mv_length_cube WHERE grouping_id = 2 AND media_type IS NOT NULL AND status IS NOT NULL ORDER BY 1, 3 DESC")
by_status = [(t, st, w, float(r)) for t, st, w, r in cur.fetchall()]
cur.execute("SELECT count(*) FROM v_work_facts WHERE media_type IN ('anime','tv') AND episode_bucket IS NOT NULL AND rating_count >= 100")
cube_works = cur.fetchone()[0]
cur.execute(Q["over_time"] + " ORDER BY media_type, start_year")
ot = {}
for t, y, w, c in cur.fetchall():
    ot.setdefault(t, []).append((y, w, int(c)))
out = dict(queries=R, mv=dict(rows=mv_rows, bytes=mv_bytes, build_ms=build_ms), fact_rows=facts,
           cube_vs_mv=round(R["cube"]["ms"] / R["mv_lookup"]["ms"], 1),
           samples=dict(rollup_types=rollup_types, rollup_kinds=rollup_kinds, top_genres=top_genres,
                        length=length, by_status=by_status, cube_works=cube_works,
                        top10=top10, over_time=ot))
json.dump(out, open(os.path.join(RESULTS_DIR, "olap_results.json"), "w"), indent=1, default=str)
print("CUBE vs materialized view:", out["cube_vs_mv"], "x")

# chart 1: execution time of each OLAP query (log scale)
labels = ["ROLLUP\ngenre count", "CUBE\n(length x status)", "Top 10\nper type", "Works per year\n+ running total", "Materialized\nview lookup"]
vals = [R[k]["ms"] for k in ("rollup_genre", "cube", "top10", "over_time", "mv_lookup")]
cols = [BLUE, BLUE, BLUE, BLUE, ORANGE]
fig, ax = plt.subplots(figsize=(8.4, 3.6))
ax.bar(range(5), vals, color=cols, width=0.62, zorder=3)
for i, v in enumerate(vals):
    ax.text(i, v * 1.15, f"{v:.1f} ms" if v >= 1 else f"{v:.3f} ms", ha="center", fontsize=9, color=INK)
ax.set_yscale("log")
ax.set_xticks(range(5)); ax.set_xticklabels(labels, fontsize=8.5)
ax.set_ylabel("Execution time (ms, log scale)", fontsize=9)
ax.set_title("OLAP queries over 354,516 works (median of 6 runs)", fontsize=11, loc="left", color=INK)
ax.set_ylim(top=max(vals) * 3)
ax.grid(axis="y", color="#e6e6e6", zorder=0); ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout(); fig.savefig(os.path.join(RESULTS_DIR, "chart_olap.png"), dpi=170); plt.close(fig)

# chart 2: works per year by type, from the window query
fig, ax = plt.subplots(figsize=(8, 3.4))
colmap = {"anime": BLUE, "manga": ORANGE, "tv": "#2c8a5a", }
for t, rows in ot.items():
    ax.plot([r[0] for r in rows], [r[1] for r in rows], label=t, color=colmap.get(t, "#7a7a7a"), linewidth=2)
ax.set_xlabel("Year of first release", fontsize=9); ax.set_ylabel("Works per year", fontsize=9)
ax.set_title("Works per year by media type", fontsize=11, loc="left", color=INK)
ax.legend(frameon=False, fontsize=9); ax.grid(axis="y", color="#e6e6e6"); ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout(); fig.savefig(os.path.join(RESULTS_DIR, "chart_over_time.png"), dpi=170); plt.close(fig)
print("saved")
