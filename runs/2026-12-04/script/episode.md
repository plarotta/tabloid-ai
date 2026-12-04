# Episode

**Title** (0/70 chars): _(none)_

**Projected runtime:** 4:27 across 3 segments (script budget 284s, before scene gaps)

**Thumbnail options:** _(none)_

## Description

_(none)_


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


# Lumine 2: An Open Generalist Agent for Completing Full-Length AAA Games

`2612.02332` · 9 scenes · ~94s · 204 words

### s1 · 10s

> An AI agent just finished Cyberpunk 2077 — all 43 main quests — in under 24 hours, faster than the average human.

**title_card** · beat: hook · pause: 0.80s · title: An AI That Finishes AAA Games

### s2 · 7s

> Previous game-playing agents either mastered one title, paused to think, or collapsed after a few hours.

**bullet_slide** · beat: context

  - One game only
  - Pauses for inference
  - Loses coherence in hours

### s3 · 10s

> Lumine 2 runs on a nine-billion-parameter model with two memory layers: a 24-second rolling window and episodic history spanning several minutes.

**figure** · beat: mechanism · figure: `figures/fig02.png` · highlight: Two-timescale memory: recent frames + episodic reasoning

### s4 · 12s

> Their fix — called SASH — periodically wipes recent history in a sawtooth reset while episodic history slides forward, checkpointing recurrent states so nothing is recomputed.

**figure** · beat: mechanism · figure: `figures/fig05.png` · highlight: Sawtooth resets keep context bounded without pausing

### s5 · 8s

> To stay real-time, they built a custom serving engine with FP8 weights, FP8 KV cache, and speculative decoding.

**result_callout** · beat: mechanism · highlight: 156 ms per action turn at 123K context — RTX 5090

### s6 · 13s

> You'd expect a specialist to beat a generalist — it doesn't: in Black Myth: Wukong boss fights, the generalist wins 17 out of 25, the specialist only 7.

**result_callout** · beat: evidence · pause: 0.70s · highlight: Boss fights won — Black Myth: Wukong

### s7 · 9s

> The full Cyberpunk playthrough — 43 quests in 23.7 hours — beats the human average of about 27 hours.

**figure** · beat: evidence · figure: `figures/fig11.png` · highlight: 43 quests completed across 23.7 hours

### s8 · 11s

> Long-horizon goal tracking remains a real weakness: the agent frequently abandons interrupted quests and missed entire story branches, including one of Cyberpunk's endings.

**bullet_slide** · beat: caveat

  - Drops interrupted quests
  - Misses story branches
  - Single-run results only

### s9 · 14s

> An open-source agent on one consumer GPU finished a 24-hour AAA game faster than most humans — and the weights, eight-thousand-seven-hundred-plus hours of gameplay data, and training recipe are all public.

**result_callout** · beat: payoff · highlight: Cyberpunk 2077 completed: 23.7 h agent vs. ~27.3 h human average
