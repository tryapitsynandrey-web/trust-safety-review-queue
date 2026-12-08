# Data card: CivilComments (WILDS release)

- **Source:** Hugging Face `pangwei/wilds-civilcomments`, revision `9f6125cf264d61ea1ea19937f430900077b6bdfb`, file `civilcomments_v1.0.tar.gz`, sha256 `cfc65ff0cfc9e91f9afd2856d2212076ebb94deebfb6c5a1b2a32ccd97149b5f`. A mirror of the WILDS CodaLab release (Koh et al., 2021) of the Civil Comments data (Borkan et al., 2019).
- **Licence:** CC0 (public domain dedication), as declared by WILDS.
- **Content:** 448,000 English comments from the Civil Comments platform (2015–2017), split train 269,038 / validation 45,180 / test 133,782.
- **Columns used:** `id`, `comment_text`, `split`; label fractions `toxicity`, `severe_toxicity`, `obscene`, `sexual_explicit`, `identity_attack`, `insult`, `threat`; identity fractions `male`, `female`, `LGBTQ`, `christian`, `muslim`, `other_religions`, `black`, `white`, `identity_any`.
- **What the numbers mean:** each label is the fraction of crowd raters who applied it. This repo treats ≥ 0.5 as a violation and ≥ 0.5 identity fraction as "mentions the group".
- **How it is used:** the train split (80,000-comment seeded sample) trains the classifier; the test split is scored, used for subgroup false-positive rates, and is the pool the simulated week samples reported items from.
- **Known biases:** comments mentioning some identity groups were labelled toxic more often and draw more model false positives; raters disagree a lot near the threshold; the platform's audience and moderation norms were specific to its time and place.
- **Sensitive content:** many comments are offensive. The review console blurs severity 3–4 text until a viewer chooses to show it.
- **Not used:** `google/civil_comments` on Hugging Face has no identity columns, so it cannot support subgroup analysis ([ADR 0001](../decisions/0001-wilds-release-for-identity-labels.md)).
