"""Harry's voice: key handling, generating paragraphs, the playable take,
and the open project (projects.py) that the clips belong to.

Gemini calls run on a worker thread; results go back to the UI on the GTK
main loop through `emit(event, data)`. The key stays in this object and the
system keyring; it is never sent to the page, written to disk or logged.
"""
import datetime
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from gi.repository import Gio, GLib

import audio
import keystore
import projects
from gemini import Gemini, GeminiError, list_tts_models

CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "harry"
HOST = "generativelanguage.googleapis.com"
INTRO = ("Hey, I'm Harry. Paste your script, and I'll read it out like I'm talking to a friend: "
         "relaxed, natural, never robotic. Want more energy, or something calm for a story? "
         "Just tell me the mood. Don't like a line? Redo just that one. "
         "Then export it as an MP3 or WAV, ready for your videos. Let's make something good.")
INTRO_STYLE = "Say this casually and relaxed, like talking to a friend."
FATAL = {"badkey", "offline", "quota", "nomodel"}   # stop the job: the rest would fail too

MESSAGES = {
    "offline": "No internet. Harry needs a connection to make audio",
    "badkey": "Your Gemini key isn't working. Add a new one in Settings",
    "quota": "Your Gemini key has hit its limit for now. Try again later",
    "blocked": "Gemini wouldn't read that paragraph. Try rewording it",
    "nomodel": "This key can't use Gemini's voice models",
    "keyring": "Couldn't use the system keyring to keep your key",
    "error": "Gemini had a problem. Try again in a moment",
}


