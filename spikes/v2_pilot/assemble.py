"""Cut the pilot segments: each beat's clip + its narration chunks at their
start times, normalised to 1080p30, then concatenated. Missing clips become
dark placeholder cards so the cut can be checked before the GPU renders land."""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
T = json.load(open(os.path.join(HERE, "timing.json")))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)
W = os.path.join(OUT, "_work"); os.makedirs(W, exist_ok=True)
MAN = os.path.join(HERE, "media", "videos")
BL = os.path.join(HERE, "bl", "renders")

CLIPS = {
    "A1": f"{BL}/a1.mp4", "A2": f"{MAN}/scenes_a/1080p60/A2.mp4", "A3": f"{MAN}/scenes_a/1080p60/A3.mp4",
    "A4": f"{MAN}/scenes_a/1080p60/A4.mp4", "A5": f"{MAN}/scenes_a/1080p60/A5.mp4",
    "B1": f"{BL}/b1.mp4", "B2": f"{MAN}/scenes_b/1080p60/B2.mp4", "B3": f"{MAN}/scenes_b/1080p60/B3.mp4",
    "B4": f"{MAN}/scenes_b/1080p60/B4.mp4", "B5": f"{MAN}/scenes_b/1080p60/B5.mp4",
}
SEGS = {"A": ["A1", "A2", "A3", "A4", "A5"], "B": ["B1", "B2", "B3", "B4", "B5"]}


def run(cmd):
    subprocess.run(cmd, check=True)


def dur(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                          "-of", "csv=p=0", p]).decode().strip())


def beat(b):
    t = T[b]
    clip = CLIPS[b]
    vlen = t["duration"]
    if os.path.exists(clip):
        vlen = max(vlen, dur(clip))
        vin = ["-i", clip]
        vf = f"fps=30,scale=1920:1080,tpad=stop_mode=clone:stop_duration={vlen},trim=duration={vlen}"
    else:
        print("placeholder for", b)
        vin = ["-f", "lavfi", "-i", f"color=c=0x161A21:s=1920x1080:r=30:d={vlen}"]
        vf = (f"drawtext=fontfile=/usr/share/fonts/opentype/inter/Inter-SemiBold.otf:text='{b} (Blender, rendering)'"
              ":fontcolor=0x929CAA:fontsize=48:x=(w-text_w)/2:y=(h-text_h)/2")
    ains, parts = [], []
    for i, c in enumerate(t["chunks"]):
        ains += ["-i", os.path.join(HERE, c["audio"])]
        ms = int(round(c["start"] * 1000))
        parts.append(f"[{i + 1}:a]aresample=48000,adelay={ms}|{ms}[a{i}]")
    n = len(t["chunks"])
    mix = ";".join(parts) + ";" + "".join(f"[a{i}]" for i in range(n)) + \
        f"amix=inputs={n}:normalize=0,apad=whole_dur={vlen},atrim=duration={vlen}[aout]"
    out = os.path.join(W, f"{b}.mp4")
    run(["ffmpeg", "-loglevel", "error", "-y", *vin, *ains, "-filter_complex", f"[0:v]{vf}[vout];{mix}",
         "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", out])
    return out


def concat(files, out):
    lst = out + ".txt"
    open(lst, "w").write("".join(f"file '{f}'\n" for f in files))
    run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out])
    print(out, round(dur(out), 2), "s")


done = {}
for s, beats in SEGS.items():
    done[s] = [beat(b) for b in beats]
    concat(done[s], os.path.join(OUT, f"segment_{s}.mp4"))
tr = os.path.join(BL, "trans.mp4")
if os.path.exists(tr):
    trn = os.path.join(W, "trans.mp4")
    run(["ffmpeg", "-loglevel", "error", "-y", "-i", tr, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
         "-vf", "fps=30,scale=1920:1080", "-shortest", "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", trn])
    concat(done["A"] + [trn] + done["B"], os.path.join(OUT, "pilot_A_then_B.mp4"))
