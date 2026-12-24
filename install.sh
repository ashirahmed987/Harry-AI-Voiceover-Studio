#!/usr/bin/env bash
# Installs Harry for this user: adds the launcher (menu entry + icon).
# Safe to run again after any change.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS="$HOME/.local/share/applications"
HICOLOR="$HOME/.local/share/icons/hicolor"
# The menu entry is named after the app id (io.local.harry) so Cinnamon matches
# Harry's window to it and shows Harry's icon in the panel, not a gear.
DESKTOP="$APPS/io.local.harry.desktop"

# ui/index.html ships ready-built. Rebuild it only where the design source exists.
if [ -f "$HOME/Desktop/Voiceover/design/voiceover-main.html" ]; then
  python3 "$HERE/tools/build_ui.py"
fi
mkdir -p "$APPS" "$HICOLOR/scalable/apps"
cp "$HERE/assets/harry.svg" "$HICOLOR/scalable/apps/harry.svg"
for png in "$HERE"/assets/icons/harry-*.png; do        # fixed sizes for the panel
  size="$(basename "$png" .png)"; size="${size#harry-}"
  mkdir -p "$HICOLOR/${size}x${size}/apps"
  cp "$png" "$HICOLOR/${size}x${size}/apps/harry.png"
done
rm -f "$APPS/harry.desktop"                            # the old name (before v0.4)
cat > "$DESKTOP" <<DESK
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
touch "$HICOLOR"
gtk-update-icon-cache -q -f -t "$HICOLOR" >/dev/null 2>&1 || true
echo "Harry installed. Find it in the menu as \"Harry\"."
