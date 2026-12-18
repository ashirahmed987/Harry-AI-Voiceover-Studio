"""Harry's voice: key handling, generating paragraphs, the playable take.

Gemini calls run on a worker thread; results go back to the UI on the GTK
main loop through `emit(event, data)`. The key stays in this object and the
system keyring; it is never sent to the page, written to disk or logged.
"""
import datetime
import os
import threading
import time
from pathlib import Path

from gi.repository import Gio, GLib

import audio
import keystore
from gemini import Gemini, GeminiError, list_tts_models

CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "harry"
HOST = "generativelanguage.googleapis.com"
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
        self.clips = {}                  # clip id -> pcm (every clip made this session)
        self.cache = {}                  # (text, style) -> clip id
        self.take = []                   # clip id per paragraph in the playable take (0 = none)
        self.next_id = 1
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
            self.cache[(paras[i], style)] = self._keep(pcm)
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
        self._run("gen-failed", {"i": i, "redo": True}, self._redo, i, paras, str(style or "").strip()[:500])

    def _redo(self, i, paras, style):
        self._send("para", {"i": i, "state": "busy"})
        try:
            pcm = self._speak(paras[i], style)
        except GeminiError as e:
            self._send("para", {"i": i, "state": "error"})
            self._fail("gen-failed", e, {"i": i, "redo": True})
            return
        cid = self.cache[(paras[i], style)] = self._keep(pcm)
        take = (self.take + [0] * len(paras))[:len(paras)]
        take[i] = cid
        self.take = take
        self._send("para", {"i": i, "state": "done", "dur": round(audio.seconds(pcm), 2)})
        self._publish({"redo": i})

    def _keep(self, pcm: bytes) -> int:
        cid, self.next_id = self.next_id, self.next_id + 1
        self.clips[cid] = pcm
        return cid

    def retake(self, ids):
        """The page deleted or restored paragraphs: rebuild the take in this order."""
        if self.busy or not isinstance(ids, list) or len(ids) > 200:
            return
        ids = [i if isinstance(i, int) and i in self.clips else 0 for i in ids]
        self.take = ids
        if any(ids):
            self._publish({"quiet": True})

    def _publish(self, info: dict):
        pcm, durs = audio.join([self.clips.get(c, b"") for c in self.take])
        self.take_n += 1
        path = CACHE_DIR / f"take-{os.getpid()}-{self.take_n}.wav"
        audio.write_wav(path, pcm)
        prev = CACHE_DIR / f"take-{os.getpid()}-{self.take_n - 1}.wav"
        prev.unlink(missing_ok=True)
        self._send("take", {"url": path.as_uri(), "durs": [round(d, 3) for d in durs],
                            "peaks": audio.peaks(pcm), "total": round(audio.seconds(pcm), 3),
                            "ids": list(self.take), **info})

    def cleanup(self):
        for f in CACHE_DIR.glob(f"take-{os.getpid()}-*.wav"):
            f.unlink(missing_ok=True)
