-- Drivestral application schema.
-- Run inside the application database (drivestral); ch.bootstrap() creates it.
-- One row per (zone, hour). Source timestamps are hourly wall-clock labels and are
-- stored as DateTime('UTC') labels on purpose: the 4,344-hour grid has no DST gaps,
-- so reinterpreting it in America/New_York would shift or reject rows.

CREATE TABLE IF NOT EXISTS zone_lookup
(
    location_id  UInt16,
    borough      LowCardinality(String),
    zone_name    LowCardinality(String),
    service_zone LowCardinality(String)
)
ENGINE = MergeTree
ORDER BY location_id;

CREATE TABLE IF NOT EXISTS hourly_zone_demand
(
    zone_id      LowCardinality(String),
    location_id  UInt16,
    borough      LowCardinality(String),
    zone_name    LowCardinality(String),
    service_zone LowCardinality(String),
    ts           DateTime('UTC'),
    pickups      UInt32,
    source       LowCardinality(String) DEFAULT 'uber_tlc_2015',
    ingested_at  DateTime('UTC') DEFAULT now('UTC')
)
ENGINE = MergeTree
ORDER BY (borough, zone_id, ts);

-- Aggregation used by the operator dashboard and by the Data Agent later on.
CREATE OR REPLACE VIEW borough_hourly_demand AS
SELECT
    borough,
    ts,
    sum(pickups) AS pickups
FROM hourly_zone_demand
GROUP BY borough, ts;
