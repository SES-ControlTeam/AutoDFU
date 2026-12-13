"""Plan A: a tray icon with a global hotkey that runs `autodfu run` on the active project.

The UI-independent part (settings, Controller) has no third-party imports so it
can be tested anywhere; pystray / pynput / Pillow are imported only by TrayApp.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .errors import ConfigError
from .project import find_project_root, project_name

DEFAULT_HOTKEY = "<ctrl>+<alt>+u"

EXIT_MESSAGES = {
    0: "Success",
    1: "Build failed",
    2: "No DFU device, or flashing failed",
    3: "Configuration or tool problem",
    4: "Already running",
    130: "Cancelled",
}

ACTIONS = ("run", "build", "flash")

log = logging.getLogger("autodfu.tray")


def default_settings_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "AutoDFU" / "tray.json"
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "autodfu" / "tray.json"


@dataclass
class TraySettings:
    hotkey: str = DEFAULT_HOTKEY
    projects: list[str] = field(default_factory=list)
    active: int = 0
    notify: bool = True
    sound: bool = True

    @classmethod
    def load(cls, path: Path) -> "TraySettings":
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise ConfigError(f"{path}: invalid JSON: {e}") from e
        known = set(cls.__dataclass_fields__)
        unknown = set(data) - known
        if unknown:
            raise ConfigError(f"{path}: unknown key(s): {', '.join(sorted(unknown))}")
        return cls(**data)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")

    def active_project(self) -> Path | None:
        if 0 <= self.active < len(self.projects):
            return Path(self.projects[self.active])
        return None

    def add_project(self, folder: Path) -> Path:
        """Add (or re-select) a project and make it active. Returns its root."""
        root = find_project_root(folder)
        key = str(root)
        if key not in self.projects:
            self.projects.append(key)
        self.active = self.projects.index(key)
        return root


@dataclass
class Result:
    action: str
    project: Path | None
    exit_code: int
    elapsed: float
    output: list[str]

    @property
    def ok(self) -> bool:
        return self.exit_code == 0

    @property
    def summary(self) -> str:
        """One short line for a notification: the FAILED reason if there is one."""
        for line in reversed(self.output):
            if line.startswith("FAILED:"):
                return line[len("FAILED:"):].strip()
        return EXIT_MESSAGES.get(self.exit_code, f"exit code {self.exit_code}")


def _spawn(cmd: list[str]) -> tuple[int, list[str]]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console flash under pythonw
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                          text=True, encoding="utf-8", errors="replace", creationflags=flags, env=env)
    return proc.returncode, proc.stdout.splitlines()


class Controller:
    """Runs one AutoDFU job at a time on a worker thread and reports state changes."""

    def __init__(self, settings: TraySettings,
                 on_state: Callable[[str], None],
                 on_done: Callable[[Result], None],
                 spawn: Callable[[list[str]], tuple[int, list[str]]] = _spawn):
        self.settings = settings
        self.on_state = on_state
        self.on_done = on_done
        self.spawn = spawn
        self.state = "idle"          # idle | busy | ok | fail
        self.last: Result | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    @property
    def busy(self) -> bool:
        return self.state == "busy"

    def _set_state(self, state: str) -> None:
        self.state = state
        self.on_state(state)

    def trigger(self, action: str = "run") -> bool:
        """Start a job. Returns False (and does nothing) while one is already running."""
        if action not in ACTIONS:
            raise ValueError(action)
        log.info("trigger %s", action)
        with self._lock:
            if self.busy:
                log.info("ignored: a job is already running")
                return False
            project = self.settings.active_project()
            if project is None:
                result = Result(action, None, 3, 0.0, ["FAILED: no project selected (use the tray menu to add one)"])
                self._finish(result)
                return False
            self.state = "busy"
        try:
            self.on_state("busy")
        except Exception:
            log.exception("UI callback failed")
        self._thread = threading.Thread(target=self._work, args=(action, project), daemon=True)
        self._thread.start()
        return True

    def wait(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def _work(self, action: str, project: Path) -> None:
        started = time.monotonic()
        cmd = [sys.executable, "-m", "autodfu", action, str(project)]
        log.info("spawn %s", cmd)
        try:
            rc, lines = self.spawn(cmd)
        except Exception as e:  # never leave the controller stuck in "busy"
            log.exception("spawn failed")
            rc, lines = 3, [f"FAILED: could not start autodfu: {e}"]
        self._finish(Result(action, project, rc, time.monotonic() - started, lines))

    def _finish(self, result: Result) -> None:
        log.info("done %s exit=%s %.1fs: %s", result.action, result.exit_code, result.elapsed, result.summary)
        if not result.ok:
            log.info("output:\n%s", "\n".join(result.output[-30:]))
        self.last = result
        for callback, arg in ((self._set_state, "ok" if result.ok else "fail"), (self.on_done, result)):
            try:
                callback(arg)
            except Exception:
                log.exception("UI callback failed")


# ---------------------------------------------------------------- UI (pystray)

COLORS = {"idle": (128, 128, 128), "busy": (230, 160, 0), "ok": (40, 170, 70), "fail": (210, 40, 40)}
STATE_TEXT = {"idle": "Ready", "busy": "Working...", "ok": "Last run OK", "fail": "Last run FAILED"}


def make_icon_image(state: str):
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=COLORS[state] + (255,))
    # A simple down arrow: "download to the board".
    d.rectangle((26, 12, 38, 34), fill="white")
    d.polygon([(16, 32), (48, 32), (32, 50)], fill="white")
    return img


def _open_path(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606
    else:
        subprocess.Popen(["xdg-open", str(path)])


def _beep(ok: bool) -> None:
    if sys.platform == "win32":
        import winsound
        winsound.MessageBeep(winsound.MB_OK if ok else winsound.MB_ICONHAND)
    else:
        sys.stdout.write("\a")
        sys.stdout.flush()


def _ask_folder() -> Path | None:
    try:
        import tkinter
        from tkinter import filedialog
    except ImportError:
        return None
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        chosen = filedialog.askdirectory(title="Select an STM32CubeIDE project folder")
    finally:
        root.destroy()
    return Path(chosen) if chosen else None


class TrayApp:
    def __init__(self, settings: TraySettings, settings_file: Path):
        import pystray

        self._pystray = pystray
        self.settings = settings
        self.settings_file = settings_file
        self.controller = Controller(settings, self._on_state, self._on_done)
        self.hotkey_error: str | None = None
        self._hotkeys = None
        self.icon = pystray.Icon("AutoDFU", make_icon_image("idle"), self._title(), menu=self._menu())

    # -- helpers
    def _project_label(self, path: str) -> str:
        try:
            return f"{project_name(Path(path))}  ({path})"
        except (ConfigError, OSError):
            return f"{path} (not found)"

    def _title(self) -> str:
        proj = self.settings.active_project()
        name = self._project_label(str(proj)).split("  ")[0] if proj else "no project"
        return f"AutoDFU - {name} - {STATE_TEXT[self.controller.state]} [{self.settings.hotkey}]"

    def _notify(self, message: str, title: str = "AutoDFU") -> None:
        if not self.settings.notify:
            return
        try:
            if getattr(self.icon, "HAS_NOTIFICATION", True):
                self.icon.notify(message, title)
        except Exception:  # notifications are best effort on every backend
            pass

    # -- controller callbacks (worker thread)
    def _on_state(self, state: str) -> None:
        self.icon.icon = make_icon_image(state)
        self.icon.title = self._title()

    def _on_done(self, r: Result) -> None:
        what = {"run": "Build & flash", "build": "Build", "flash": "Flash"}[r.action]
        if r.ok:
            self._notify(f"{what} succeeded in {r.elapsed:.1f}s", "AutoDFU: OK")
        else:
            self._notify(r.summary, f"AutoDFU: {what} failed")
        if self.settings.sound:
            try:
                _beep(r.ok)
            except Exception:
                pass

    # -- menu
    def _menu(self):
        ps = self._pystray
        Item, Menu = ps.MenuItem, ps.Menu

        def select(i):
            def _do(icon, item):
                self.settings.active = i
                self._save()
            return _do

        def project_items():
            items = [Item(self._project_label(p), select(i), checked=lambda item, i=i: self.settings.active == i,
                          radio=True) for i, p in enumerate(self.settings.projects)]
            items.append(Item("Add project...", self._add_project))
            if self.settings.projects:
                items.append(Item("Remove selected project", self._remove_project))
            return items

        return Menu(
            Item(lambda item: f"Build and flash ({self.settings.hotkey})",lambda: self.controller.trigger("run"),
                 default=True, enabled=lambda item: not self.controller.busy),
            Item("Build only", lambda: self.controller.trigger("build"), enabled=lambda item: not self.controller.busy),
            Item("Flash only", lambda: self.controller.trigger("flash"), enabled=lambda item: not self.controller.busy),
            Menu.SEPARATOR,
            Item("Project", Menu(project_items)),
            Item("Open last log", self._open_log, enabled=lambda item: self._log_path() is not None),
            Item("Settings file", lambda: _open_path(self.settings_file)),
            Menu.SEPARATOR,
            Item("Quit", self._quit),
        )

    def _save(self) -> None:
        self.settings.save(self.settings_file)
        self.icon.title = self._title()
        self.icon.update_menu()

    def _add_project(self) -> None:
        def worker():
            folder = _ask_folder()
            if folder is None:
                return
            try:
                self.settings.add_project(folder)
            except ConfigError as e:
                self._notify(str(e), "AutoDFU: not a project")
                return
            self._save()
        threading.Thread(target=worker, daemon=True).start()

    def _remove_project(self) -> None:
        if self.settings.active_project() is None:
            return
        del self.settings.projects[self.settings.active]
        self.settings.active = 0
        self._save()

    def _log_path(self) -> Path | None:
        proj = self.settings.active_project()
        log = proj / ".autodfu" / "last.log" if proj else None
        return log if log and log.is_file() else None

    def _open_log(self) -> None:
        log = self._log_path()
        if log:
            _open_path(log)

    def _quit(self) -> None:
        if self._hotkeys:
            self._hotkeys.stop()
        self.icon.stop()

    # -- hotkey
    def _start_hotkey(self) -> None:
        if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
            self.hotkey_error = ("Global hotkeys are not available on Wayland. Bind a desktop shortcut to "
                                 "`autodfu run <project>` instead.")
            return
        try:
            from pynput import keyboard
            self._hotkeys = keyboard.GlobalHotKeys({self.settings.hotkey: self._on_hotkey})
            self._hotkeys.start()
            log.info("hotkey %s registered", self.settings.hotkey)
        except Exception as e:  # bad hotkey string, no X display, ...
            self.hotkey_error = f"Hotkey {self.settings.hotkey!r} could not be registered: {e}"
            log.exception("hotkey registration failed")

    def _on_hotkey(self) -> None:
        # Called on pynput's hook thread: never block or raise here.
        try:
            log.info("hotkey pressed")
            self.controller.trigger("run")
        except Exception:
            log.exception("hotkey handler failed")

    def run(self) -> None:
        self._start_hotkey()

        def setup(icon):
            icon.visible = True
            if self.hotkey_error:
                self._notify(self.hotkey_error, "AutoDFU: hotkey")
            else:
                self._notify(f"Press {self.settings.hotkey} to build and flash.", "AutoDFU is running")
        self.icon.run(setup=setup)


def run_tray(project: Path | None, hotkey: str | None, settings_file: Path | None) -> int:
    settings_file = settings_file or default_settings_path()
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=settings_file.parent / "tray.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(threadName)s %(levelname)s %(message)s")
    log.info("start (python %s, %s)", sys.version.split()[0], sys.executable)
    settings = TraySettings.load(settings_file)
    if project is not None:
        settings.add_project(project)
    if hotkey:
        settings.hotkey = hotkey
    settings.save(settings_file)
    try:
        app = TrayApp(settings, settings_file)
    except ImportError as e:
        raise ConfigError(f"the tray app needs extra packages: pipx inject autodfu pystray pynput Pillow ({e})") from e
    app.run()
    return 0


def main() -> int:
    """Entry point for the windowless `autodfu-tray` launcher."""
    from .cli import main as cli_main
    return cli_main(["tray", *sys.argv[1:]])
