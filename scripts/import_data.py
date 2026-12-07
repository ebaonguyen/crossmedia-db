"""ETL: clean and load the four Kaggle CSVs (MyAnimeList anime + manga, TMDB TV, Goodreads books).

Usage:  python import_data.py [data_dir]      (default: ../data)
Steps: read CSV -> clean/normalise with pandas -> build one frame per table -> COPY.
Cleaning rules are documented inline and summarised in the report.
"""
import ast, io, json, os, re, sys, time
import pandas as pd
from common import connect

D = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
BOOK_GENRE_LIMIT = 100          # keep the 100 most frequent Goodreads genres
T0 = time.time()
log = lambda m: print(f"[{time.time()-T0:6.1f}s] {m}", flush=True)

def lst(x):
    """parse a python-list string like "['a', 'b']" -> list"""
    if isinstance(x, list): return x
    if not isinstance(x, str) or not x.strip(): return []
    try: return list(ast.literal_eval(x))
    except Exception: return []

def csvlist(x):
    return [s.strip() for s in x.split(",") if s.strip()] if isinstance(x, str) else []

def dates(s):
    return pd.to_datetime(s, errors="coerce").dt.date

def fix_mojibake(s):
    if isinstance(s, str) and ("Ã" in s or "â€" in s):
        try: return s.encode("cp1252").decode("utf-8")
        except Exception: return s
    return s

GENRE_MAP = {"sci-fi": ["Science Fiction"], "science fiction": ["Science Fiction"], "sci fi": ["Science Fiction"],
             "sci-fi & fantasy": ["Science Fiction", "Fantasy"], "action & adventure": ["Action", "Adventure"],
             "war & politics": ["War", "Politics"], "talk": ["Talk Show"], "slice of life": ["Slice of Life"],
             "sci-fi fantasy": ["Science Fiction", "Fantasy"], "childrens": ["Children"], "kids": ["Children"]}
def norm_genres(names):
    out = []
    for n in names:
        for g in GENRE_MAP.get(n.strip().lower(), [n.strip().title() if n.islower() else n.strip()]):
            if g not in out: out.append(g)
    return out

STATUS = {"finished_airing": "completed", "currently_airing": "ongoing", "not_yet_aired": "upcoming",
          "finished": "completed", "currently_publishing": "ongoing", "on_hiatus": "hiatus", "discontinued": "cancelled",
          "Ended": "completed", "Returning Series": "ongoing", "Canceled": "cancelled", "In Production": "ongoing",
          "Planned": "upcoming", "Pilot": "upcoming"}

# ------------------------------------------------------------------ containers
items, anime_d, manga_d, tv_d, book_d = [], [], [], [], []
aliases, extids, genre_links, contrib_links = [], [], [], []
nid = [0]
pub = {}   # publishing fields that live in the anime/manga/tv detail tables (books have none)
def add_item(mtype, title, orig, status, sd, ed, syn, poster, adult, rating, rcount, fmt, extra):
    nid[0] += 1
    if pd.notna(ed) and pd.notna(sd) and ed < sd: ed = None
    items.append(dict(media_id=nid[0], media_type=mtype, title=title, synopsis=syn, poster_url=poster,
                      avg_rating=rating, rating_count=int(rcount or 0),
                      fmt=(mtype, fmt) if isinstance(fmt, str) and fmt else None))
    pub[nid[0]] = dict(original_title=orig, status=status, start_date=sd, end_date=ed, is_adult=bool(adult),
                       extra=json.dumps({k: v for k, v in extra.items() if v is not None and v == v}))
    return nid[0]
def nn(x): return None if (x is None or (isinstance(x, float) and x != x) or x is pd.NaT) else x
def pos(x):
    x = nn(x)
    return int(x) if x is not None and x > 0 else None

