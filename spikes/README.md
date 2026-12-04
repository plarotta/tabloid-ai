# spikes

Throwaway code kept for its measurements, not for reuse. Nothing here is
imported by `pipeline/`, nothing here is tested, and nothing here runs in CI.

## `animated_callout.py`

The hand-written manim scene that decided D36. It animates one real
`result_callout` from `runs/2026-08-19` — segment `2608.17286`, scene `s3`,
measured 9.55s — as a two-bar comparison, and carries five palette variants
selected with the `SPIKE_PALETTE` environment variable.

It is kept because it is the artefact the palette decision was made against, and
because its calibration constants (`FONT_RATIO`, `PX`) were measured rather than
derived. The shipped implementation lives in `pipeline/render/animate.py` and
`pipeline/render/manim_scenes.py`.

```bash
uv venv --python 3.12 /tmp/manim-spike
VIRTUAL_ENV=/tmp/manim-spike uv pip install manim
SPIKE_PALETTE=chosen /tmp/manim-spike/bin/manim render spikes/animated_callout.py \
  AnimatedCallout -r 1920,1080 --fps 30 --format=mp4 -o chosen
```

Variants: `current` (the baseline bar in the rules colour — the bug D36 names),
`neutral`, `mono`, `duotone`, `lifted`, `chosen`.

## `blender_figure_tour.py`

The D50 figure tour rebuilt as a Blender scene, to decide whether a Blender
render stage is worth building. A card on a lit set, the figure unlit on its
face, the camera pushing in from a three-quarter angle and then visiting the
panels the script named. Panel boxes come from `pipeline/render/panels.py`, so
it visits what the Pillow tour visits; timing constants are `camera.py`'s.
`blender_standin_figure.py` draws a three-panel stand-in figure, because the
fixture eprints carry stub images.

```bash
uv venv --python 3.13 /tmp/bl && VIRTUAL_ENV=/tmp/bl uv pip install bpy==5.3.0 pillow numpy matplotlib
/tmp/bl/bin/python spikes/blender_standin_figure.py /tmp/fig.png
/tmp/bl/bin/python spikes/blender_figure_tour.py --figure /tmp/fig.png \
  --caption "Figure 3: (a) Peak memory. (b) Accuracy. (c) Reward." \
  --focus b a --duration 9.55 --out /tmp/tour.mp4
```

Headless EEVEE on a machine with no GPU needs Mesa's EGL
(`apt install libegl1 libegl-mesa0 libgl1-mesa-dri`); it then renders on
llvmpipe.

Measured on a 4-vCPU cloud container, no GPU, Blender 5.3.0, EEVEE, 16 samples:

| | measured |
|---|---|
| 1080p frame, steady | **30.9s** (first frame 29.3s with shader compile) |
| 540p frame, steady | 11.4s |
| install (`bpy` wheel) | ~1.0GB |
| scene build | 0.16s |

A 4-minute episode is ~7,200 frames: ~62 hours on that CPU. Rendering needs a GPU.
