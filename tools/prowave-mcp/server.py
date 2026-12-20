#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=1.2,<2"]
# ///
"""prowave-mcp: an MCP server that drives a running Pro Wave through Semaphore.

Semaphore (docs/SEMAPHORE.md) is Pro Wave's local control protocol: JSON lines over TCP on
127.0.0.1, authenticated by a token the app writes to semaphore.json at start. This server is
an ordinary Semaphore client; it never touches the network beyond loopback.

Env:
  PROWAVE_BIN       path to the prowave executable (default: /Applications/Pro Wave.app/...)
  PROWAVE_SETTINGS  settings folder (default: ~/Library/Application Support/prowave)
"""
from __future__ import annotations

import json
import os
import platform
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

DEFAULT_BIN = "/Applications/Pro Wave.app/Contents/MacOS/prowave"


def _settings_dir() -> Path:
    if env := os.environ.get("PROWAVE_SETTINGS"):
        return Path(env).expanduser()
    if platform.system() == "Darwin":
        return Path.home() / "Library/Application Support/prowave"
    if platform.system() == "Windows":
        return Path(os.environ["APPDATA"]) / "prowave"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "prowave"


def _bin() -> str:
    return os.environ.get("PROWAVE_BIN", DEFAULT_BIN)


class SemaphoreError(RuntimeError):
    pass


class Client:
    """One authenticated connection. Events (lines with an `event` key) are buffered."""

    def __init__(self, timeout: float = 6.0):
        info_path = _settings_dir() / "semaphore.json"
        if not info_path.exists():
            raise SemaphoreError(
                "Pro Wave is not running with control on (no semaphore.json). "
                "Call prowave_launch, or enable Help > Allow Control by Other Programs."
            )
        info = json.loads(info_path.read_text())
        try:
            self.sock = socket.create_connection(("127.0.0.1", int(info["port"])), timeout=timeout)
        except (ConnectionRefusedError, OSError) as e:
            raise SemaphoreError(
                f"Nothing listening on port {info['port']} (stale semaphore.json; app not running?): {e}"
            ) from e
        self.file = self.sock.makefile("rwb")
        self.next_id = 0
        self.events: list[dict] = []
        self.call("rpc.auth", {"token": info["token"]})

    def _send(self, obj: dict) -> None:
        self.file.write((json.dumps(obj) + "\n").encode())
        self.file.flush()

    def _read(self) -> dict:
        line = self.file.readline()
        if not line:
            raise SemaphoreError("Pro Wave closed the connection")
        return json.loads(line)

    def call(self, method: str, params: dict | None = None) -> Any:
        self.next_id += 1
        rid = self.next_id
        self._send({"id": rid, "method": method, "params": params or {}})
        while True:
            msg = self._read()
            if "event" in msg:
                self.events.append(msg)
                continue
            if msg.get("id") != rid:
                continue
            if "error" in msg:
                err = msg["error"]
                raise SemaphoreError(f"{method} refused ({err.get('code')}): {err.get('message')}")
            return msg.get("result")

    def read_events(self, seconds: float) -> list[dict]:
        end = time.monotonic() + seconds
        out, self.events = self.events, []
        while (left := end - time.monotonic()) > 0:
            self.sock.settimeout(left)
            try:
                msg = self._read()
            except (socket.timeout, TimeoutError):
                break
            if "event" in msg:
                out.append(msg)
        return out

    def close(self) -> None:
        try:
            self.file.close()
            self.sock.close()
        except OSError:
            pass


def _call(method: str, params: dict | None = None) -> Any:
    c = Client()
    try:
        return c.call(method, params)
    finally:
        c.close()


def _running() -> bool:
    try:
        _call("rpc.ping")
        return True
    except SemaphoreError:
        return False


mcp = FastMCP("prowave")


@mcp.tool()
def prowave_status() -> dict:
    """Is Pro Wave running with Semaphore control on? Returns app, version, protocol, topics."""
    try:
        return {"running": True, **_call("rpc.hello")}
    except SemaphoreError as e:
        return {"running": False, "reason": str(e)}


@mcp.tool()
def prowave_launch(paths: list[str] | None = None, play: bool = False, wait_s: float = 15) -> dict:
    """Start Pro Wave with control enabled for this run (PROWAVE_CONTROL=1).

    paths: optional .prowave project, or audio/MIDI files to import into a new project.
    play: start playback on launch. Opens a real window on the user's screen.
    """
    if _running():
        return {"launched": False, "note": "already running; use File menu to open other projects",
                **_call("rpc.hello")}
    stale = _settings_dir() / "semaphore.json"
    if stale.exists():
        stale.unlink()
    args = [_bin(), *[str(Path(p).expanduser()) for p in (paths or [])]]
    if play:
        args.append("--play")
    env = {**os.environ, "PROWAVE_CONTROL": "1"}
    env.pop("PROWAVE_NO_CONTROL", None)
    subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    end = time.monotonic() + wait_s
    while time.monotonic() < end:
        time.sleep(0.4)
        if stale.exists() and _running():
            return {"launched": True, **_call("rpc.hello")}
    return {"launched": False, "reason": f"no Semaphore answer within {wait_s}s"}


@mcp.tool()
def prowave_state() -> dict:
    """The open project: name, tempo, transport, selected track, tracks (number, name, kind,
    colour, volume_db, pan, mute, solo) and markers."""
    return _call("state.get")