# ------------------------------------------------------------------ ANIME
log("reading anime")
a = pd.read_csv(f"{D}/anime.csv" if os.path.exists(f"{D}/anime.csv") else f"{D}/22d12ea6-anime.csv", low_memory=False)
a = a.dropna(subset=["title"]).drop_duplicates("anime_id")
a["sd"], a["ed"] = dates(a.start_date), dates(a.end_date)
a["mins"] = pd.to_timedelta(a.episode_duration, errors="coerce").dt.total_seconds() / 60
for r in a.itertuples():
    mid = add_item("anime", r.title, nn(r.title_japanese), STATUS.get(r.status, "unknown"), nn(r.sd), nn(r.ed),
                   nn(r.synopsis), nn(r.main_picture), r.rating == "rx", nn(r.score), nn(r.scored_by), r.type,
                   dict(members=nn(r.members), favorites=nn(r.favorites), background=nn(r.background),
                        trailer_url=nn(r.trailer_url), approved=bool(r.approved)))
    anime_d.append((mid, pos(r.episodes), round(r.mins, 1) if r.mins and r.mins > 0 else None, nn(r.source), nn(r.rating),
                    nn(r.start_season), None if pd.isna(r.start_year) else int(r.start_year), nn(r.broadcast_day), nn(r.broadcast_time)))
    extids.append((mid, "myanimelist_anime", str(r.anime_id), nn(r.url)))
    if nn(r.title_english): aliases.append((mid, r.title_english, "english"))
    if nn(r.title_japanese): aliases.append((mid, r.title_japanese, "japanese"))
    for s in lst(r.title_synonyms): aliases.append((mid, s, "synonym"))
    for col, kind in (("genres", "genre"), ("themes", "theme"), ("demographics", "demographic")):
        for g in norm_genres(lst(getattr(r, col))): genre_links.append((mid, g, kind))
    for col, role in (("studios", "studio"), ("producers", "producer"), ("licensors", "licensor")):
        for c in lst(getattr(r, col)): contrib_links.append((mid, c, "company", role))
log(f"anime: {len(a)}")

# ------------------------------------------------------------------ MANGA
log("reading manga")
m = pd.read_csv(f"{D}/manga.csv", low_memory=False).dropna(subset=["title"]).drop_duplicates("manga_id")
m["sd"], m["ed"] = dates(m.start_date), dates(m.end_date)
for r in m.itertuples():
    gl = lst(r.genres)
    mid = add_item("manga", r.title, nn(r.title_japanese), STATUS.get(r.status, "unknown"), nn(r.sd), nn(r.ed),
                   nn(r.synopsis), nn(r.main_picture), ("Hentai" in gl) or ("Erotica" in gl), nn(r.score), nn(r.scored_by), r.type,
                   dict(members=nn(r.members), favorites=nn(r.favorites), background=nn(r.background)))
    manga_d.append((mid, pos(r.volumes), pos(r.chapters)))
    extids.append((mid, "myanimelist_manga", str(r.manga_id), nn(r.url)))
    if nn(r.title_english): aliases.append((mid, r.title_english, "english"))
    if nn(r.title_japanese): aliases.append((mid, r.title_japanese, "japanese"))
    for s in lst(r.title_synonyms): aliases.append((mid, s, "synonym"))
    for col, kind in (("genres", "genre"), ("themes", "theme"), ("demographics", "demographic")):
        for g in norm_genres(lst(getattr(r, col))): genre_links.append((mid, g, kind))
    for s in lst(r.serializations): contrib_links.append((mid, s, "company", "magazine"))
    for au in lst(r.authors):
        nm = f"{au.get('first_name','')} {au.get('last_name','')}".strip()
        if not nm: continue
        roles = {"Story & Art": ["story", "art"], "Story": ["story"], "Art": ["art"]}.get(au.get("role"), ["author"])
        for ro in roles: contrib_links.append((mid, nm, "person", ro))
log(f"manga: {len(m)}")

# ------------------------------------------------------------------ TV (TMDB)
log("reading tv")
t = pd.read_csv(f"{D}/TMDB_tv_dataset_v3.csv", low_memory=False)
n0 = len(t)
t = t[t.name.fillna("").str.strip() != ""]
t = t.sort_values("vote_count", ascending=False).drop_duplicates("id")      # 3,934 duplicate ids
log(f"tv: dropped {n0-len(t)} duplicate ids")
t["sd"], t["ed"] = dates(t.first_air_date), dates(t.last_air_date)
for r in t.itertuples():
    rating = r.vote_average if (r.vote_count and r.vote_count > 0) else None      # 0 with no votes = unrated
    mid = add_item("tv", r.name, nn(r.original_name) if r.original_name != r.name else None, STATUS.get(r.status, "unknown"),
                   nn(r.sd), nn(r.ed), nn(r.overview), ("https://image.tmdb.org/t/p/w500" + r.poster_path) if nn(r.poster_path) else None,
                   r.adult, nn(rating), nn(r.vote_count), r.type,
                   dict(popularity=nn(r.popularity), homepage=nn(r.homepage), origin_country=csvlist(r.origin_country) or None,
                        languages=csvlist(r.languages) or None))
    tv_d.append((mid, pos(r.number_of_seasons), pos(r.number_of_episodes), pos(r.episode_run_time), nn(r.type),
                 nn(r.original_language), None if pd.isna(r.in_production) else bool(r.in_production), nn(r.tagline)))
    extids.append((mid, "tmdb_tv", str(r.id), f"https://www.themoviedb.org/tv/{r.id}"))
    for g in norm_genres(csvlist(r.genres)): genre_links.append((mid, g, "genre"))
    for c in csvlist(r.created_by): contrib_links.append((mid, c, "person", "creator"))
    for c in csvlist(r.networks): contrib_links.append((mid, c, "company", "network"))
    for c in csvlist(r.production_companies): contrib_links.append((mid, c, "company", "production company"))
