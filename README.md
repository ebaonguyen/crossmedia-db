# Cross-Media Management System

DB 157B final project. One PostgreSQL database for anime, manga, TV shows and books (354,516 real works loaded from four public Kaggle datasets), with experiments on indexing, OLAP queries and semi-structured (JSONB) data.

## Project objective
Store anime, manga, TV shows and books in one normalized schema so a web application could browse and search them across media, and use the database to study three advanced topics:
1. **Indexing and query optimization:** B+-tree and composite indexes compared with `EXPLAIN (ANALYZE, BUFFERS)`, plus a scalability test.
2. **OLAP queries:** `ROLLUP` genre counts, `CUBE` over series length and status, `GROUPING()`, `RANK()` top 10 per media type, works per year with a running total, and a materialized view.
3. **Semi-structured data:** a JSONB `extra` column for source-specific fields, with a GIN index.

## Software requirements
- PostgreSQL 16 or newer (tested on 16 on Linux and 18 on Windows) with `psql`
- Python 3.10 or newer
- Python packages in `requirements.txt`: psycopg2-binary, pandas, matplotlib, python-dotenv

## Installation
```
git clone <this repository>
cd <repository folder>
python -m venv venv
venv\Scripts\activate            # Windows   (Linux/macOS: source venv/bin/activate)
pip install -r requirements.txt
```

## Database setup
1. Make sure the PostgreSQL server is running, then create the database:
   ```
   psql -U postgres -c "CREATE DATABASE crossmedia"
   ```
2. Copy `.env.example` to `.env` and set your connection details (`PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`). `.env` is git-ignored. Use `PGPORT=5432` for a default install, or the port your server listens on (for example 5433 if another PostgreSQL is already installed).
3. Get the data. Either use the **sample data** already in `data/sample/` (300 rows from each dataset, 1,200 works, enough to run everything), or download the **full datasets** from Kaggle (about 270 MB, free account required) and put the CSVs in `data/`:

   | File(s) | Contents | Download |
   |---|---|---|
   | `anime.csv` (may be named `22d12ea6-anime.csv`), `manga.csv` | MyAnimeList anime and manga | https://www.kaggle.com/datasets/andreuvallhernndez/myanimelist |
   | `TMDB_tv_dataset_v3.csv` | TMDB television series | https://www.kaggle.com/datasets/asaniczka/full-tmdb-tv-shows-dataset-2023-150k-shows |
   | `GoodReads_100k_books.csv` | Goodreads books | https://www.kaggle.com/datasets/mdhamani/goodreads-books-100k |

   No movie dataset is used: the TMDB file contains only TV series, so `movie_detail` stays empty.
4. Create the schema and load the data (the importer runs `sql/01_schema.sql` itself, bulk-loads with `COPY`, then runs `VACUUM ANALYZE`):
   ```
   python scripts/import_data.py              # full data in data/   (about 1 minute)
   python scripts/import_data.py data/sample  # or the sample data   (a few seconds)
   ```
   Expected result with the full data: 354,516 works, 856,404 genre links, 169,646 contributors, 630,240 credits, 223,754 alternative titles.

## How to execute the project
```
python scripts/run_index_experiment.py   # indexing + JSONB experiments -> results/index_results.json, charts, plans.txt
python scripts/run_olap_experiment.py    # OLAP experiments -> results/olap_results.json, charts, olap_plans.txt
psql -d crossmedia -f sql/03_queries.sql # example browse, search and JSONB queries
psql -d crossmedia -f sql/04_olap.sql    # OLAP queries and the materialized view
```
In `psql`, run `\encoding UTF8` and `SET search_path = cm, public;` first (all tables are in schema `cm`). The experiments are meant for the full data; on the sample they run but the speedups are not meaningful.

To try an index by hand (see `sql/02_indexes.sql`):
```sql
EXPLAIN (ANALYZE, BUFFERS) SELECT media_id FROM media_genre
WHERE genre_id = (SELECT genre_id FROM genre WHERE name = 'Gourmet' AND kind = 'genre');   -- Parallel Seq Scan
CREATE INDEX idx_mg_genre ON media_genre (genre_id, media_id);
VACUUM ANALYZE media_genre;
-- run the same EXPLAIN again: Index Only Scan, about 0.1 ms instead of about 70 ms
```

## Schema (schema `cm`, 14 tables, see `diagrams/er_diagram.png`)
- `media_item` holds only the columns every dataset has: type, title, synopsis, poster, rating, rating count, format and a search vector.
- `anime_detail`, `manga_detail`, `tv_detail`, `book_detail`, `movie_detail` are 1:1 detail tables. A composite foreign key `(media_id, media_type)` keeps each row in its own type. The first three also hold original title, status, dates, adult flag and the JSONB `extra`, because books have none of these.
- Lookup and connector tables: `media_format`, `title_alias`, `external_id`, `genre` + `media_genre`, `contributor` + `contributor_role` + `media_contributor`.
- Views `v_media_overview`, `v_media_genres`, `v_work_facts` (OLAP fact view); function `find_media`; a trigger for `updated_at`.

## Repository layout
```
sql/       01_schema.sql, 02_indexes.sql, 03_queries.sql, 04_olap.sql
scripts/   import_data.py, run_index_experiment.py, run_olap_experiment.py, common.py
data/      sample/ (committed sample CSVs); full CSVs go here (git-ignored)
results/   experiment output: JSON, charts, EXPLAIN plans
diagrams/  ER diagram and architecture diagram
```

## Team responsibilities
Solo project: schema design, import pipeline, SQL, experiments and documentation by the author.

## Future enhancements
- A movie dataset and a franchise table linking adaptations across media (no source provided one)
- Better contributor identity than name matching
- A web front end using `find_media`
- Concurrency experiments on a hot counter such as page views
- Measuring insert cost as indexes are added, and more index types (partial, hash, trigram)
