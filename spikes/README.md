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

Measured on a rented RunPod RTX 3090 (community cloud, $0.22/hr, driver
550.163.01), same scene, 1080p, EEVEE, 16 samples, `blender_gpu_probe.sh`:

| | run 1 | run 2 |
|---|---|---|
| steady frame | **0.215s** | **0.233s** |
| first frame (shader compile) | 7.9s | 8.3s |
| whole 9.55s clip (286 frames) | 69s | 75s |
| frames in file | 286 of 286 | 286 of 286 |
| file duration | 9.533s | 9.533s |

**Duration accuracy:** 286 frames is `round(9.55 x 30)`, so the file is 17ms
short of the narration, half a frame; the same as the manim spike, and D20's
sync-by-construction holds.

**Per episode:** a 4-minute episode is ~7,200 frames, ~28 minutes of rendering
on a 3090 plus ~8s of shader compile per scene process and ~3 minutes of
install on a fresh pod: about **$0.13 at $0.22/hr**. Pod spend for this spike,
including two restarts: $0.04 by account balance.

**Not measured:** Cycles. On that host OptiX refused the 550 driver and the run
fell back to the CPU, so it was stopped. EEVEE is the engine for this look.

**Gotchas found:** software EEVEE (llvmpipe) segfaulted after 31 frames of the
full clip on the CPU box, so CPU is for stills only; ffmpeg must get `-nostdin`
or it eats a piped script; fonts must be installed on the render box or text
falls back to Blender's built-in face; the panel dim is mixed in linear light,
so 0.9 still reads mid-grey and needs ~0.97 to read as dark.
