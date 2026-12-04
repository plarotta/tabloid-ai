# Taught Alike, Graded Alike: Why Better Models Make the Same Mistakes

`2612.02380` · 11 scenes · ~91s · 198 words

### s1 · 8s

> When all twelve frontier models agree an answer key is wrong, how often is the key actually wrong?

**title_card** · beat: hook · pause: 0.80s · title: Why Better Models Make the Same Mistakes

### s2 · 4s

> Every single time. Sixty-three questions, sixty-three wrong keys.

**result_callout** · beat: hook · pause: 0.90s · highlight: 63 of 63 disputed keys were wrong

### s3 · 5s

> Correlated model failures are usually read as a shared blind spot.

**bullet_slide** · beat: context

  - Same questions failed
  - Blamed on model similarity
  - Used to rank and fund models

### s4 · 9s

> But three outside parties could each cause that pattern independently: the answer key, the label provider, and the evaluator.

**result_callout** · beat: context

### s5 · 5s

> The authors intervene on each party separately, holding the others fixed.

**bullet_slide** · beat: mechanism

  - Keys: expert-corrected MMLU
  - Teachers: 144 reward models, 12 judges
  - Graders: blind recusal algorithm

### s6 · 12s

> For teachers, they train small models on real judge labels, then compare them to a placebo matched on accuracy and length preference but otherwise random.

**result_callout** · beat: mechanism

### s7 · 9s

> Every judge passed its errors to its students beyond what the placebo did — thirty cases out of thirty.

**figure** · beat: evidence · pause: 0.70s · figure: `figures/fig03.png` · highlight: student error correlation: real judge vs placebo

### s8 · 7s

> Correcting the answer key eliminates the extra error correlation frontier models share — the gap vanishes.

**figure** · beat: evidence · figure: `figures/fig01.png` · highlight: frontier error correlation: original key vs corrected key

### s9 · 11s

> As models improve, flawed keys and teacher tilts account for a growing share of what they share — the problem gets worse, not better.

**figure** · beat: evidence · figure: `figures/fig04.png` · highlight: share of error covariance from flawed keys, by model accuracy

### s10 · 10s

> The student models here are small — one to eight billion parameters — and stronger students may inherit teacher errors less.

**result_callout** · beat: caveat · highlight: Students: 1B–8B parameters

### s11 · 12s

> So when twelve frontier models all mark the same answer wrong, the right question isn't what the models share — it's whether the key was right.

**result_callout** · beat: payoff · highlight: 63 / 63 disputed keys: wrong
