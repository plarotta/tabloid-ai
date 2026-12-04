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
