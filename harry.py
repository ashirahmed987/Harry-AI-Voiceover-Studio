#!/usr/bin/env python3
"""Harry — AI Voiceover Studio.

A native Linux Mint window (GTK 3 + WebKitGTK, both already on the system) that
shows the app UI from ui/index.html. The UI talks to this file through a small
message bridge ("harry"): window controls, dragging/resizing the frameless
window, the window title, saved settings and opening links in the browser.

Settings live in ~/.config/harry/config.json (theme etc.).
The Gemini API key is NOT stored there: it lives in the system keyring
(keystore.py) and never reaches the page, the disk or a log.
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

from voice import Voice, default_folder, tilde  # noqa: E402

APP_ID = "harry"
APP_NAME = "Harry — AI Voiceover Studio"
HERE = Path(__file__).resolve().parent
UI = HERE / "ui" / "index.html"
ICON = HERE / "assets" / "harry.svg"
SAMPLE = HERE / "assets" / "harry-sample.ogg"
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "harry"
CONFIG_FILE = CONFIG_DIR / "config.json"
CASUAL = "Say this casually and relaxed, like talking to a friend."
DEFAULT_CONFIG = {"theme": "dark", "fmt": "MP3", "mood": CASUAL}
SAVABLE = {"theme": {"dark", "light", "system"}, "fmt": {"MP3", "WAV"}}  # key -> allowed values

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
        if not isinstance(data, dict):
            return cfg
        for k, allowed in SAVABLE.items():
            if data.get(k) in allowed:
                cfg[k] = data[k]
        if isinstance(data.get("key_added"), str) and len(data["key_added"]) == 10:
            cfg["key_added"] = data["key_added"]
        if isinstance(data.get("mood"), str):
            cfg["mood"] = data["mood"].strip()[:500]
        if isinstance(data.get("folder"), str) and data["folder"].startswith("/"):
            cfg["folder"] = data["folder"]
    except (OSError, ValueError):
        pass
    return cfg


def view_from_args(args) -> str:
    for a in args[1:]:
        if a in ("--settings", "--welcome"):
            return a[2:]
    return ""


# Edit items kept in the right-click menu of text fields (everything else is removed).
A = WebKit2.ContextMenuAction
EDIT_ACTIONS = {A.CUT, A.COPY, A.PASTE, A.PASTE_AS_PLAIN_TEXT, A.DELETE, A.SELECT_ALL,
                A.SPELLING_GUESS, A.NO_GUESSES_FOUND, A.IGNORE_SPELLING, A.LEARN_SPELLING,
                A.INSERT_EMOJI}


class SystemTheme:
    """Whether the desktop is in dark mode, and a callback when that changes.

    WebKitGTK's prefers-color-scheme only follows a GTK theme literally named
    "Adwaita-dark", so Mint's dark themes look light to the page. Read the
    desktop's own setting instead: the XDG portal color-scheme
    (1 = dark, 2 = light), falling back to the GTK theme name.
    """

    def __init__(self, on_change):
        self.on_change = on_change
        self.portal = None
        self.scheme = 0
        try:
            self.portal = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None,
                "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                "org.freedesktop.portal.Settings", None)
            self.scheme = self.read_portal()
            self.portal.connect("g-signal", self.on_portal_signal)
        except GLib.Error:
            self.portal = None
        Gtk.Settings.get_default().connect("notify::gtk-theme-name", lambda *a: self.changed())

    def read_portal(self) -> int:
        for method in ("ReadOne", "Read"):
            try:
                v = self.portal.call_sync(method, GLib.Variant("(ss)", ("org.freedesktop.appearance", "color-scheme")),
                                          Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
                return int(v)
            except (GLib.Error, TypeError, ValueError):
                continue
        return 0

    def on_portal_signal(self, _proxy, _sender, signal, params):
        if signal == "SettingChanged":
            ns, key, value = params.unpack()
            if ns == "org.freedesktop.appearance" and key == "color-scheme":
                self.scheme = int(value)
                self.changed()

    @property
    def dark(self) -> bool:
        if self.scheme in (1, 2):
            return self.scheme == 1
        name = Gtk.Settings.get_default().get_property("gtk-theme-name") or ""
        return "dark" in name.lower()

    def changed(self):
        self.on_change(self.dark)


def save_config(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    tmp.replace(CONFIG_FILE)


class HarryWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application, args):
        super().__init__(application=app, title=APP_NAME)
        self.dev = "--dev" in args
        self.cfg = load_config()
        self.set_default_size(1280, 800)
        self.set_size_request(1100, 700)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_decorated(False)          # the design draws its own titlebar
        # the installed theme icon "harry" (all sizes), with the SVG as a fallback
        if Gtk.IconTheme.get_default().has_icon(APP_ID):
            self.set_icon_name(APP_ID)
        elif ICON.exists():
            self.set_icon_from_file(str(ICON))
        self.maxed = False
        self.normal_size = (1280, 800)     # size to go back to after maximise
        self.connect("window-state-event", self.on_state)
        self.connect("configure-event", self.on_configure)
        self.system = SystemTheme(self.on_system_theme)
        self.voice = Voice(self.emit, self.cfg, lambda: save_config(self.cfg))
        self.closing = False
        self.connect("delete-event", self.on_delete)
        self.connect("destroy", lambda *a: self.voice.cleanup())

        ucm = WebKit2.UserContentManager()
        ucm.register_script_message_handler("harry")
        ucm.connect("script-message-received::harry", self.on_message)
        # settings are available to the page before its own scripts run
        ucm.add_script(WebKit2.UserScript(
            "window.HARRY_CFG = " + json.dumps({
                "theme": self.cfg["theme"], "systemDark": self.system.dark,
                "fmt": self.cfg["fmt"], "mood": self.cfg["mood"], "casual": CASUAL,
                "folder": tilde(self.cfg.get("folder") or default_folder()),
                "sampleUrl": SAMPLE.as_uri() if SAMPLE.exists() else "",
                **self.voice.key_info()}) + ";",
            WebKit2.UserContentInjectedFrames.TOP_FRAME,
            WebKit2.UserScriptInjectionTime.START, None, None))

        self.web = WebKit2.WebView.new_with_user_content_manager(ucm)
        self.web.set_background_color(Gdk.RGBA(0, 0, 0, 1))   # no white flash on start
        s = self.web.get_settings()
        s.set_enable_developer_extras(self.dev)
        s.set_allow_file_access_from_file_urls(True)
        s.set_enable_back_forward_navigation_gestures(False)
        self.web.connect("decide-policy", self.on_policy)
        self.web.connect("context-menu", self.on_menu)
        self.web.connect("create", self.on_create)
        self.add(self.web)
        v = view_from_args(args)
        self.web.load_uri(UI.as_uri() + ("#" + v if v else ""))

    def js(self, code: str) -> None:
        self.web.evaluate_javascript(code, -1, None, None, None, None, None)

    def emit(self, event: str, data: dict) -> None:
        """Send an event to the page (window.harryEvent)."""
        self.js(f"window.harryEvent&&harryEvent({json.dumps(event)},{json.dumps(data)})")

    def show_view(self, v: str) -> None:
        """Switch screens when Harry is launched again with --settings / --welcome."""
        if v:
            self.js(f"window.view&&view({json.dumps(v)})")

    def on_system_theme(self, dark: bool) -> None:
        self.js(f"window.harrySystemDark&&harrySystemDark({str(dark).lower()})")

    # ---- right-click: edit items in text fields (and Copy on selected text), nothing else
    def on_menu(self, _view, menu, _event, hit):
        if self.dev:
            return False
        if not (hit.context_is_editable() or hit.context_is_selection()):
            return True
        allowed = EDIT_ACTIONS if hit.context_is_editable() else {A.COPY}
        for item in list(menu.get_items()):
            if item.get_stock_action() not in allowed and not item.is_separator():
                menu.remove(item)
        items = menu.get_items()
        while items and items[0].is_separator():          # tidy leftover separators
            menu.remove(items[0]); items = menu.get_items()
        while items and items[-1].is_separator():
            menu.remove(items[-1]); items = menu.get_items()
        return not items

    # ---- target=_blank links / window.open(): open in the browser, never a new window
    def on_create(self, _view, action):
        self.open_url(action.get_request().get_uri())
        return None

    # ---- links: only our own files load inside the window; web links open in the browser
    def on_policy(self, _view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            decision.ignore()
            self.open_url(decision.get_navigation_action().get_request().get_uri())
            return True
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
            if self.maxed:
                self.unmaximize()
            else:
                self.normal_size = self.get_size()
                self.maximize()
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
            elif key == "mood" and isinstance(value, str):
                self.cfg["mood"] = value.strip()[:500] or CASUAL
                save_config(self.cfg)
        elif cmd == "open":
            self.open_url(str(msg.get("url") or ""))
        # ---- Harry's voice
        elif cmd == "connect":
            self.voice.connect_key(str(msg.get("key") or ""), str(msg.get("where") or "welcome"))
        elif cmd == "test-key":
            self.voice.test_key()
        elif cmd == "remove-key":
            self.voice.remove_key()
        elif cmd == "paste":
            target = str(msg.get("target") or "")
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).request_text(
                lambda _c, text: self.emit("paste", {"target": target, "text": (text or "").strip()[:500]}))
        elif cmd == "generate" and isinstance(msg.get("paras"), list):
            self.voice.generate(msg["paras"], msg.get("style"))
        elif cmd == "redo" and isinstance(msg.get("paras"), list):
            self.voice.redo(msg.get("i"), msg["paras"], msg.get("style"))
        # ---- projects + export
        elif cmd == "ready":
            self.voice.start()
        elif cmd == "save-project":
            self.voice.update(msg.get("name"), msg.get("mood"), msg.get("paras"))
        elif cmd == "open-project":
            self.voice.open_project(msg.get("id"))
        elif cmd == "new-project":
            self.voice.new_project()
        elif cmd == "export":
            self.voice.export(str(msg.get("fmt") or ""))
        elif cmd == "choose-folder":
            self.choose_folder()
        elif cmd == "intro":
            self.voice.intro("big" if msg.get("where") == "big" else "panel")
        elif cmd == "close-ready":
            self.finish_close()
        elif cmd == "retake":
            self.voice.retake(msg.get("ids"))
        elif cmd == "check-net":
            self.voice.check_net(announce=bool(msg.get("announce")))

    def choose_folder(self) -> None:
        dlg = Gtk.FileChooserNative.new("Save voiceovers to", self, Gtk.FileChooserAction.SELECT_FOLDER,
                                        "Choose", "Cancel")
        cur = Path(self.cfg.get("folder") or default_folder())
        dlg.set_current_folder(str(cur if cur.is_dir() else Path.home()))
        if dlg.run() == Gtk.ResponseType.ACCEPT and dlg.get_filename():
            self.cfg["folder"] = dlg.get_filename()
            save_config(self.cfg)
            self.emit("folder", {"folder": tilde(self.cfg["folder"])})
        dlg.destroy()

    def on_delete(self, *_a):
        """Closing: let the page send its last unsaved edit, then save and close."""
        if self.closing:
            return False
        self.closing = True
        self.js("try{window.saveNow&&saveNow()}catch(e){}"
                "window.webkit.messageHandlers.harry.postMessage(JSON.stringify({cmd:'close-ready'}))")
        GLib.timeout_add(1500, self.finish_close)      # in case the page doesn't answer
        return True

    def finish_close(self):
        if self.get_window() is not None:
            try:
                self.voice.store(prune=True)
            finally:
                self.destroy()
        return False

    def begin_drag(self, edge):
        seat = Gdk.Display.get_default().get_default_seat()
        _screen, x, y = seat.get_pointer().get_position()
        t = Gtk.get_current_event_time() or Gdk.CURRENT_TIME
        if edge is None:
            self.begin_move_drag(1, x, y, t)
        else:
            self.begin_resize_drag(edge, 1, x, y, t)

    def on_configure(self, _w, _event):
        win = self.get_window()
        if not self.maxed and win and not (win.get_state() & Gdk.WindowState.MAXIMIZED):
            self.normal_size = self.get_size()
        return False

    def on_state(self, _w, event):
        was = self.maxed
        self.maxed = bool(event.new_window_state & Gdk.WindowState.MAXIMIZED)
        if was and not self.maxed:
            w, h = self.normal_size        # the window manager adds a few px on restore
            GLib.timeout_add(60, lambda: (self.resize(w, h), False)[1])
        self.js(f"window.harrySetMaxed&&harrySetMaxed({str(self.maxed).lower()})")
        return False


class HarryApp(Gtk.Application):
    def __init__(self):
        test = "".join(c for c in os.environ.get("HARRY_TEST_ID", "") if c.isalnum())[:20]
        super().__init__(application_id="io.local.harry" + (".test" + test if test else ""),
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.win = None

    def do_command_line(self, cmdline):
        args = cmdline.get_arguments()
        if self.win is None:
            self.win = HarryWindow(self, args)
            self.win.connect("destroy", lambda *a: self.quit())
            self.win.show_all()
        else:                              # a second launch brings Harry to the front
            self.win.show_view(view_from_args(args))
        self.win.present()
        return 0

    def do_activate(self):
        if self.win is not None:
            self.win.present()


def main() -> int:
    GLib.set_prgname(APP_ID)               # WM_CLASS instance "harry" = StartupWMClass
    GLib.set_application_name("Harry")
    Gdk.set_program_class("Harry")         # WM_CLASS "harry", "Harry"
    if not UI.exists():
        print("ui/index.html is missing. Run: python3 tools/build_ui.py", file=sys.stderr)
        return 1
    return HarryApp().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
