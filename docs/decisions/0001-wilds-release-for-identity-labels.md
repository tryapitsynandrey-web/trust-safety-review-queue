# 0001: Use the WILDS release of Civil Comments

**Context.** The plan named `google/civil_comments`. Its Hugging Face release has the seven toxicity labels but none of the identity-mention columns, and the subgroup false-positive rate is one of the analyses a Trust & Safety team actually needs.

**Decision.** Use the WILDS mirror `pangwei/wilds-civilcomments` (CC0), pinned by revision and sha256. It carries the same comments and labels plus identity fractions, and has an official train/test split.

**Consequences.** One 91 MB archive instead of Parquet shards; the loader reads the CSV member once and caches it as Parquet next to the verified archive. The data card cites both the original paper and WILDS.
