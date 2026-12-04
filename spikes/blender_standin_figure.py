"""A stand-in paper figure for `blender_figure_tour.py`: three lettered panels in
paper styling. The fixture eprints in tests/ carry stub images and this sandbox
cannot reach arXiv; on a machine with runs/, pass a real figure instead."""

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt, numpy as np
plt.rcParams.update({"font.family":"DejaVu Serif","font.size":9})
fig,ax=plt.subplots(1,3,figsize=(10,3.0),dpi=200)
t=np.arange(1,17)
ax[0].plot(t,0.9*t+2,"o-",ms=3,label="Full context"); ax[0].plot(t,np.full_like(t,3.1,dtype=float),"s-",ms=3,label="Ours")
ax[0].set_xlabel("Objectives"); ax[0].set_ylabel("Peak tokens (k)"); ax[0].legend(frameon=False); ax[0].set_title("(a) Memory")
ax[1].bar(["14B","7B","Ours"],[0.19,0.11,0.67],color=["#999","#bbb","#3a6ea5"]); ax[1].set_ylabel("Exact match"); ax[1].set_title("(b) Accuracy, 16 objectives")
x=np.linspace(0,300,60); ax[2].plot(x,1-np.exp(-x/70)+np.random.default_rng(1).normal(0,.03,60)); ax[2].set_xlabel("Training step"); ax[2].set_ylabel("Reward"); ax[2].set_title("(c) RL reward")
for a in ax: a.spines[["top","right"]].set_visible(False)
fig.tight_layout(w_pad=3)
fig.savefig(sys.argv[1] if len(sys.argv) > 1 else "standin_figure.png", facecolor="white")
