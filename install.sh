#!/usr/bin/env bash
# Installs Harry for this user: builds the UI from Iris's design and adds the
# launcher (menu entry + icon). Safe to run again after any change.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"

python3 "$HERE/tools/build_ui.py"
mkdir -p "$APPS" "$ICONS"
cp "$HERE/assets/harry.svg" "$ICONS/harry.svg"
cat > "$APPS/harry.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Harry
GenericName=AI Voiceover Studio
Comment=Turn scripts into voiceovers with Harry
Exec=python3 "$HERE/harry.py"
Icon=harry
Terminal=false
Categories=AudioVideo;Audio;
Keywords=voiceover;voice;tts;audio;
StartupWMClass=harry
StartupNotify=true
DESK
update-desktop-database "$APPS" >/dev/null 2>&1 || true
gtk-update-icon-cache -q "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
echo "Harry installed. Find it in the menu as \"Harry\"."
