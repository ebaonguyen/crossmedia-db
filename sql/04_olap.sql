-- Advanced topic 2: OLAP queries over the fact view v_work_facts
-- (one row per work; dimensions: type, format, year, decade, status, language, adult flag; measures: rating, votes).
SET search_path = cm, public;

-- 1. ROLLUP: number of works per genre, with subtotals per genre kind and per media type, and a grand total
SELECT m.media_type, g.kind, g.name AS genre, count(DISTINCT m.media_id) AS works,
       GROUPING(m.media_type, g.kind, g.name) AS grouping_id
FROM media_item m JOIN media_genre mg USING (media_id) JOIN genre g USING (genre_id)
GROUP BY ROLLUP (m.media_type, g.kind, g.name)
ORDER BY m.media_type, g.kind, works DESC;

-- 2. CUBE: how series length and status relate to rating (anime and TV; works with at least 100 ratings)
SELECT media_type, episode_bucket, status, count(*) AS works, round(avg(avg_rating), 2) AS avg_rating,
       GROUPING(media_type, episode_bucket, status) AS grouping_id
FROM v_work_facts
WHERE media_type IN ('anime', 'tv') AND episode_bucket IS NOT NULL AND rating_count >= 100
GROUP BY CUBE (media_type, episode_bucket, status)
ORDER BY grouping_id, media_type, episode_bucket, status;

-- 3. Window function: top 10 highest rated works per media type (RANK within each type)
SELECT * FROM (
  SELECT media_type, title, avg_rating, rating_count,
         RANK() OVER (PARTITION BY media_type ORDER BY avg_rating DESC, rating_count DESC) AS rk
  FROM media_item WHERE rating_count >= 1000) t
WHERE rk <= 10 ORDER BY media_type, rk;

-- 4. Window function: number of works per year by type, with a running (cumulative) total
WITH y AS (
  SELECT media_type, start_year, count(*) AS works
  FROM v_work_facts WHERE start_year BETWEEN 1980 AND 2023 GROUP BY media_type, start_year)
SELECT media_type, start_year, works,
       SUM(works) OVER (PARTITION BY media_type ORDER BY start_year) AS cumulative_works
FROM y ORDER BY media_type, start_year;

-- 5. Materialized view: the CUBE precomputed, so a dashboard reads a few hundred rows instead of re-aggregating the works
DROP MATERIALIZED VIEW IF EXISTS mv_length_cube;
CREATE MATERIALIZED VIEW mv_length_cube AS
SELECT media_type, episode_bucket, status, count(*) AS works, round(avg(avg_rating), 2) AS avg_rating,
       sum(rating_count) AS votes, GROUPING(media_type, episode_bucket, status) AS grouping_id
FROM v_work_facts
WHERE media_type IN ('anime', 'tv') AND episode_bucket IS NOT NULL AND rating_count >= 100
GROUP BY CUBE (media_type, episode_bucket, status);
-- e.g. anime rating by number of episodes:
SELECT episode_bucket, works, avg_rating FROM mv_length_cube
WHERE media_type = 'anime' AND status IS NULL AND episode_bucket IS NOT NULL AND grouping_id = 1 ORDER BY avg_rating;
