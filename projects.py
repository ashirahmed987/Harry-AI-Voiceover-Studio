"""Projects: each voiceover is a folder in ~/.local/share/harry/projects/<id>/

    project.json   name, mood, paragraphs, the take (clip id per paragraph),
                   and what each clip says (text, style, seconds)
    clips/<n>.wav  one clip per recorded paragraph (24 kHz mono 16-bit)

Old clips nobody uses any more (not in the take, not matching a paragraph's
current text) are pruned on save.
"""
import json
import os
import re
import secrets
import time
import unicodedata
from pathlib import Path

from audio import GAP

DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "harry"
PROJECTS = DATA_DIR / "projects"
ID_RE = re.compile(r"^[a-z0-9]{12}$")


def new_id() -> str:
    return secrets.token_hex(6)


def folder(pid: str) -> Path:
    if not ID_RE.match(pid or ""):
        raise ValueError("bad project id")
    return PROJECTS / pid


def clip_path(pid: str, cid: int) -> Path:
    return folder(pid) / "clips" / f"{int(cid)}.wav"


def _read(pid: str):
    try:
        data = json.loads((folder(pid) / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def clean(data: dict, pid: str) -> dict:
    """A project.json read from disk, checked field by field."""
    paras = [str(p)[:5000] for p in data.get("paras", []) if isinstance(p, str)][:200] or [""]
    clips = {}
    for k, v in (data.get("clips") or {}).items():
        if str(k).isdigit() and isinstance(v, dict):
            clips[int(k)] = {"text": str(v.get("text", "")), "style": str(v.get("style", "")),
                             "secs": float(v.get("secs", 0) or 0)}
    take = [int(c) if isinstance(c, int) and c in clips else 0 for c in data.get("take", [])][:len(paras)]
    return {
        "id": pid,
        "name": str(data.get("name", ""))[:120],
        "mood": str(data.get("mood", ""))[:500],
        "created": float(data.get("created", 0) or 0),
        "updated": float(data.get("updated", 0) or 0),
        "paras": paras,
        "take": take + [0] * (len(paras) - len(take)),
        "clips": clips,
        "next_id": max(int(data.get("next_id", 0) or 0) if str(data.get("next_id", "")).isdigit() else 0,
                       max(clips, default=0) + 1),
    }


def load(pid: str):
    data = _read(pid)
    return clean(data, pid) if data else None


def save(p: dict, prune: bool = False) -> None:
    """Write project.json. With prune, clips that neither the take nor any
    paragraph's current text uses are dropped (only when leaving the project,
    so an Undo can still bring a deleted paragraph's audio back)."""
    d = folder(p["id"])
    d.mkdir(parents=True, exist_ok=True)
    if prune:
        keep = set(c for c in p["take"] if c)
        keep |= {cid for cid, m in p["clips"].items() if m["text"] in p["paras"]}
        p["clips"] = {cid: m for cid, m in p["clips"].items() if cid in keep}
    clips = p["clips"]
    keep = set(clips)
    used = [clips[c]["secs"] for c in p["take"] if c in clips]
    total = sum(used) + GAP * max(0, len(used) - 1)       # same as the joined take
    out = {"version": 1, "next_id": int(p.get("next_id", 1)), "name": p["name"], "mood": p["mood"], "created": p["created"],
           "updated": p["updated"], "paras": p["paras"], "take": p["take"], "total": round(total, 2),
           "clips": {str(k): v for k, v in clips.items()}}
    tmp = d / "project.json.tmp"
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(d / "project.json")
    cdir = d / "clips"
    if prune and cdir.is_dir():
        for f in cdir.glob("*.wav"):
            if f.stem.isdigit() and int(f.stem) not in keep:
                f.unlink(missing_ok=True)


def listing() -> list:
    """All projects, newest first: id, name, updated, total, and text for search."""
    out = []
    if PROJECTS.is_dir():
        for d in PROJECTS.iterdir():
            if not ID_RE.match(d.name):
                continue
            data = _read(d.name)
            if not data:
                continue
            paras = [p for p in data.get("paras", []) if isinstance(p, str)]
            out.append({"id": d.name, "name": str(data.get("name", ""))[:120],
                        "updated": float(data.get("updated", 0) or 0),
                        "total": float(data.get("total", 0) or 0),
                        "text": " ".join(paras)[:2000]})
    out.sort(key=lambda p: -p["updated"])
    return out


def blank(mood: str) -> dict:
    now = time.time()
    return {"id": new_id(), "name": "", "mood": mood, "created": now, "updated": now,
            "paras": [""], "take": [0], "clips": {}}


def slug(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:60].strip("-")
    return s or "voiceover"
