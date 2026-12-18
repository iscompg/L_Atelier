-- Pilot metrics for one restaurant and period. Reads only. Set the four values, then run:
--   psql -d DATABASE -v restaurant=2 -v since=2027-01-04 -v until=2027-01-31 -v tz=Asia/Kolkata -f docs/pilot_metrics.sql
-- "records" is how many records each figure rests on. An empty value means nothing was recorded; it does not mean zero.
BEGIN TRANSACTION READ ONLY;
SELECT set_config('arora.restaurant_id', :'restaurant', true);
WITH o AS (
    SELECT o.id, o.status, o.created_at::timestamptz AS received,
        max(e.occurred_at) FILTER (WHERE e.status = 'preparing') AS started,
        max(e.occurred_at) FILTER (WHERE e.status = 'completed') AS completed
    FROM orders o LEFT JOIN order_events e ON e.order_id = o.id
    WHERE (o.created_at::timestamptz AT TIME ZONE :'tz')::date BETWEEN :'since'::date AND :'until'::date
    GROUP BY o.id, o.status, o.created_at
), t AS (
    SELECT *, extract(epoch FROM started - received)::numeric / 60 AS wait, extract(epoch FROM completed - started)::numeric / 60 AS work FROM o
), m AS (
    SELECT * FROM inventory_movements WHERE (occurred_at AT TIME ZONE :'tz')::date BETWEEN :'since'::date AND :'until'::date
), p AS (
    SELECT * FROM monitor_proposal WHERE restaurant_id = :'restaurant'::int AND (created_at AT TIME ZONE :'tz')::date BETWEEN :'since'::date AND :'until'::date
), a AS (
    SELECT * FROM monitor_alert WHERE restaurant_id = :'restaurant'::int AND kind = 'blocked_order'
        AND (first_seen AT TIME ZONE :'tz')::date BETWEEN :'since'::date AND :'until'::date
)
SELECT 'orders completed, percent' AS metric, round(100.0 * count(*) FILTER (WHERE status = 'completed') / nullif(count(*), 0), 1) AS value, count(*) AS records FROM o
UNION ALL SELECT 'orders cancelled, percent', round(100.0 * count(*) FILTER (WHERE status = 'cancelled') / nullif(count(*), 0), 1), count(*) FROM o
UNION ALL SELECT 'wait before start, mean minutes', round(avg(wait), 1), count(wait) FROM t
UNION ALL SELECT 'wait before start, 90th percentile', round(percentile_cont(0.9) WITHIN GROUP (ORDER BY wait)::numeric, 1), count(wait) FROM t
UNION ALL SELECT 'wait before start, longest', round(max(wait), 1), count(wait) FROM t
UNION ALL SELECT 'preparation, mean minutes', round(avg(work), 1), count(work) FROM t
UNION ALL SELECT 'preparation, 90th percentile', round(percentile_cont(0.9) WITHIN GROUP (ORDER BY work)::numeric, 1), count(work) FROM t
UNION ALL SELECT 'blocked-order alerts per day', round(count(*)::numeric / (:'until'::date - :'since'::date + 1), 2), count(*) FROM a
UNION ALL SELECT 'delivery lead time, mean days', round((avg(extract(epoch FROM occurred_at - ordered_at)) / 86400)::numeric, 1), count(ordered_at) FROM m WHERE kind = 'delivery'
UNION ALL SELECT 'waste entries', count(*), count(*) FROM m WHERE kind = 'waste'
UNION ALL SELECT 'recommendations approved, percent of reviewed', round(100.0 * count(*) FILTER (WHERE status = 'approved')
    / nullif(count(*) FILTER (WHERE status IN ('approved', 'rejected')), 0), 1), count(*) FILTER (WHERE status IN ('approved', 'rejected')) FROM p
UNION ALL SELECT 'recommendations never reviewed', count(*) FILTER (WHERE status = 'expired'), count(*) FROM p;
COMMIT;
