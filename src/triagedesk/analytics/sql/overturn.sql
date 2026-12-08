-- Removals reversed on appeal, among appeals decided within the week.
WITH a AS (
    SELECT count(*) AS n, count(*) FILTER (WHERE overturned) AS k
    FROM items
    WHERE overturned IS NOT NULL
)
SELECT
    n AS appeals_decided,
    k AS overturned,
    k / nullif(n, 0) AS rate,
    wilson_lo(k, n) AS lo,
    wilson_hi(k, n) AS hi
FROM a;
