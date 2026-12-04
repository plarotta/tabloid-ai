# Agentic Group Evolution For Frontier Scientific Discovery

`2612.00750` · 9 scenes · ~98s · 213 words

### s1 · 12s

> A six-year-old open problem in adversarial bandits — no automated scorer, no known answer — and ten AI agents solved it in under sixteen hours.

**title_card** · beat: hook · pause: 0.80s · title: Agents that peer-review each other's proofs

### s2 · 8s

> Evolutionary search with language models works when you can score candidates automatically, and frontier research problems usually can't.

**result_callout** · beat: context · pause: 0.00s · highlight: No scorer → no evolution

### s3 · 9s

> And if agents share unverified results, errors compound — later work builds on false premises, and the whole library rots.

**result_callout** · beat: context · pause: 0.00s · highlight: Unverified sharing → error propagation

### s4 · 11s

> Group Evolution replaces the scorer with the agents themselves — each result must pass a machine check, then three independent blind peer reviewers.

**figure** · beat: mechanism · pause: 0.00s · figure: `figures/fig01.png` · highlight: Peers replace the external scorer

### s5 · 13s

> A reviewer can block acceptance with checkable counter-evidence, like a Lean proof of the negation, and the author must fix, dispute, or concede every objection before a final vote.

**figure** · beat: mechanism · pause: 0.00s · figure: `figures/fig02.png` · highlight: Pull request path: gate → review → vote → merge

### s6 · 14s

> The machine confirmed two-thirds of the objections it could check — one hundred sixty-four of two hundred forty-one — and eighty-seven percent of merged results were revised after peer review.

**result_callout** · beat: evidence · pause: 0.70s · highlight: 164 / 241 objections confirmed by machine

### s7 · 12s

> On the open bandits problem, the best proven regret exponent fell from two-thirds to one-half over fifteen-and-a-half hours, and no baseline reached that bound within twenty-four.

**figure** · beat: evidence · pause: 0.80s · figure: `figures/fig03.png` · highlight: Exponent drops from 2/3 to 1/2 across 261 merged results

⚠ **not in the digest:** 261 - check against the paper before this ships

### s8 · 10s

> Each setting was run exactly once, so we know the system can produce this result — not how often it would.

**bullet_slide** · beat: caveat · pause: 0.00s

  - Single run per setting
  - No variance reported
  - Constants are astronomically large

### s9 · 10s

> That six-year-old open problem now has a Lean-verified proof — produced by agents checking each other's work, with no human judge.

**result_callout** · beat: payoff · pause: 0.00s · highlight: Õ(√nT) regret, polylog memory — Lean verified
