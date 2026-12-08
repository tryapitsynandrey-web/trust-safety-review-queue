# 0003: Static report and console on GitHub Pages

**Context.** A Streamlit or FastAPI app needs hosting to be seen, and a portfolio link that is asleep or gone is worse than none.

**Decision.** Build two static pages at CI time from the run artefacts: the ops report and a review console with the queue sample embedded as JSON. The console's demo decisions stay in the visitor's browser (localStorage) and never feed a KPI. Pages hold no queue logic: every number is computed in Python and SQL first. The Pages workflow renders the committed run (`artefacts/summary.json` and `artefacts/console.json`) and does not retrain, because a retrain on a different CPU shifts classifier scores slightly and the page would stop matching the README.

**Consequences.** No live backend to break or pay for. The console cannot show real multi-user behaviour; it demonstrates the reviewer workflow, not concurrency.
