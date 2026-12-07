-- Secondary indexes. Advanced topic 1 measures E1 and E2 (B+-trees); E3 is the GIN index of the JSONB topic.
SET search_path = cm, public;

-- E1: B+-tree on the connector table: "all works in genre X" (the PK starts with media_id, so it cannot help)
CREATE INDEX idx_mg_genre ON media_genre (genre_id, media_id);
-- E2: composite B+-tree on TV shows: filter by status (equality), then range / order by first air date
CREATE INDEX idx_tv_status_start ON tv_detail (status, start_date);
-- E3 (semi-structured topic): GIN on the JSONB column of tv_detail
CREATE INDEX idx_tv_extra_gin ON tv_detail USING GIN (extra);
-- supports the full-text search in find_media()
CREATE INDEX idx_media_search ON media_item USING GIN (search);
