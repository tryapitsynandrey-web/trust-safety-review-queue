-- Open human-queue items at the end of every hour, by age.
WITH hours AS (
    SELECT $week_start + to_hours(h) AS at FROM range(1, 169) r(h)
)
SELECT
    h.at,
    count(*) FILTER (WHERE age_h < 4) AS under_4h,
    count(*) FILTER (WHERE age_h >= 4 AND age_h < 24) AS h4_to_24,
    count(*) FILTER (WHERE age_h >= 24) AS over_24h
FROM hours h
LEFT JOIN LATERAL (
    SELECT date_diff('second', i.arrival, h.at) / 3600.0 AS age_h
    FROM items i
    WHERE i.queue <> 'auto_close'
      AND i.arrival <= h.at
      AND (i.decided_at IS NULL OR i.decided_at > h.at)
) open_items ON true
GROUP BY h.at
ORDER BY h.at;
