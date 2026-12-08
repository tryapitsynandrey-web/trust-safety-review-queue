-- Human decisions per reviewer per day.
SELECT reviewer, CAST(decided_at AS DATE) AS day, count(*) AS decisions
FROM items
WHERE decided_at IS NOT NULL AND reviewer <> 'system'
GROUP BY ALL
ORDER BY reviewer, day;
