# 0002: Signals route items; they never remove them

**Context.** On the real test split, the classifier flags non-violating comments that mention Black people about eight times as often as comments that mention no identity (see the results table). Automatic removal on these signals would hit comments that mention these groups hardest. The data records which groups a comment mentions, not who wrote it.

**Decision.** Policy v1 has no automatic removal. Signals decide the route and the priority; a person decides the action. The only automatic action is closing (not removing) a single report with computed severity 0 and every signal at or below 0.2, and the policy loader rejects any auto-close rule that could reach severity 3–4.

**Consequences.** More human workload than an automated-removal design would need. This repo does not simulate that alternative, so the extra cost is a trade-off accepted on principle, not a measured number.
