"""Talks to the voice service for Harry's voice (text-to-speech).

Harry = the prebuilt voice "Charon". Every call sends the key in the
x-goog-api-key header (never in the URL), and nothing here logs or stores it.

Two request styles are supported, because Google moved TTS to the newer
Interactions API while generateContent still serves it:
  1. POST /v1beta/interactions          (style goes in speech_metadata)
  2. POST /v1beta/models/<m>:generateContent  (style goes before the text)
The first one that works is remembered for the rest of the session.

All audio comes back as 24 kHz, mono, 16-bit PCM (bytes).
"""
import base64
import io
import json
import socket
import urllib.error
import urllib.request
import wave

BASE = "https://generativelanguage.googleapis.com/v1beta"
VOICE = "Charon"
RATE = 24000
TIMEOUT = 90

# best first; any other model with "tts" in its name comes after these
PREFERRED = [
    "gemini-3.8-flash-tts",
    "gemini-3.1-flash-tts-preview",
    "gemini-2.5-flash-preview-tts",
    "gemini-3.8-flash-lite-tts",
    "gemini-2.5-pro-preview-tts",
]


class GeminiError(Exception):
    """kind: badkey | offline | quota | blocked | error"""

    def __init__(self, kind: str, message: str = ""):
        super().__init__(message or kind)
        self.kind = kind
        self.message = message


def _request(method: str, url: str, key: str, body=None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "x-goog-api-key": key, "Content-Type": "application/json", "User-Agent": "Harry/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise _http_error(e) from None
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
        raise GeminiError("offline", str(getattr(e, "reason", e))) from None


def _http_error(e: urllib.error.HTTPError) -> GeminiError:
    try:
        err = json.loads(e.read() or b"{}").get("error", {})
    except ValueError:
        err = {}
    msg = str(err.get("message") or e.reason or "")
    status = str(err.get("status") or "")
    low = (msg + " " + status + " " + json.dumps(err.get("details", ""))).lower()
    if "api_key_invalid" in low or "api key not valid" in low or "api key expired" in low \
            or e.code == 401 or (e.code == 403 and "permission" in low and "key" in low):
        return GeminiError("badkey", msg)
    if e.code == 429 or status == "RESOURCE_EXHAUSTED":
        return GeminiError("quota", msg)
    if e.code == 404:
        return GeminiError("notfound", msg)
    if e.code == 400:
        return GeminiError("badrequest", msg)
    return GeminiError("error", f"{e.code} {msg}".strip())


def list_tts_models(key: str) -> list:
    """Checks the key and returns the TTS models it can use, best first."""
    names, token = [], ""
    for _ in range(10):
        url = f"{BASE}/models?pageSize=1000" + (f"&pageToken={token}" if token else "")
        res = _request("GET", url, key)
        names += [m.get("name", "").split("/")[-1] for m in res.get("models", [])]
        token = res.get("nextPageToken") or ""
        if not token:
            break
    tts = [n for n in names if "tts" in n.lower()]
    ordered = [m for m in PREFERRED if m in tts]
    ordered += sorted(n for n in tts if n not in ordered)
    return ordered


def _find_audio(obj):
    """Finds base64 audio anywhere in a response (both API styles)."""
    if isinstance(obj, dict):
        mime = str(obj.get("mimeType") or obj.get("mime_type") or "")
        if isinstance(obj.get("data"), str) and (obj.get("type") == "audio" or mime.startswith("audio")):
            return obj["data"], mime
        inline = obj.get("inlineData") or obj.get("inline_data")
        if isinstance(inline, dict) and isinstance(inline.get("data"), str):
            return inline["data"], str(inline.get("mimeType") or inline.get("mime_type") or "")
        for v in obj.values():
            hit = _find_audio(v)
            if hit:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = _find_audio(v)
            if hit:
                return hit
    return None


def _to_pcm(raw: bytes) -> bytes:
    if raw[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw)) as w:
            if w.getframerate() != RATE or w.getnchannels() != 1 or w.getsampwidth() != 2:
                raise GeminiError("error", "Unexpected audio format from the voice service")
            return w.readframes(w.getnframes())
    return raw  # headerless audio/l16 (24 kHz mono s16le)


def _blocked(res: dict) -> bool:
    for c in res.get("candidates", []) or []:
        if c.get("finishReason") in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "OTHER"):
            return True
    return bool((res.get("promptFeedback") or {}).get("blockReason"))


class Gemini:
    def __init__(self):
        self.api = None          # "interactions" or "generate", once one works

    def _interactions(self, key, model, text, style):
        content = {"type": "text", "text": text}
        if style:
            content["annotations"] = [{"type": "speech_metadata", "style": style}]
        return _request("POST", f"{BASE}/interactions", key, {
            "model": model,
            "input": [{"type": "user_input", "content": [content]}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": VOICE}]},
        })

    def _generate(self, key, model, text, style):
        prompt = f"{style.rstrip(' .:')}:\n{text}" if style else text
        return _request("POST", f"{BASE}/models/{model}:generateContent", key, {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": VOICE}}},
            },
        })

    def speak(self, key: str, model: str, text: str, style: str) -> bytes:
        """Harry says `text` in the given style. Returns 24 kHz mono 16-bit PCM."""
        order = [self.api] if self.api else ["interactions", "generate"]
        last = None
        for api in order:
            try:
                res = (self._interactions if api == "interactions" else self._generate)(key, model, text, style)
            except GeminiError as e:
                # this request style isn't served for this model: try the other one
                if e.kind in ("notfound", "badrequest") and not self.api:
                    last = e
                    continue
                raise
            hit = _find_audio(res)
            if not hit:
                if _blocked(res):
                    raise GeminiError("blocked", "Harry couldn't read this paragraph")
                last = GeminiError("error", "The voice service sent no audio")
                if not self.api:
                    continue
                raise last
            self.api = api
            pcm = _to_pcm(base64.b64decode(hit[0]))
            if len(pcm) < RATE // 10:
                raise GeminiError("error", "The voice service sent an empty clip")
            return pcm
        raise last or GeminiError("error", "The voice service sent no audio")
