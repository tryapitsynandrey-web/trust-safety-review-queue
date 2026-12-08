-- Mock assistant against the crowd-label truth and against the human reviewer,
-- on human-queue items that a reviewer decided.
SELECT
    count(*) AS n,
    avg((assistant_action = truth)::INT) AS agree_with_truth,
    avg((assistant_action = action)::INT) AS agree_with_reviewer,
    avg(assistant_escalate::INT) AS escalation_rate,
    avg((assistant_action = truth)::INT) FILTER (WHERE NOT assistant_escalate) AS agree_when_confident,
    count(*) FILTER (WHERE NOT assistant_escalate) AS n_confident
FROM items
WHERE queue <> 'auto_close' AND action IS NOT NULL;
