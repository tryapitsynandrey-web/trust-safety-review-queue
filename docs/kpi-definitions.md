# KPI definitions

Every KPI is computed by a SQL file in `src/triagedesk/analytics/sql/` on DuckDB, from the run outputs (`items`, `qa`) or from the scored test split. Week: Monday 2026-11-30 00:00 to Monday 2026-12-07 00:00 (simulated clock).

| KPI | Numerator | Denominator / eligibility | SQL |
|---|---|---|---|
| SLA attainment, per queue | Items decided within the queue's target (urgent 4 h, specialist 12 h, standard 24 h), measured from report to decision | Items decided during the week, plus items still open at week end that are already older than the target. Open items still inside target are excluded: their outcome is unknown. Auto-closed items have no SLA. | `sla.sql` |
| SLA met, human queues (KPI tile) | Sum of met over urgent, specialist, standard | Sum of eligible over the same queues | computed from `sla.sql` |
| Backlog by age | Open human-queue items at the end of each hour, split into under 4 h, 4–24 h, over 24 h since report | One row per hour, 168 hours | `backlog.sql` |
| Throughput | Human decisions | Per reviewer-day with at least one decision (days off are not counted as zero) | `throughput.sql` |
| Reviewer agreement (κ) | Cohen's κ between the first decision and an independent QA second decision on the same item | Human-queue decisions sampled for QA (10%) | `kappa.sql` |
| Overturned on appeal | Removals reversed on appeal (the appeal team applies the policy to the crowd label) | Appeals against removals filed and decided inside the week (20% of removals are appealed); 95% Wilson interval | `overturn.sql` |
| Classifier false-positive rate by identity (signal threshold 0.5) | Comments where any clause signal is at or above the policy threshold | Test-split comments the crowd did not rate as violating any clause (every policy attribute below 0.5); a comment belongs to a group when at least half of identity raters said it mentions it; 95% Wilson interval | `subgroup_fpr.sql` |
| Assistant agreement | Assistant suggestions equal to the crowd-label action; also κ | Human-queue items decided during the week | `assistant.sql`, `kappa.sql` |

The priority-versus-FIFO comparison reruns the same simulated week with the other queue order and applies the same SLA query; wait percentiles use decided items only.

One caveat on SLA attainment: open items still inside their target are left out (right-censored). Items that arrive late in the week and later breach are not counted, so the week-end figure can read slightly high for queues with a long target. A survival estimate (Kaplan–Meier on time to decision) would handle this; with 164 of 4,000 items open at week end and most of them in the standard queue, it was not worth the extra machinery here.
