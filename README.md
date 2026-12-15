# Harry — AI Voiceover Studio

Ahmad's desktop voiceover app for Linux Mint. One voice, **Harry** (Google Gemini TTS voice "Charon").

- Design (source of truth): `~/Desktop/Voiceover/design/voiceover-main.html` (Iris). Notes: `~/Desktop/Voiceover/PROJECT.md`.
- `harry.py`: native window (GTK 3 + WebKitGTK, already on Mint). `ui/`: the app UI built from the design.
- `tools/build_ui.py`: rebuilds `ui/index.html` from the design. `ui/shell.js`: window controls, theme saving, links.
- Install / update the launcher: `./install.sh`, then open **Harry** from the menu. Dev tools: `python3 harry.py --dev`.
- Settings: `~/.config/harry/config.json`. The Gemini API key is never stored in this repo or in files.

Fonts: Geist + Geist Mono (SIL Open Font License, `ui/fonts/OFL-Geist.txt`).
