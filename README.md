# Harry — AI Voiceover Studio

A desktop app for Linux that turns your scripts into voiceovers, in one deep, casual voice: **Harry**.

Paste a script, split it into paragraphs, pick a mood and press Generate. Redo any paragraph on its own, play it back, and export the whole voiceover as one audio file.

## What you need

- Linux with GTK 3 and WebKitGTK (already there on Linux Mint and most GNOME-based desktops)
- Python 3
- An internet connection while generating
- Your own API key, from [aistudio.google.com/apikey](https://aistudio.google.com/apikey)

## Install

```bash
git clone https://github.com/ashirahmed987/Harry-AI-Voiceover-Studio.git
cd Harry-AI-Voiceover-Studio
./install.sh
```

Then open **Harry** from your app menu. On first launch, paste your API key and press Connect.

## Your API key

Harry keeps your key in your system keyring (GNOME Keyring), never in a file and never in this repo. You can replace or remove it any time in Settings.

## Files

- `harry.py`: the app window (GTK 3 + WebKitGTK)
- `ui/`: the app screens
- `voice.py`, `audio.py`: making, saving and exporting the audio
- `projects.py`: your saved projects (`~/.local/share/harry/projects/`)
- `keystore.py`: the API key in the system keyring
- Settings live in `~/.config/harry/config.json`

## Fonts

Geist and Geist Mono, under the SIL Open Font License (`ui/fonts/OFL-Geist.txt`).
