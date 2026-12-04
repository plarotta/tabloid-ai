#!/usr/bin/env bash
# Times blender_figure_tour.py on a rented GPU. Results go to stdout as JSON,
# read back from the pod's logs. The pod sleeps afterwards: delete it.
set -u
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq git ffmpeg curl libegl1 libgl1 libxrender1 libxi6 \
  libxkbcommon0 libsm6 libxxf86vm1 libxfixes3 libx11-6 fonts-inter >/dev/null
curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1; export PATH="$HOME/.local/bin:$PATH"
uv venv -q --python 3.13 /bl && VIRTUAL_ENV=/bl uv pip install -q bpy==5.3.0 pillow numpy matplotlib
git clone -q -b "${BRANCH:-claude/project-thread-1eh69f}" https://github.com/plarotta/tabloid-ai /r && cd /r
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv
/bl/bin/python spikes/blender_standin_figure.py /tmp/fig.png
CAP="Figure 3: (a) Peak memory. (b) Accuracy. (c) Reward."
echo "=== EEVEE 1080p full clip"
/bl/bin/python spikes/blender_figure_tour.py --figure /tmp/fig.png --caption "$CAP" --focus b a \
  --duration 9.55 --out /tmp/eevee.mp4 2>&1 | grep -v -E "^Fra:|Saved:|Rendering|Compiling" | tail -40
echo "=== CYCLES 1080p 64 samples, 30 frames"
/bl/bin/python spikes/blender_figure_tour.py --figure /tmp/fig.png --caption "$CAP" --focus b a \
  --duration 9.55 --engine cycles --samples 64 --frames 30 --out /tmp/cycles.mp4 2>&1 | grep -v -E "^Fra:|Saved:|Rendering|Compiling" | tail -40
echo "=== PROBE DONE"
sleep infinity
