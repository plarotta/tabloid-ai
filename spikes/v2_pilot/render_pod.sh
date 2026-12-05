#!/usr/bin/env bash
# Renders the v2 pilot's three Blender shots on a rented GPU and serves them on
# port 8000 for download. The pod keeps serving afterwards: delete it.
set -u
export DEBIAN_FRONTEND=noninteractive
T0=$(date +%s)
exec > >(tee -a /tmp/pod.log) 2>&1
# Optional upload: PUT_A1 / PUT_B1 / PUT_TRANS / PUT_LOG are presigned PUT URLs (no keys on the pod).
up() { v="PUT_$(echo "$1" | tr a-z A-Z)"; u="${!v:-}"; [ -n "$u" ] && curl -sS -X PUT -T "/out/$1.mp4" "$u" && echo "uploaded $1"; }
apt-get update -qq && apt-get install -y -qq git ffmpeg curl libegl1 libgl1 libxrender1 libxi6 \
  libxkbcommon0 libsm6 libxxf86vm1 libxfixes3 libx11-6 fonts-inter >/dev/null
curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1; export PATH="$HOME/.local/bin:$PATH"
[ -x /bl/bin/python ] || uv venv -q --python 3.13 /bl && VIRTUAL_ENV=/bl uv pip install -q bpy==5.3.0
rm -rf /r; git clone -q -b "${BRANCH:-claude/project-thread-6zi24y}" https://github.com/plarotta/tabloid-ai /r
cd /r/spikes/v2_pilot/bl && mkdir -p /out
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv
echo "=== EGL/Vulkan libs from the driver:"; ls /usr/lib/x86_64-linux-gnu/ | grep -E "EGL_nvidia|GLX_nvidia|nvidia-glcore|nvidia-eglcore" | head
ls /usr/share/glvnd/egl_vendor.d/ /etc/vulkan/icd.d/ /usr/share/vulkan/icd.d/ 2>&1 | head
if ls /usr/lib/x86_64-linux-gnu/libEGL_nvidia.so.0 >/dev/null 2>&1 && [ ! -e /usr/share/glvnd/egl_vendor.d/10_nvidia.json ]; then
  mkdir -p /usr/share/glvnd/egl_vendor.d
  echo '{"file_format_version":"1.0.0","ICD":{"library_path":"libEGL_nvidia.so.0"}}' > /usr/share/glvnd/egl_vendor.d/10_nvidia.json
  echo "wrote nvidia EGL vendor file"
fi
/bl/bin/python -c "import bpy,gpu; bpy.ops.render.render(); print('GPU renderer:', gpu.platform.renderer_get(), gpu.platform.backend_type_get())" 2>&1 | grep -E "GPU renderer|Error" | head -3
echo "=== setup took $(( $(date +%s) - T0 ))s"
# SHOTS picks which shots to render (default all three). stdin is closed for every
# child: this script is piped into bash, and ffmpeg would otherwise eat the rest of it.
for s in ${SHOTS:-a1 b1}; do
  [ "$s" = trans ] && continue
  T1=$(date +%s)
  /bl/bin/python $s.py --out /out/$s.mp4 --samples 16 </dev/null 2>&1 | grep -v -E "^Fra:|Saved:|Rendering|Compiling|EGL" | tail -5
  echo "=== $s took $(( $(date +%s) - T1 ))s"
  up $s
done
case " ${SHOTS:-trans} " in *" trans "*)
/bl/bin/python trans.py </dev/null --out /out/trans.mp4 --samples 16 --title1 "Lumine 2" --sub1 "an open model plays a whole game on its own" \
  --title2 "Taught Alike, Graded Alike" --sub2 "whose mistakes do models share?" 2>&1 | tail -2
up trans;;
esac
rm -rf /out/*_frames; ls -la /out
echo "=== PILOT DONE after $(( $(date +%s) - T0 ))s"
[ -n "${PUT_LOG:-}" ] && curl -sS -X PUT -T /tmp/pod.log "$PUT_LOG"
cd /out && /bl/bin/python -m http.server 8000
