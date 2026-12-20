"""End-to-end check of prowave-mcp tools against the real app. Run: uv run --script e2e.py"""
# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=1.2,<2"]
# ///
import json, os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
import server as s

tmp = os.environ.get("TMPDIR", "/tmp")
p = os.path.join(tmp, "pw-e2e.prowave")
bass = [[b, 0.5, n, 100] for b, n in zip([x * 0.5 for x in range(16)], [45, 45, 57, 45, 48, 48, 60, 48] * 2)]
chords = [[0, 4, n, 80] for n in (57, 60, 64)] + [[4, 4, n, 80] for n in (53, 57, 60)]
print("write", s.prowave_write_project(p, {
    "name": "E2E", "tempo": 100, "key": "A minor", "cycle": True, "cycle_start": 0, "cycle_end": 8,
    "tracks": [
        {"name": "Bass", "kind": "Instrument", "category": "Bass", "instrument": "Sub Synth Bass",
         "volume_db": -4, "regions": [{"name": "Bass", "start_bar": 1, "len_bars": 2, "notes": bass}]},
        {"name": "Keys", "kind": "Instrument", "category": "Piano", "instrument": "Steinway Grand Piano",
         "volume_db": -8, "pan": -0.3, "regions": [{"name": "Chords", "start_bar": 1, "len_bars": 2, "notes": chords}]},
    ]}))
print("shot", s.prowave_screenshot(os.path.join(tmp, "pw-e2e.png"), p))
print("launch", s.prowave_launch([p]))
st = s.prowave_state()
print("state", json.dumps({k: st[k] for k in st if k != "markers"})[:600])
print("track_set", s.prowave_track_set("Keys", volume_db=-12, pan=0.25))
print("play", s.prowave_transport("play"))
m = s.prowave_meters(2.5)
print("meters", json.dumps(m)[:500])
print("stop", s.prowave_transport("stop"))
print("locate", s.prowave_transport("locate", bar=1))
print("menu", s.prowave_menu("Undo"))
print("after undo", [(t["name"], t.get("volume_db"), t.get("pan")) for t in s.prowave_state()["tracks"]])
print("methods", s.prowave_call("rpc.methods"))
