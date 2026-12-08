-- Cohen's kappa between two label columns, "first" and "second", in the `pairs` view.
WITH n AS (SELECT count(*)::DOUBLE AS n FROM pairs),
po AS (SELECT count(*) FILTER (WHERE "first" = "second") / any_value(n.n) AS po FROM pairs, n),
marg AS (
    SELECT a.label, coalesce(f.c, 0) / n.n AS pf, coalesce(s.c, 0) / n.n AS ps
    FROM (SELECT "first" AS label FROM pairs UNION SELECT "second" FROM pairs) a
    CROSS JOIN n
    LEFT JOIN (SELECT "first" AS label, count(*) AS c FROM pairs GROUP BY 1) f USING (label)
    LEFT JOIN (SELECT "second" AS label, count(*) AS c FROM pairs GROUP BY 1) s USING (label)
),
pe AS (SELECT sum(pf * ps) AS pe FROM marg)
SELECT
    (SELECT n FROM n)::BIGINT AS n,
    po,
    pe,
    CASE WHEN pe < 1 THEN (po - pe) / (1 - pe) END AS kappa
FROM po, pe;
