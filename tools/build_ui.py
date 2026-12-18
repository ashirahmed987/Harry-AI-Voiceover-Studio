#!/usr/bin/env python3
"""Builds ui/index.html from Iris's design (~/Desktop/Voiceover/design/voiceover-main.html).

The design file stays the single source of truth for looks. This script only
applies the changes a real desktop window needs, and fails loudly if the
design changed so much that an expected piece is missing:
  - fonts come from ui/fonts (works offline) instead of Google Fonts
  - the window fills the whole native window (no demo backdrop, no rounded corners)
  - the demo-only "Demo: wrong key / no internet" links are removed
  - shell.js is loaded last (window controls, theme saving, links)
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # the app repo
SRC = Path.home() / "Desktop" / "Voiceover" / "design" / "voiceover-main.html"  # Iris's design
OUT = ROOT / "ui" / "index.html"

FONT_FACE = """<style>
@font-face{font-family:'Geist';src:url(fonts/Geist-Variable.woff2) format('woff2');font-weight:100 900;font-display:block}
@font-face{font-family:'Geist Mono';src:url(fonts/GeistMono-Variable.woff2) format('woff2');font-weight:100 900;font-display:block}
</style>"""

WINDOW_CSS = """
/* ---------- desktop window (added by tools/build_ui.py) ---------- */
html,body{height:100%;overflow:hidden}
body{padding:0!important;display:block!important;background:var(--bg)!important}
.win{width:100vw!important;height:100vh!important;border-radius:0!important;box-shadow:none!important}
.titlebar{-webkit-user-select:none}
.titlebar [data-drag]{flex:1;align-self:stretch;display:flex;align-items:center;justify-content:center;cursor:default}
.app,.titlebar [data-drag]{pointer-events:auto}
.rz{position:fixed;z-index:100}
.rz.n{top:0;left:6px;right:6px;height:4px;cursor:n-resize}.rz.s{bottom:0;left:6px;right:6px;height:5px;cursor:s-resize}
.rz.w{left:0;top:6px;bottom:6px;width:5px;cursor:w-resize}.rz.e{right:0;top:6px;bottom:6px;width:5px;cursor:e-resize}
.rz.nw{left:0;top:0;width:8px;height:8px;cursor:nw-resize}.rz.ne{right:0;top:0;width:8px;height:8px;cursor:ne-resize}
.rz.sw{left:0;bottom:0;width:8px;height:8px;cursor:sw-resize}.rz.se{right:0;bottom:0;width:10px;height:10px;cursor:se-resize}
.maxed .rz{display:none}
</style>"""


def rep(html: str, old: str, new: str, count: int = 1) -> str:
    n = html.count(old)
    if n != count:
        raise SystemExit(f"build_ui: expected {count}x, found {n}x: {old[:70]!r}")
    return html.replace(old, new)


def main() -> None:
    h = SRC.read_text(encoding="utf-8")
    # fonts: local files instead of Google Fonts
    h = rep(h, '<link rel="preconnect" href="https://fonts.googleapis.com">\n', "")
    h = rep(h, '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n', "")
    start = h.index('<link href="https://fonts.googleapis.com/css2?family=Geist')
    end = h.index(">", start) + 1
    h = h[:start] + FONT_FACE + h[end:]
    # version in the Settings footer, from the VERSION file (0.x until launch, then 1.0)
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    h = rep(h, "Harry — AI Voiceover Studio 1.0 · voice: Harry", f"Harry — AI Voiceover Studio v{version} · voice: Harry")
    # title
    h = rep(h, "<title>Harry — AI Voiceover Studio · Design</title>", "<title>Harry — AI Voiceover Studio</title>")
    # window fills the native window
    h = rep(h, "@media (prefers-reduced-motion:reduce)", WINDOW_CSS.replace("</style>", "") + "\n@media (prefers-reduced-motion:reduce)")
    # titlebar middle = drag area
    h = rep(h, "<span data-wintitle>", '<span data-drag><span data-wintitle>')
    h = rep(h, "Product launch intro — Harry</span>\n    <span class=\"ctl\">",
            "Product launch intro — Harry</span></span>\n    <span class=\"ctl\">")
    h = rep(h, '<button aria-label="Minimise">', '<button aria-label="Minimise" data-win="min">')
    h = rep(h, '<button aria-label="Maximise">', '<button aria-label="Maximise" data-win="max">')
    h = rep(h, '<button class="x" aria-label="Close">', '<button class="x" aria-label="Close" data-win="close">')
    # resize edges for the frameless window
    edges = "".join(f'<div class="rz {e}" data-rz="{e}"></div>' for e in ("n", "s", "w", "e", "nw", "ne", "sw", "se"))
    h = rep(h, '<div class="win" id="win">', '<div class="win" id="win">' + edges)
    # demo-only links on the first-launch screen
    start = h.index('<div class="demo-links">')
    end = h.index("</div>", start) + len("</div>")
    h = h[:start] + h[end:]
    # the design's demo script -> the app's real script (ui/app.js, based on it)
    start = h.index("<script>\nconst $=")
    end = h.index("</script>", start) + len("</script>")
    h = h[:start] + '<script src="app.js"></script>' + h[end:]
    # shell script last
    h = rep(h, "</body>", '<script src="shell.js"></script>\n</body>')
    OUT.write_text(h, encoding="utf-8")
    print(f"wrote {OUT} ({len(h)} bytes)")


if __name__ == "__main__":
    main()
