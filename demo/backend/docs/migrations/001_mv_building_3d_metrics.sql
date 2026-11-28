-- Optional migration: precompute SFCGAL 3D building metrics to avoid ~300ms/row runtime overhead.
-- Apply manually on PostgreSQL/PostGIS with DDL privileges (the FastAPI app itself runs read-only).

CREATE MATERIALIZED VIEW IF NOT EXISTS public.mv_building_3d_metrics AS
SELECT *
FROM public.v_building_3d_metrics;

CREATE UNIQUE INDEX IF NOT EXISTS uq_mv_building_3d_metrics_id
    ON public.mv_building_3d_metrics (structure_id);

CREATE INDEX IF NOT EXISTS idx_mv_building_3d_metrics_geom
    ON public.mv_building_3d_metrics USING gist (geom);

-- Run after updating urban_structure geometries:
-- REFRESH MATERIALIZED VIEW CONCURRENTLY public.mv_building_3d_metrics;