log(f"tv: {len(t)}")

# ------------------------------------------------------------------ BOOKS
log("reading books")
b = pd.read_csv(f"{D}/GoodReads_100k_books.csv", low_memory=False)
b = b.dropna(subset=["title"]).drop_duplicates("link")
b["gid"] = b.link.str.extract(r"/show/(\d+)")[0]
b = b.drop_duplicates("gid")
BF = {"paperback": "Paperback", "hardcover": "Hardcover", "ebook": "Ebook", "kindle edition": "Ebook", "nook": "Ebook",
      "mass market paperback": "Mass market paperback", "audio cd": "Audiobook", "audiobook": "Audiobook",
      "audible audio": "Audiobook", "board book": "Board book"}
b["fmt"] = b.bookformat.fillna("").str.strip().str.lower().map(BF).fillna("Other")
gcount = b.genre.map(csvlist).explode().value_counts()
keep = set(gcount.head(BOOK_GENRE_LIMIT).index)
log(f"books: {len(b)} (kept top {BOOK_GENRE_LIMIT} of {len(gcount)} genres)")
for r in b.itertuples():
    mid = add_item("book", fix_mojibake(r.title), None, "unknown", None, None, nn(r.desc), nn(r.img), False,
                   round(r.rating * 2, 2) if r.rating and r.rating > 0 else None, nn(r.totalratings), r.fmt, {})
    book_d.append((mid, pos(r.pages), nn(r.isbn), pos(r.reviews) or 0))
    extids.append((mid, "goodreads", str(r.gid), nn(r.link)))
    for g in norm_genres([g for g in csvlist(r.genre) if g in keep]): genre_links.append((mid, g, "genre"))
    for au in csvlist(fix_mojibake(r.author)): contrib_links.append((mid, au, "person", "author"))

# ------------------------------------------------------------------ build lookup tables
log("building lookups")
fmt_df = pd.DataFrame(sorted({i["fmt"] for i in items if i["fmt"]}), columns=["media_type", "name"])
fmt_df["format_id"] = range(1, len(fmt_df) + 1)
fmt_id = {(r.media_type, r.name): r.format_id for r in fmt_df.itertuples()}
it = pd.DataFrame(items)
it["format_id"] = it.fmt.map(lambda x: fmt_id.get(x) if x else None)

gl = pd.DataFrame(genre_links, columns=["media_id", "name", "kind"]).drop_duplicates()
gen = gl[["name", "kind"]].drop_duplicates().sort_values(["kind", "name"]).reset_index(drop=True)
gen["genre_id"] = gen.index + 1
mg = gl.merge(gen, on=["name", "kind"])[["media_id", "genre_id"]].drop_duplicates()

cl = pd.DataFrame(contrib_links, columns=["media_id", "name", "kind", "role"]).drop_duplicates()
cl["name"] = cl.name.str.strip()
con = cl[["name", "kind"]].drop_duplicates().reset_index(drop=True)
con["contributor_id"] = con.index + 1
roles = pd.DataFrame(sorted(cl.role.unique()), columns=["name"]); roles["role_id"] = roles.index + 1
mc = cl.merge(con, on=["name", "kind"]).merge(roles.rename(columns={"name": "role"}), on="role")[["media_id", "contributor_id", "role_id"]].drop_duplicates()

al = pd.DataFrame(aliases, columns=["media_id", "alias", "alias_kind"]).drop_duplicates()
al = al[al.alias.str.strip() != ""]

# ------------------------------------------------------------------ load
conn = connect(); cur = conn.cursor()
def copy(table, df, cols):
    buf = io.StringIO()
    df[cols].to_csv(buf, index=False, header=False, na_rep="\\N")
    buf.seek(0)
    cur.copy_expert(f"COPY {table} ({','.join(cols)}) FROM STDIN WITH (FORMAT csv, NULL '\\N')", buf)
    log(f"  loaded {table}: {len(df):,}")

cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sql", "01_schema.sql")).read())
cur.execute("SET search_path = cm")
cur.execute("INSERT INTO media_format (media_type, name) VALUES " + ",".join(
    cur.mogrify("(%s::media_type_t,%s)", (r.media_type, r.name)).decode() for r in fmt_df.itertuples()))
cur.execute("SELECT format_id, media_type::text, name FROM media_format")
real = {(mt, n): i for i, mt, n in cur.fetchall()}
it["format_id"] = it.fmt.map(lambda x: real.get(x) if x else None)
it["format_id"] = it.format_id.astype("Int64")
copy("media_item", it, ["media_id", "media_type", "title", "synopsis", "poster_url", "avg_rating", "rating_count", "format_id"])
cur.execute("SELECT setval(pg_get_serial_sequence('media_item','media_id'), (SELECT max(media_id) FROM media_item))")
for tbl, rows, cols in [
    ("anime_detail", anime_d, ["media_id", "episode_count", "episode_minutes", "source_material", "age_rating", "season", "season_year", "broadcast_day", "broadcast_time"]),
    ("manga_detail", manga_d, ["media_id", "volume_count", "chapter_count"]),
    ("tv_detail", tv_d, ["media_id", "season_count", "episode_count", "runtime_minutes", "show_type", "original_language", "in_production", "tagline"]),
    ("book_detail", book_d, ["media_id", "page_count", "isbn", "review_count"])]:
    df = pd.DataFrame(rows, columns=cols)
    if tbl != "book_detail":                       # add the publishing columns for anime / manga / tv
        pcols = ["original_title", "status", "start_date", "end_date", "is_adult", "extra"]
        df = df.join(pd.DataFrame.from_dict(pub, orient="index")[pcols], on="media_id")
        cols = cols + pcols
    for c in df.columns:
        if c in ("media_id", "episode_count", "episode_minutes", "season_year", "volume_count", "chapter_count", "season_count", "runtime_minutes", "page_count", "review_count"):
            df[c] = df[c].astype("Float64").round(1) if c == "episode_minutes" else df[c].astype("Int64")
    copy(tbl, df, cols)
copy("title_alias", al, ["media_id", "alias", "alias_kind"])
ex = pd.DataFrame(extids, columns=["media_id", "source", "source_id", "url"])
copy("external_id", ex, ["media_id", "source", "source_id", "url"])
gen["kind"] = gen.kind
cur.execute("INSERT INTO genre (name, kind) SELECT * FROM (VALUES " + ",".join(
    cur.mogrify("(%s,%s)", (r.name, r.kind)).decode() for r in gen.itertuples()) + ") v(n,k) ORDER BY k, n")
cur.execute("SELECT genre_id, name, kind FROM genre"); gmap = {(n, k): i for i, n, k in cur.fetchall()}
gl2 = gl.copy(); gl2["genre_id"] = [gmap[(n, k)] for n, k in zip(gl2.name, gl2.kind)]
copy("media_genre", gl2.drop_duplicates(["media_id", "genre_id"]), ["media_id", "genre_id"])
cur.execute("INSERT INTO contributor_role (name) VALUES " + ",".join(cur.mogrify("(%s)", (n,)).decode() for n in roles.name))
cur.execute("SELECT role_id, name FROM contributor_role"); rmap = {n: i for i, n in cur.fetchall()}
buf = io.StringIO(); con[["name", "kind"]].to_csv(buf, index=False, header=False); buf.seek(0)
cur.copy_expert("COPY contributor (name, kind) FROM STDIN WITH (FORMAT csv)", buf); log(f"  loaded contributor: {len(con):,}")
cur.execute("SELECT contributor_id, name, kind FROM contributor"); cmap = {(n, k): i for i, n, k in cur.fetchall()}
cl2 = cl.copy(); cl2["contributor_id"] = [cmap[(n, k)] for n, k in zip(cl2.name, cl2.kind)]; cl2["role_id"] = cl2.role.map(rmap)
copy("media_contributor", cl2.drop_duplicates(["media_id", "contributor_id", "role_id"]), ["media_id", "contributor_id", "role_id"])
cur.execute("VACUUM ANALYZE")        # sets the visibility map so index-only scans work
cur.execute("""SELECT 'media_item', count(*) FROM media_item UNION ALL SELECT 'genre', count(*) FROM genre
 UNION ALL SELECT 'media_genre', count(*) FROM media_genre UNION ALL SELECT 'contributor', count(*) FROM contributor
 UNION ALL SELECT 'media_contributor', count(*) FROM media_contributor UNION ALL SELECT 'title_alias', count(*) FROM title_alias""")
for n, c in cur.fetchall(): print(f"  {n:<18}{c:>10,}")
log("done")
