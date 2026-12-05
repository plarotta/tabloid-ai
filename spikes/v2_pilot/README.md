# v2 pilot: Blender shots

Hand-directed shots for the two-paper v2 pilot (see the v2 proposal). `bl/a1.py` (Lumine 2 opener),
`bl/b1.py` (Taught Alike opener) and `bl/trans.py` (paper-to-paper transition) are bpy 5.3 scripts;
`timing.json` holds the narration word timings (ElevenLabs alignment) the shots are keyed to.
Throwaway pilot code: nothing in `pipeline/` imports it.

Preview stills on CPU: `python bl/a1.py --out /tmp/prev --scale 33 --samples 8 --frames 2,7.5,11`.
Full render on a GPU pod: `render_pod.sh`.
