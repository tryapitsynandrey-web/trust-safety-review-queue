# Content moderation review queue: policy as code, triage, SLAs and reviewer analytics

[![CI](https://github.com/tryapitsynandrey-web/trust-safety-review-queue/actions/workflows/ci.yml/badge.svg)](https://github.com/tryapitsynandrey-web/trust-safety-review-queue/actions/workflows/ci.yml)

**TriageDesk** is a working model of a Trust & Safety review queue. Reported comments are scored by a classifier and triaged against a versioned policy into queues. A simulated reviewer rota decides them; a sample gets a QA second review, and some removals are appealed. Every step lands in an append-only audit log, and the operations numbers come out of SQL.

It is built on real comments from Civil Comments (448,000 in the release), with crowd labels and identity mentions. The classifier is trained on the train split and scores all 133,782 test comments; the simulated week draws 4,000 reported items from those. Report traffic, reviewers, their mistakes and appeals are **synthetic and seeded**, so the queue mechanics are real and the volumes are not anyone's production data.

**Live:** [ops report](https://tryapitsynandrey-web.github.io/trust-safety-review-queue/) · [review console](https://tryapitsynandrey-web.github.io/trust-safety-review-queue/console.html) (content warning: real offensive comments; severe ones are blurred until you click)

![Ops report: KPI row and the priority-versus-FIFO decision table](docs/img/report.png)

![Review console: queue list, item card with signals, cited clauses and the assistant suggestion](docs/img/console.png)

## Results

<!-- results:start -->
**Simulated week** (synthetic traffic over real comments): priority order vs first in, first out. Waits run from report to decision and cover decided items; SLA rates use the eligibility rule in docs/kpi-definitions.md.

| Measure | Priority | FIFO |
|---|---|---|
| Severity 3–4 items, median wait | 6.6 h | 7.5 h |
| Severity 3–4 items, 90th percentile wait (decided items) | 17.1 h | 14.6 h |
| Urgent queue SLA met (4 h, eligible items) | 88.6% | 66.7% |
| Specialist queue SLA met (12 h, eligible items) | 69.7% | 70.9% |
| Standard queue, 90th percentile wait (decided items) | 11.6 h | 7.4 h |
| Unresolved at week end | 164 | 158 |

Reviewer agreement on QA double reviews: κ 0.41 (n = 354). Removals overturned on appeal: 10.0% (27 of 271 appealed removals decided within the week).

**Real data**: classifier false-positive rate on comments the crowd did not rate as violating.

| Comments that mention | Non-violating comments | Flagged | FPR (95% CI) |
|---|---|---|---|
| black | 3,236 | 1,575 | 48.7% (47.0%–50.4%) |
| white | 5,594 | 2,592 | 46.3% (45.0%–47.6%) |
| muslim | 5,263 | 1,959 | 37.2% (35.9%–38.5%) |
| LGBTQ | 3,139 | 1,085 | 34.6% (32.9%–36.2%) |
| other_religions | 2,939 | 747 | 25.4% (23.9%–27.0%) |
| any identity | 45,741 | 9,019 | 19.7% (19.4%–20.1%) |
| male | 11,955 | 2,106 | 17.6% (16.9%–18.3%) |
| female | 14,082 | 2,187 | 15.5% (14.9%–16.1%) |
| all comments | 117,963 | 13,433 | 11.4% (11.2%–11.6%) |
| christian | 12,027 | 1,275 | 10.6% (10.1%–11.2%) |
| no identity | 72,222 | 4,414 | 6.1% (5.9%–6.3%) |

Generated from `artefacts/summary.json` (seed 0, policy v1, 4,000 reported items).
<!-- results:end -->

## What the numbers support

**Priority order is a trade-off, not a free win.** In this seeded week, replaying the same reports in arrival order meets the 4-hour urgent SLA 66.7% of the time; priority order meets it 88.6% of the time, and the median wait for severity 3–4 items falls from 7.5 h to 6.6 h. It costs elsewhere: among decided items, the 90th-percentile wait rises for severity 3–4 items (14.6 h to 17.1 h) and for the standard queue (7.4 h to 11.6 h), the specialist queue meets its 12-hour target slightly less often (70.9% to 69.7%), and six more items are still open at week end. My reading, not measured here: lower-priority items inside the specialist queue get passed over until their age bonus catches up, and specialist attainment stays near 70% under both orders because the simulated rota has no specialist on shift from 00:00 to 08:00. Item-level traces and a rerun with night cover would test that; both are the next experiment, not results.

**Do not let this classifier remove anything by itself.** On real test comments that the crowd did *not* rate as violating, the classifier flags 6.1% of those that mention no identity and 48.7% of those that mention Black people. This is the known Civil Comments pattern (Borkan et al., 2019) reproduced with a model trained here. The data shows which comments mention a group, not who wrote them. Policy v1 therefore uses signals only to route items to people. The only automatic action is closing a report (not removing content) when it has one report, computed severity 0 and every signal at or below 0.2. A property test checks that an item with computed severity 3–4 is never auto-closed; harmful comments the classifier scores low are a separate risk, which is why low-severity reports still reach a person unless all three conditions hold.

## How it works

```mermaid
flowchart LR
    A[CivilComments-WILDS<br/>pinned + sha256] --> B[TF-IDF + logistic regression<br/>one signal per clause]
    B --> C[Triage: severity, priority,<br/>route by policy YAML]
    C --> D[Simulated week: rota,<br/>priority vs FIFO, QA, appeals]
    D --> E[Append-only audit log]
    D --> F[DuckDB SQL KPIs]
    F --> G[artefacts/summary.json]
    G --> H[Ops report + review console<br/>static, GitHub Pages]
    G --> I[README results]
```

- **Policy as code** — [`policy/versions/v1.yaml`](src/triagedesk/policy/versions/v1.yaml): six clauses (severity 1–4, action), ordered routing rules and SLA targets. A pydantic contract rejects duplicate clauses, unknown signals and any auto-close rule that could reach a high-severity item. See [`docs/policy.md`](docs/policy.md).
- **Triage** — severity is the most severe clause whose signal reaches the threshold. Priority adds signal strength, report count, reach and an age bonus that grows for 48 hours, so an old item eventually outranks a fresh one of the next severity band down; it does not guarantee a maximum wait. Routes: urgent, specialist, standard, auto-close.
- **Simulation** — minute by minute over seven days. Specialists clear their own queue first. Both queue orders see identical arrivals, handling times and staff.
- **Policy assistant** — a mock that suggests an action, cites clause ids that must exist in the policy version, and escalates below 0.7 confidence or when equal-severity clauses disagree. It is scored against crowd labels with Cohen's κ, the bar a real LLM assistant would have to clear. A real LLM client is not part of v1.
- **Audit** — events (actor, policy version, action, clauses, rationale) are only ever appended; the application has no update or delete path, and item state is rebuilt from the log. `triagedesk audit <item_id>` prints one item's trail. This is append-only by design, not tamper-proof storage.
- **KPIs** — plain SQL files in [`analytics/sql/`](src/triagedesk/analytics/sql/) run on DuckDB. Each KPI's numerator, denominator and eligibility rule is in [`docs/kpi-definitions.md`](docs/kpi-definitions.md), and each query has a known-answer test on a hand-built fixture.

## Run it

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12–3.14. The first run downloads 91 MB and trains the classifier (about a minute).

```bash
uv sync --locked
make demo          # fetch, train, simulate, compute KPIs, build site/index.html and site/console.html
make report        # rebuild the two pages from the committed artefacts only (what GitHub Pages runs)
make test          # unit, property and known-answer SQL tests, offline
make test-data     # checks against the real release (needs make demo first)
make lint          # ruff + pyright strict
uv run triagedesk readme          # refresh the results block from artefacts/summary.json
uv run triagedesk audit 7063101   # one item's audit trail from the last run
```

## Limitations and failure modes

- Traffic, staffing, handling times, reviewer mistakes, QA and appeals are synthetic. Change the rota and the SLA numbers change; the mechanism is the point.
- "Truth" is the crowd label (at least half of raters). It is noisy near the threshold, which is also why simulated reviewers err more on those items.
- SLA clocks run in wall-clock hours. Business hours and pauses are not modelled. QA double reviews are assumed to use no queue capacity.
- Appeals are filed against 20% of removals and decided by a senior team modelled as applying the policy to the crowd label. The overturn rate (27 of 271 appeals decided within the week) is the share of appealed removals that were wrong, not an error rate over all first reviews.
- The committed results come from one run (`artefacts/summary.json` and `console.json`), and the live pages render exactly that run. Retraining on another CPU or BLAS build shifts classifier scores slightly (for toxicity, 22 of 133,782 test comments crossed 0.5 between Apple silicon and emulated x86-64 Linux), and the simulated week amplifies that because report sampling and routing depend on the scores: a rebuild on GitHub's Linux runners gave 552 severity 3–4 items instead of 587. Conclusions held in that rebuild; exact figures did not.
- Wait percentiles cover decided items only, and a review that starts before a reviewer's shift ends may finish after it.
- The subgroup false-positive rates belong to this TF-IDF model with balanced class weights; another model will give other numbers. Identity groups follow the dataset's own labels, which are themselves crowd judgements.
- The review console stores demo decisions in your browser only; they never reach a KPI.

## Data and licence

| Dataset | Use here | Licence |
|---|---|---|
| [pangwei/wilds-civilcomments](https://huggingface.co/datasets/pangwei/wilds-civilcomments) (CivilComments as released in WILDS) | comment text, crowd labels, identity mentions | CC0 |

The raw archive is downloaded at run time and not stored here. Data card: [`docs/data-cards/civil-comments.md`](docs/data-cards/civil-comments.md). Decisions: [`docs/decisions/`](docs/decisions/).

Code: MIT.