@mcp.tool()
def prowave_transport(action: str, bar: float | None = None, beat: float | None = None) -> dict:
    """Drive the transport. action: 'play' | 'stop' | 'locate'.
    For 'locate' give bar (from 1) or beat (quarter notes from 0)."""
    if action in ("play", "stop"):
        return _call(f"transport.{action}")
    if action == "locate":
        if (bar is None) == (beat is None):
            raise SemaphoreError("locate needs exactly one of bar or beat")
        return _call("transport.locate", {"bar": bar} if bar is not None else {"beat": beat})
    raise SemaphoreError(f"unknown action {action!r}")


@mcp.tool()
def prowave_track_set(track: str, volume_db: float | None = None, pan: float | None = None,
                      mute: bool | None = None, solo: bool | None = None) -> dict:
    """Set a track's level (-60..6 dB), pan (-1..1), mute or solo. track: number from 1 or exact
    name. All values are checked before anything changes; Undo works."""
    params: dict[str, Any] = {"track": int(track) if str(track).isdigit() else track}
    for k, v in (("volume_db", volume_db), ("pan", pan), ("mute", mute), ("solo", solo)):
        if v is not None:
            params[k] = v
    return _call("track.set", params)


@mcp.tool()
def prowave_menu(label: str) -> dict:
    """Run a menu entry by its label (e.g. 'Go to Beginning', 'Undo'). Entries that open a
    window (ending in '…') and File commands are refused."""
    return _call("menu.invoke", {"label": label})


@mcp.tool()
def prowave_meters(seconds: float = 3.0) -> dict:
    """Listen to the meters for a while (play first) and report the peak level per track and
    master, linear and dBFS. Useful to check a mix balance or that something is sounding."""
    import math

    c = Client()
    try:
        names = [t["name"] for t in c.call("state.get").get("tracks", [])]
        c.call("events.subscribe", {"topics": ["meters"]})
        evs = [e["data"] for e in c.read_events(seconds) if e.get("event") == "meters"]
    finally:
        c.close()

    def db(x: float) -> float | None:
        return round(20 * math.log10(x), 1) if x > 0 else None

    master = [0.0, 0.0]
    tracks: list[list[float]] = []
    for d in evs:
        master = [max(a, b) for a, b in zip(master, d.get("master", [0, 0]))]
        for i, lr in enumerate(d.get("tracks", [])):
            if i >= len(tracks):
                tracks.append([0.0, 0.0])
            tracks[i] = [max(a, b) for a, b in zip(tracks[i], lr)]
    return {
        "samples": len(evs),
        "master_peak": {"linear": master, "dbfs": [db(x) for x in master]},
        "tracks": [
            {"number": i + 1, "name": names[i] if i < len(names) else None,
             "peak_dbfs": [db(x) for x in lr]}
            for i, lr in enumerate(tracks)
        ],
    }


@mcp.tool()
def prowave_call(method: str, params: dict | None = None) -> Any:
    """Raw Semaphore request, for methods newer than this server (see rpc.methods)."""
    return _call(method, params)


@mcp.tool()
def prowave_write_project(out_path: str, project: dict) -> dict:
    """Write a .prowave project (a zip holding project.json) from a ProjectDoc dict.

    Every field is optional (the app fills defaults). Common shape:
      {"name": "Sketch", "tempo": 92, "sig": [4, 4], "key": "A minor",
       "cycle": true, "cycle_start": 0, "cycle_end": 16,
       "tracks": [{"name": "Bass", "kind": "Instrument", "category": "Bass",
                   "instrument": "Sub Synth Bass", "volume_db": -6, "pan": 0,
                   "regions": [{"name": "Bass 1", "start_bar": 1, "len_bars": 4,
                                "notes": [{"start": 0, "len": 1, "pitch": 45, "vel": 100}]}]}]}
    kind: Instrument | Audio | Drummer | Bus | Aux | Folder | Vca | ExternalMidi.
    Note start/len are beats from the region start; start_bar counts from 1.
    Notes may also be given as [start, len, pitch, vel] lists.
    Then open it with prowave_launch([out_path]) or picture it with prowave_screenshot.
    """
    import zipfile

    doc = {"format_version": 1, **project}
    for t in doc.get("tracks", []):
        for r in t.get("regions", []):
            r["notes"] = [
                n if isinstance(n, dict) else dict(zip(("start", "len", "pitch", "vel"), n))
                for n in r.get("notes", [])
            ]
    out = Path(out_path).expanduser().resolve()
    if out.suffix != ".prowave":
        out = out.with_suffix(".prowave")
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.json", json.dumps(doc, indent=1))
    n_notes = sum(len(r["notes"]) for t in doc.get("tracks", []) for r in t.get("regions", []))
    return {"path": str(out), "tracks": len(doc.get("tracks", [])), "notes": n_notes}


@mcp.tool()
def prowave_screenshot(out_png: str, project: str | None = None) -> dict:
    """Render one picture of the Pro Wave window to out_png in a separate, short-lived instance
    (does not touch a running one). Optionally load a project or files first."""
    out = Path(out_png).expanduser().resolve()
    args = [_bin(), "--screenshot", str(out)]
    if project:
        args.insert(1, str(Path(project).expanduser()))
    env = {**os.environ, "PROWAVE_NO_CONTROL": "1"}
    r = subprocess.run(args, env=env, capture_output=True, text=True, timeout=90)
    return {"ok": r.returncode == 0 and out.exists(), "path": str(out),
            "stderr_tail": r.stderr[-400:] if r.returncode else ""}


if __name__ == "__main__":
    mcp.run()
