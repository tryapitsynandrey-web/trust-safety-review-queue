# Policy v1

File: [`src/triagedesk/policy/versions/v1.yaml`](../src/triagedesk/policy/versions/v1.yaml). Every audit event records the policy version it was made under.

## Clauses

| Id | Title | Signal | Severity | Action |
|---|---|---|---|---|
| TH-1 | Threats of violence | threat | 4 | remove |
| HA-1 | Attacks on a protected identity | identity_attack | 3 | remove |
| SX-1 | Sexually explicit content | sexual_explicit | 2 | remove |
| HR-1 | Insults and harassment | insult | 2 | remove |
| OB-1 | Obscene language | obscene | 1 | label |
| TX-1 | Generally toxic language | toxicity | 1 | label |

A clause *fires* when its signal is at or above 0.5. An item's severity is that of its most severe firing clause, or 0.

## Routing (first match wins)

1. Severity 4 → **urgent** (4 h SLA).
2. Severity 3 → **specialist** (12 h SLA).
3. Five or more reports → **urgent**.
4. Severity 0, every signal ≤ 0.2 and a single report → **auto-close** (the report is closed; content is never removed automatically).
5. Anything else → **standard** (24 h SLA).

Rules are checked top to bottom, so a severity-3 item with five reports goes to **specialist** (rule 2) before rule 3 is reached. Severity here is computed from classifier signals; a harmful comment the classifier scores low is not protected by the high-severity guarantee below.

## Guarantees checked in code

- An auto-close rule must cap severity below 3 and cap the signal below the firing threshold, or the policy fails to load.
- Routing raises an error instead of auto-closing a severity 3–4 item, even with a hand-edited policy.
- A property test (Hypothesis) checks both over random signals, report counts and reach.
- There is no automatic removal: see [ADR 0002](decisions/0002-no-automatic-removal.md).
