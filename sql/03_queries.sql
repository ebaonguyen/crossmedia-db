-- Sample queries (schema cm). Run:  psql -d crossmedia -f sql/03_queries.sql
SET search_path = cm, public;

-- 1. One work across all tables (overview view merges the detail tables)
SELECT media_id, media_type, title, status, start_date, episode_count, chapter_count, page_count, avg_rating
FROM v_media_overview WHERE title = 'Fullmetal Alchemist: Brotherhood';

-- 2. Browse: top anime in a genre, via the helper function
SELECT * FROM find_media('anime', 'Gourmet', NULL, 5);

-- 3. Full-text search across every media type
SELECT media_type, title, avg_rating FROM media_item
WHERE search @@ plainto_tsquery('english', 'dragon') ORDER BY rating_count DESC LIMIT 10;

-- 4. Works that exist in several media: same title in different types
SELECT title, array_agg(DISTINCT media_type) AS types FROM media_item
GROUP BY title HAVING count(DISTINCT media_type) > 1 ORDER BY count(*) DESC LIMIT 10;

-- 5. Semi-structured (JSONB) queries on TV shows
SELECT count(*) FROM tv_detail WHERE extra @> '{"origin_country":["KR"]}';          -- uses the GIN index
SELECT m.title, (t.extra->>'popularity')::numeric AS popularity
FROM tv_detail t JOIN media_item m USING (media_id)
WHERE t.extra ? 'popularity' ORDER BY popularity DESC LIMIT 5;                      -- ? = key exists, ->> = read a key

-- 6. Creators with the most credited works
SELECT c.name, count(*) AS works FROM media_contributor mc JOIN contributor c USING (contributor_id)
GROUP BY c.name ORDER BY works DESC LIMIT 10;

-- OLAP queries (ROLLUP, CUBE, window functions, materialized view) are in sql/04_olap.sql