class Voice:
    def __init__(self, emit, cfg: dict, save_cfg):
        self.emit = emit                 # emit(event, data) on the main loop
        self.cfg, self.save_cfg = cfg, save_cfg
        self.gemini = Gemini()
        self.models = []                 # TTS models this key can use, best first
        self.lock = threading.Lock()
        self.busy = False
        self.intro_busy = False          # Hear Harry's intro is being made (own thread)
        self.clips = {}                  # clip id -> pcm (clips of the open project)
        self.cache = {}                  # (text, style) -> clip id
        self.take = []                   # clip id per paragraph in the playable take (0 = none)
        self.next_id = 1
        self.project = None              # the open project (projects.py layout)
        self.stored = False              # has the open project been written to disk yet
        self.take_n = 0
        self.online = True
        try:
            self.key = keystore.load()
            self.keyring_ok = True
        except keystore.KeyStoreError:
            self.key, self.keyring_ok = "", False
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        for old in CACHE_DIR.glob("take-*.wav"):     # takes from earlier sessions
            old.unlink(missing_ok=True)
        self.net = Gio.NetworkMonitor.get_default()
        self.net.connect("network-changed", lambda _m, _a: self.check_net())

    # ---------- state for the page
    def key_info(self) -> dict:
        return {"hasKey": bool(self.key), "keyLast4": self.key[-4:] if self.key else "",
                "keyAdded": self.cfg.get("key_added", ""), "keyringOk": self.keyring_ok}

    def _send(self, event, data=None):
        GLib.idle_add(lambda: (self.emit(event, data or {}), False)[1])

    def _fail(self, event, e, extra=None):
        kind = e.kind if isinstance(e, GeminiError) else ("keyring" if isinstance(e, keystore.KeyStoreError) else "error")
        if kind in ("notfound", "badrequest"):
            kind = "error"
        if kind == "offline":
            self._set_online(False)
        self._send(event, {"kind": kind, "message": MESSAGES.get(kind, MESSAGES["error"]), **(extra or {})})

    def _run(self, event, data, target, *args):
        if self.busy:
            self.emit(event, {"kind": "busy", "message": "Harry is still working on the last job. Try again in a moment",
                              "ok": False, **data})
            return
        self.busy = True

        def job():
            try:
                target(*args)
            finally:
                self.busy = False
        threading.Thread(target=job, daemon=True).start()

    # ---------- internet
    def _set_online(self, on: bool):
        if on != self.online:
            self.online = on
            self._send("net", {"online": on})

    def check_net(self, announce=False):
        addr = Gio.NetworkAddress.new(HOST, 443)

        def done(mon, res):
            try:
                ok = mon.can_reach_finish(res)
            except GLib.Error:
                ok = False
            changed = ok != self.online
            self.online = ok
            if changed or announce:
                self.emit("net", {"online": ok, "announce": announce})
        self.net.can_reach_async(addr, None, done)

    # ---------- key
    def connect_key(self, key: str, where: str):
        key = (key or "").strip()
        if not key:
            self.emit("key-failed", {"where": where, "kind": "empty", "message": "Paste your key first"})
            return
        self._run("key-failed", {"where": where}, self._connect, key, where)

    def _connect(self, key, where):
        try:
            models = list_tts_models(key)
            if not models:
                raise GeminiError("nomodel")
            keystore.save(key)
        except (GeminiError, keystore.KeyStoreError) as e:
            self._fail("key-failed", e, {"where": where})
            return
        self._set_online(True)
        self.key, self.models, self.keyring_ok = key, models, True
        self.gemini = Gemini()
        self.cfg["key_added"] = datetime.date.today().isoformat()
        GLib.idle_add(lambda: (self.save_cfg(), False)[1])
        self._send("key-saved", {"where": where, **self.key_info()})

    def test_key(self):
        if not self.key:
            self.emit("key-tested", {"ok": False, "kind": "badkey", "message": "No key saved yet"})
            return
        self._run("key-tested", {}, self._test)

    def _test(self):
        t = time.monotonic()
        try:
            self.models = list_tts_models(self.key)
            if not self.models:
                raise GeminiError("nomodel")
        except GeminiError as e:
            self._fail("key-tested", e, {"ok": False})
            return
        self._set_online(True)
        self._send("key-tested", {"ok": True, "secs": round(time.monotonic() - t, 1)})

    def remove_key(self):
        if self.busy:
            self.emit("key-removed", {"ok": False, "kind": "busy",
                                      "message": "Wait until Harry finishes recording, then remove the key"})
            return
        try:
            keystore.remove()
        except keystore.KeyStoreError as e:
            self._fail("key-removed", e, {"ok": False})
            return
        self.key, self.models = "", []
        self.cfg.pop("key_added", None)
        self.save_cfg()
        self.emit("key-removed", {"ok": True, **self.key_info()})

    # ---------- making audio
    def _speak(self, text, style):
        """One paragraph. Finds a model first, and moves on to the next model
        if this one is gone or its quota is used up."""
        if not self.models:
            self.models = list_tts_models(self.key)
            if not self.models:
                raise GeminiError("nomodel")
        refreshed = False
        tries = len(self.models)
        while True:
            try:
                return self.gemini.speak(self.key, self.models[0], text, style)
            except GeminiError as e:
                if e.kind == "notfound" and not refreshed:
                    self.models, refreshed = list_tts_models(self.key), True
                    if not self.models:
                        raise GeminiError("nomodel") from None
                    tries = len(self.models)
                    continue
                tries -= 1
                if e.kind in ("quota", "notfound") and tries > 0 and len(self.models) > 1:
                    self.models.append(self.models.pop(0))   # next model, this one goes last
                    continue
                raise

    def generate(self, paras: list, style: str):
        if not self.key:
            self.emit("gen-failed", {"kind": "badkey", "message": "Add your Gemini key first"})
            return
        paras = [str(p or "").strip()[:5000] for p in paras][:200]
        style = str(style or "").strip()[:500]
        if not any(paras):
            self.emit("gen-failed", {"kind": "empty", "message": "Write something for Harry to say first"})
            return
        if not self.busy and self.project:
            self.project["paras"], self.project["mood"] = list(paras), style
        self._run("gen-failed", {}, self._generate, paras, style)

    def _generate(self, paras, style):
        todo = [i for i, t in enumerate(paras) if t and (t, style) not in self.cache]
        fresh = not todo
        if fresh:                                   # nothing changed: a new take of everything
            todo = [i for i, t in enumerate(paras) if t]
        self._send("gen-start", {"todo": todo})
        done, failed, error = 0, [], None
        for n, i in enumerate(todo):
            self._send("para", {"i": i, "state": "busy"})
            try:
                pcm = self._speak(paras[i], style)
            except GeminiError as e:
                self._send("para", {"i": i, "state": "error"})
                failed.append(i)
                error = e
                if e.kind in FATAL:           # every other paragraph would fail the same way
                    for j in todo[n + 1:]:
                        self._send("para", {"i": j, "state": "error"})
                    failed += todo[n + 1:]
                    break
                continue
            self.cache[(paras[i], style)] = self._keep(pcm, paras[i], style)
            done += 1
            self._set_online(True)
            self._send("para", {"i": i, "state": "done", "dur": round(audio.seconds(pcm), 2),
                                "progress": (n + 1) / len(todo)})
        take = [self.cache.get((t, style), 0) if t else 0 for t in paras]
        if any(take):
            self.take = take
            self._publish({"made": done, "kept": sum(1 for c in take if c) - done, "fresh": fresh,
                           "failed": failed})
        if error is not None:
            nums = ", ".join(str(i + 1) for i in failed)
            what = (f"Paragraph {nums} wasn't made" if len(failed) == 1 else f"Paragraphs {nums} weren't made")
            self._fail("gen-failed", error, {"failed": failed, "partial": any(take), "what": what})

    def redo(self, i: int, paras: list, style: str):
        if not self.key:
            self.emit("gen-failed", {"kind": "badkey", "message": "Add your Gemini key first"})
            return
        paras = [str(p or "").strip()[:5000] for p in paras][:200]
        if not (isinstance(i, int) and 0 <= i < len(paras) and paras[i]):
            self.emit("gen-failed", {"kind": "empty", "message": "This paragraph is empty"})
            return
        if not self.busy and self.project:
            self.project["paras"] = list(paras)
        self._run("gen-failed", {"i": i, "redo": True}, self._redo, i, paras, str(style or "").strip()[:500])

    def _redo(self, i, paras, style):
        self._send("para", {"i": i, "state": "busy"})
        try:
            pcm = self._speak(paras[i], style)
        except GeminiError as e:
            self._send("para", {"i": i, "state": "error"})
            self._fail("gen-failed", e, {"i": i, "redo": True})
            return
        cid = self.cache[(paras[i], style)] = self._keep(pcm, paras[i], style)
        take = (self.take + [0] * len(paras))[:len(paras)]
        take[i] = cid
        self.take = take
        self._send("para", {"i": i, "state": "done", "dur": round(audio.seconds(pcm), 2)})
        self._publish({"redo": i})

    def _keep(self, pcm: bytes, text: str, style: str) -> int:
        with self.lock:
            cid, self.next_id = self.next_id, self.next_id + 1
            self.project["next_id"] = self.next_id
            self.clips[cid] = pcm
            self.project["clips"][cid] = {"text": text, "style": style, "secs": round(audio.seconds(pcm), 3)}
        audio.write_wav(projects.clip_path(self.project["id"], cid), pcm)
        return cid

    def retake(self, ids):
        """The page deleted or restored paragraphs: rebuild the take in this order."""
        if self.busy or not isinstance(ids, list) or len(ids) > 200:
            return
        ids = [i if isinstance(i, int) and i in self.clips else 0 for i in ids]
        self.take = ids
        if any(ids):
            self._publish({"quiet": True})
        else:
            self.store()

    def _publish(self, info: dict, save=True):
        if save:
            GLib.idle_add(lambda: (self.store(), False)[1])
        pcm, durs = audio.join([self.clips.get(c, b"") for c in self.take])
        self.take_n += 1
        path = CACHE_DIR / f"take-{os.getpid()}-{self.take_n}.wav"
        audio.write_wav(path, pcm)
        prev = CACHE_DIR / f"take-{os.getpid()}-{self.take_n - 1}.wav"
        prev.unlink(missing_ok=True)
        self._send("take", {"url": path.as_uri(), "durs": [round(d, 3) for d in durs],
                            "peaks": audio.peaks(pcm), "total": round(audio.seconds(pcm), 3),
                            "ids": list(self.take), **info})

    # ---------- projects
    def _state(self) -> dict:
        """The open project for the page: paragraphs with their recorded state."""
        p, out = self.project, []
        for i, text in enumerate(p["paras"]):
            cid = self.take[i] if i < len(self.take) else 0
            m = p["clips"].get(cid) if cid else None
            state = ("done" if m["text"] == text else "edited") if m else ""
            out.append({"text": text, "state": state, "dur": m["secs"] if m else 0})
        return {"id": p["id"], "name": p["name"], "mood": p["mood"], "paras": out}

    def send_list(self):
        items = projects.listing()
        cur = self.project["id"] if self.project else ""
        self.emit("projects", {"items": items, "current": cur})

    def store(self, prune=False):
        """Write the open project (once it has a name or some text).
        prune=True when leaving it: drop clips nothing uses any more."""
        p = self.project
        if not p or not (self.stored or p["name"].strip() or any(t.strip() for t in p["paras"]) or any(self.take)):
            return
        with self.lock:
            if len(self.take) > len(p["paras"]):      # never cut clips the take uses
                p["paras"] = p["paras"] + [""] * (len(self.take) - len(p["paras"]))
            p["take"] = (list(self.take) + [0] * len(p["paras"]))[:len(p["paras"])]
            p["updated"] = time.time()
            try:
                projects.save(p, prune=prune)
                self.stored = True
            except OSError as e:
                self.emit("toast", {"message": "Couldn't save the project: " + (e.strerror or "disk error")})
                return
            live = set(p["clips"])
            self.clips = {c: v for c, v in self.clips.items() if c in live}
            self.cache = {k: c for k, c in self.cache.items() if c in live}
        self.send_list()

    def _open(self, p: dict, stored: bool):
        with self.lock:
            self.project, self.stored = p, stored
            self.clips, self.cache = {}, {}
            for cid, m in p["clips"].items():
                try:
                    with open(projects.clip_path(p["id"], cid), "rb") as f:
                        f.seek(44)                     # our own WAV header (audio.write_wav)
                        self.clips[cid] = f.read()
                except OSError:
                    continue
                self.cache[(m["text"], m["style"])] = cid
            p["clips"] = {c: m for c, m in p["clips"].items() if c in self.clips}
            self.take = [c if c in self.clips else 0 for c in p["take"]]
            self.next_id = max(p.get("next_id", 1), max(p["clips"], default=0) + 1)
        self.emit("project", self._state())
        if any(self.take):
            self._publish({"quiet": True, "open": True}, save=False)
        else:
            self.emit("take-none", {})
        self.send_list()

    def start(self):
        """At launch: the newest project, or a new empty one."""
        items = projects.listing()
        p = projects.load(items[0]["id"]) if items else None
        self._open(p or projects.blank(self.cfg.get("mood", "")), bool(p))

    def _guard(self) -> bool:
        if self.busy:
            self.emit("toast", {"message": "Wait until Harry finishes, then switch projects"})
        return not self.busy

    def update(self, name, mood, paras):
        """The page changed the name, mood or script: save it."""
        if not self.project:
            return
        paras = [str(t or "").strip()[:5000] for t in (paras if isinstance(paras, list) else [])][:200] or [""]
        self.project["name"] = str(name or "").strip()[:120]
        self.project["mood"] = str(mood or "").strip()[:500]
        if not self.busy:
            self.project["paras"] = paras
        self.store()
        self.emit("saved", {"id": self.project["id"]})

    def open_project(self, pid):
        if not self._guard() or not isinstance(pid, str):
            return
        if self.project and pid == self.project["id"]:
            return
        try:
            p = projects.load(pid)
        except ValueError:
            p = None
        if not p:
            self.emit("toast", {"message": "That project couldn't be opened"})
            self.send_list()
            return
        self.store(prune=True)
        self._open(p, True)

    def new_project(self):
        if not self._guard():
            return
        self.store(prune=True)
        self._open(projects.blank(self.cfg.get("mood", "")), False)

    # ---------- Hear Harry: his intro, made once with the user's key and kept
    def intro_path(self) -> Path:
        import hashlib
        h = hashlib.sha1((INTRO + "|" + INTRO_STYLE).encode()).hexdigest()[:10]
        return projects.DATA_DIR / f"intro-{h}.wav"

    def intro(self, where: str):
        path = self.intro_path()
        if path.is_file():
            self.emit("intro", {"where": where, "url": path.as_uri()})
        elif not self.key or not self.online or self.intro_busy:
            self.emit("intro", {"where": where, "url": ""})        # the page plays the AI Studio sample
        else:
            # its own thread and Gemini client: never holds up Generate, Redo or the key buttons
            self.intro_busy = True
            threading.Thread(target=self._intro, args=(where, path, self.key, list(self.models)),
                             daemon=True).start()

    def _intro(self, where, path, key, models):
        self._send("intro-making", {"where": where})
        try:
            pcm = self._intro_speak(key, models)
            audio.write_wav(path, pcm)
        except (GeminiError, OSError) as e:
            if isinstance(e, GeminiError) and e.kind == "offline":
                self._set_online(False)
            self._send("intro", {"where": where, "url": ""})
            return
        finally:
            self.intro_busy = False
        for old in projects.DATA_DIR.glob("intro-*.wav"):     # an older intro text
            if old != path:
                old.unlink(missing_ok=True)
        self._set_online(True)
        self._send("intro", {"where": where, "url": path.as_uri()})

    @staticmethod
    def _intro_speak(key, models):
        g = Gemini()
        models = models or list_tts_models(key)
        if not models:
            raise GeminiError("nomodel")
        last = None
        for m in models:                      # next model if this one is gone or out of quota
            try:
                return g.speak(key, m, INTRO, INTRO_STYLE)
            except GeminiError as e:
                if e.kind not in ("quota", "notfound"):
                    raise
                last = e
        raise last

    # ---------- export
    def export(self, fmt: str):
        if fmt not in ("MP3", "WAV"):
            return
        if not any(self.take):
            self.emit("export-failed", {"message": "Generate first, then export"})
            return
        self._run("export-failed", {}, self._export, fmt, list(self.take), self.project["name"])

    def _export(self, fmt, take, name):
        dest_dir = Path(self.cfg.get("folder") or default_folder())
        pcm, _ = audio.join([self.clips.get(c, b"") for c in take])
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
            base, ext = projects.slug(name), fmt.lower()
            dest = dest_dir / f"{base}.{ext}"
            n = 2
            while dest.exists():
                dest, n = dest_dir / f"{base}-{n}.{ext}", n + 1
            if fmt == "WAV":
                audio.write_wav(dest, pcm)
            else:
                ffmpeg = shutil.which("ffmpeg")
                if not ffmpeg:
                    raise RuntimeError("MP3 export needs ffmpeg. Install it, or export WAV")
                with tempfile.TemporaryDirectory(prefix="harry-") as td:
                    src = Path(td) / "take.wav"
                    audio.write_wav(src, pcm)
                    part = dest.with_name(dest.name + ".part")
                    r = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
                                        "-ar", "44100", "-codec:a", "libmp3lame", "-b:a", "192k", "-f", "mp3", str(part)],
                                       capture_output=True, timeout=300)
                    if r.returncode != 0 or not part.exists():
                        part.unlink(missing_ok=True)
                        raise RuntimeError("ffmpeg couldn't make the MP3")
                    part.replace(dest)
        except (OSError, RuntimeError, subprocess.SubprocessError) as e:
            msg = str(e) if isinstance(e, RuntimeError) else "Couldn't save to that folder: " + (getattr(e, "strerror", "") or str(e))
            self._send("export-failed", {"message": msg})
            return
        missing = sum(1 for i, t in enumerate(self.project["paras"]) if t.strip() and not (i < len(take) and take[i]))
        self._send("exported", {"file": dest.name, "folder": tilde(dest.parent), "path": str(dest),
                                "secs": round(audio.seconds(pcm), 1), "missing": missing})

    def cleanup(self):
        for f in CACHE_DIR.glob(f"take-{os.getpid()}-*.wav"):
            f.unlink(missing_ok=True)


def default_folder() -> str:
    try:
        vids = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_VIDEOS)
    except (AttributeError, TypeError):
        vids = None
    return str(Path(vids or Path.home() / "Videos") / "Voiceovers")


def tilde(path) -> str:
    p, home = str(path), str(Path.home())
    return "~" + p[len(home):] if p == home or p.startswith(home + "/") else p
