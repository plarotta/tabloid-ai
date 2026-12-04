#!/usr/bin/env bash
# Re-renders a finished run with `render.visual_style: blender` on a rented GPU,
# and times it. The code comes from CODE_BRANCH, the run directory from
# RUN_BRANCH (pushed with `git add -f runs/<date>`). No API keys are needed:
# `--from render` reuses the cached narration and figures.
#
# The classic and Blender episodes are then served on port 8000 so they can be
# downloaded through the pod's proxy URL. The pod keeps serving: delete it.
set -u
export DEBIAN_FRONTEND=noninteractive
CODE_BRANCH="${CODE_BRANCH:-claude/project-thread-1eh69f}"
RUN_BRANCH="${RUN_BRANCH:-claude/project-thread-rk7fib}"
RUN="${RUN:-2026-12-04}"
T0=$(date +%s)
apt-get update -qq && apt-get install -y -qq --no-install-recommends git ffmpeg curl ca-certificates \
  libegl1 libgl1 libxrender1 libxi6 libxkbcommon0 libsm6 libxxf86vm1 libxfixes3 libx11-6 \
  fonts-inter fonts-dejavu-core libcairo2-dev libpango1.0-dev pkg-config build-essential >/dev/null
curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1; export PATH="$HOME/.local/bin:$PATH"
uv venv -q --python 3.13 /bl && VIRTUAL_ENV=/bl uv pip install -q bpy==5.3.0
git clone -q -b "$CODE_BRANCH" https://github.com/plarotta/tabloid-ai /r && cd /r
git fetch -q --depth 1 origin "$RUN_BRANCH" && git checkout FETCH_HEAD -- "runs/$RUN"
uv venv -q --python 3.12 && uv pip install -q -e '.[manim]'
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv
echo "=== setup took $(( $(date +%s) - T0 ))s"

mkdir -p /out && cp "runs/$RUN/output/episode.mp4" /out/classic.mp4
sed -i 's/^  visual_style: classic/  visual_style: blender/; s#^  blender_python: ""#  blender_python: "/bl/bin/python"#' config.yaml
grep -n "visual_style:\|blender_python:" config.yaml
T1=$(date +%s)
.venv/bin/pipeline run --run "$RUN" --from render --through render 2>&1 | grep -v -E "^Fra:|Saved:" | tail -60
echo "=== render stage took $(( $(date +%s) - T1 ))s"
ls -la "runs/$RUN/render" | head -30
cp "runs/$RUN/render/episode.mp4" /out/blender.mp4
for f in /out/*.mp4; do
  echo "$f $(ffprobe -v error -show_entries format=duration -of csv=p=0 "$f")s"
done
echo "=== BLENDER CLIPS"
find "runs/$RUN/render" -name "*.mp4" -newer config.yaml | wc -l
echo "=== PILOT DONE after $(( $(date +%s) - T0 ))s"
cd /out && python3 -m http.server 8000
