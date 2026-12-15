#!/usr/bin/env python3
"""Harry — AI Voiceover Studio.

A native Linux Mint window (GTK 3 + WebKitGTK, both already on the system) that
shows the app UI from ui/index.html. The UI talks to this file through a small
message bridge ("harry"): window controls, dragging/resizing the frameless
window, the window title, saved settings and opening links in the browser.

Settings live in ~/.config/harry/config.json (theme etc.).
The Gemini API key is NOT stored here (it goes in the system keyring, step 2).
"""
import json
import os
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2  # noqa: E402

APP_ID = "harry"
APP_NAME = "Harry — AI Voiceover Studio"
HERE = Path(__file__).resolve().parent
UI = HERE / "ui" / "index.html"
ICON = HERE / "assets" / "harry.svg"
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "harry"
CONFIG_FILE = CONFIG_DIR / "config.json"
DEFAULT_CONFIG = {"theme": "dark"}
SAVABLE = {"theme": {"dark", "light", "system"}}  # key -> allowed values

EDGES = {
    "n": Gdk.WindowEdge.NORTH, "s": Gdk.WindowEdge.SOUTH,
    "w": Gdk.WindowEdge.WEST, "e": Gdk.WindowEdge.EAST,
    "nw": Gdk.WindowEdge.NORTH_WEST, "ne": Gdk.WindowEdge.NORTH_EAST,
    "sw": Gdk.WindowEdge.SOUTH_WEST, "se": Gdk.WindowEdge.SOUTH_EAST,
}


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        for k, allowed in SAVABLE.items():
            if data.get(k) in allowed:
                cfg[k] = data[k]
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    tmp.replace(CONFIG_FILE)


class HarryWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application):
        super().__init__(application=app, title=APP_NAME)
        self.cfg = load_config()
        self.set_default_size(1280, 800)
        self.set_size_request(1100, 700)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_decorated(False)          # the design draws its own titlebar
        if ICON.exists():
            self.set_icon_from_file(str(ICON))
        self.maxed = False
        self.connect("window-state-event", self.on_state)

        ucm = WebKit2.UserContentManager()
        ucm.register_script_message_handler("harry")
        ucm.connect("script-message-received::harry", self.on_message)
        # settings are available to the page before its own scripts run
        ucm.add_script(WebKit2.UserScript(
            "window.HARRY_CFG = " + json.dumps(self.cfg) + ";",
            WebKit2.UserContentInjectedFrames.TOP_FRAME,
            WebKit2.UserScriptInjectionTime.START, None, None))

        self.web = WebKit2.WebView.new_with_user_content_manager(ucm)
        self.web.set_background_color(Gdk.RGBA(0, 0, 0, 1))   # no white flash on start
        s = self.web.get_settings()
        s.set_enable_developer_extras("--dev" in sys.argv)
        s.set_allow_file_access_from_file_urls(True)
        s.set_enable_back_forward_navigation_gestures(False)
        self.web.connect("decide-policy", self.on_policy)
        self.web.connect("context-menu", lambda *a: "--dev" not in sys.argv)  # no "Reload/Back" menu
        self.add(self.web)
        self.web.load_uri(UI.as_uri() + self.start_hash())

    @staticmethod
    def start_hash() -> str:
        for a in sys.argv[1:]:
            if a in ("--settings", "--welcome"):
                return "#" + a[2:]
        return ""

    # ---- links: only our own files load inside the window; web links open in the browser
    def on_policy(self, _view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri()
            if not uri.startswith("file://"):
                decision.ignore()
                self.open_url(uri)
                return True
        return False

    def open_url(self, url: str) -> None:
        if url.startswith("https://"):
            Gio.AppInfo.launch_default_for_uri(url, None)

    # ---- bridge from the UI
    def on_message(self, _ucm, js_result):
        try:
            msg = json.loads(js_result.get_js_value().to_string())
        except (ValueError, AttributeError):
            return
        cmd = msg.get("cmd")
        if cmd == "min":
            self.iconify()
        elif cmd == "max":
            self.unmaximize() if self.maxed else self.maximize()
        elif cmd == "close":
            self.close()
        elif cmd == "drag":
            self.begin_drag(None)
        elif cmd == "resize" and msg.get("edge") in EDGES and not self.maxed:
            self.begin_drag(EDGES[msg["edge"]])
        elif cmd == "title":
            text = str(msg.get("text") or "")[:200]
            self.set_title(text or APP_NAME)
        elif cmd == "save":
            key, value = msg.get("key"), msg.get("value")
            if key in SAVABLE and value in SAVABLE[key]:
                self.cfg[key] = value
                save_config(self.cfg)
        elif cmd == "open":
            self.open_url(str(msg.get("url") or ""))

    def begin_drag(self, edge):
        seat = Gdk.Display.get_default().get_default_seat()
        _screen, x, y = seat.get_pointer().get_position()
        t = Gtk.get_current_event_time() or Gdk.CURRENT_TIME
        if edge is None:
            self.begin_move_drag(1, x, y, t)
        else:
            self.begin_resize_drag(edge, 1, x, y, t)

    def on_state(self, _w, event):
        self.maxed = bool(event.new_window_state & Gdk.WindowState.MAXIMIZED)
        self.web.evaluate_javascript(f"window.harrySetMaxed&&harrySetMaxed({str(self.maxed).lower()})",
                                     -1, None, None, None, None, None)
        return False


class HarryApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="io.local.harry", flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.win = None

    def do_command_line(self, _cmdline):
        self.activate()
        return 0

    def do_activate(self):
        if self.win is None:
            self.win = HarryWindow(self)
            self.win.show_all()
        self.win.present()                 # a second launch just brings Harry to the front


def main() -> int:
    GLib.set_prgname(APP_ID)               # matches StartupWMClass in harry.desktop
    GLib.set_application_name("Harry")
    if not UI.exists():
        print("ui/index.html is missing. Run: python3 tools/build_ui.py", file=sys.stderr)
        return 1
    return HarryApp().run(sys.argv[:1])


if __name__ == "__main__":
    sys.exit(main())
