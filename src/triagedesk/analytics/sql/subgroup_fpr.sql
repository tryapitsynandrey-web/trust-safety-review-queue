-- Classifier false-positive rate by identity mention, on every test-split comment that
-- the crowd did not rate as violating any clause. A false positive is a comment where
-- at least one clause signal reaches the policy threshold. `scored` has one boolean
-- column per identity group plus `violating` and `flagged`.
WITH neg AS (SELECT * EXCLUDE (violating) FROM scored WHERE NOT violating),
long AS (
    UNPIVOT neg ON COLUMNS(* EXCLUDE (flagged, identity_any)) INTO NAME subgroup VALUE mentioned
),
rows AS (
    SELECT subgroup, flagged FROM long WHERE mentioned
    UNION ALL SELECT 'any identity', flagged FROM neg WHERE identity_any
    UNION ALL SELECT 'no identity', flagged FROM neg WHERE NOT identity_any
    UNION ALL SELECT 'all comments', flagged FROM neg
)
SELECT
    subgroup,
    count(*) AS negatives,
    count(*) FILTER (WHERE flagged) AS false_positives,
    false_positives / negatives AS fpr,
    wilson_lo(false_positives, negatives) AS lo,
    wilson_hi(false_positives, negatives) AS hi
FROM rows
GROUP BY subgroup
ORDER BY fpr DESC;
