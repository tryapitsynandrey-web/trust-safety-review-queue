-- SLA attainment per human queue.
-- Eligible: every routed item that was decided by week end, plus open items already
-- older than their target at week end (known breaches). Open items still inside target
-- are excluded because their outcome is unknown.
WITH t AS (
    SELECT
        i.queue,
        s.target_h,
        date_diff('second', i.arrival, coalesce(i.decided_at, $week_end)) / 3600.0 AS hours,
        i.decided_at IS NOT NULL AS decided
    FROM items i
    JOIN sla_targets s USING (queue)
)
SELECT
    queue,
    any_value(target_h) AS target_h,
    count(*) FILTER (WHERE decided OR hours > target_h) AS eligible,
    count(*) FILTER (WHERE decided AND hours <= target_h) AS met,
    met / nullif(eligible, 0) AS attainment,
    median(hours) FILTER (WHERE decided) AS median_h,
    quantile_cont(hours, 0.9) FILTER (WHERE decided) AS p90_h,
    count(*) FILTER (WHERE NOT decided) AS open_at_week_end
FROM t
GROUP BY queue
ORDER BY target_h;
