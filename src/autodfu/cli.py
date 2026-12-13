"""Command line: autodfu run | build | flash | list | doctor | init.

Exit codes: 0 ok, 1 build failed, 2 no device / flashing failed,
3 config or tool problem, 4 already running.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from . import __version__, build, dfu, project
from .config import load_config, write_default_config
from .errors import AutoDfuError
from .lock import RunLock
from .tools import IS_WINDOWS, find_tools, require


class Logger:
    """Prints to the console and keeps .autodfu/last.log for the last run."""

    def __init__(self, logfile: Path | None):
        self._f = logfile.open("w", encoding="utf-8") if logfile else None

    def __call__(self, line: str) -> None:
        print(line, flush=True)
        if self._f:
            self._f.write(line + "\n")
            self._f.flush()

    def step(self, text: str) -> None:
        self(f"==> {text}")

    def close(self) -> None:
        if self._f:
            self._f.close()


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="autodfu", description="Build an STM32CubeIDE project and flash it over USB DFU.")
    p.add_argument("--version", action="version", version=f"autodfu {__version__}")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("project", nargs="?", default=".", help="project folder (or any folder inside it)")
    common.add_argument("--config", type=Path, help="config file (default: <project>/autodfu.json)")
    common.add_argument("-b", "--build-config", help="build configuration, e.g. Debug or Release")

    flash_opts = argparse.ArgumentParser(add_help=False)
    flash_opts.add_argument("--port", help='DFU port, e.g. USB1, or "auto"')
    flash_opts.add_argument("--timeout", type=float, help="seconds to wait for a DFU device")
    flash_opts.add_argument("--no-go", action="store_true", help="do not start the application after flashing")
    flash_opts.add_argument("--no-verify", action="store_true")

    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("run", parents=[common, flash_opts], help="build, then flash (the one-key action)")
    sub.add_parser("build", parents=[common], help="build only")
    sub.add_parser("flash", parents=[common, flash_opts], help="flash the existing build output only")
    sub.add_parser("list", parents=[common], help="list DFU devices")
    sub.add_parser("doctor", parents=[common], help="show the tools and paths AutoDFU will use")
    init = sub.add_parser("init", parents=[common], help="write a default autodfu.json")
    init.add_argument("--force", action="store_true")
    setup = sub.add_parser("setup", help="install the STM32CubeIDE plugin and link it to this autodfu")
    setup.add_argument("--cubeide", help="STM32CubeIDE folder (the one containing plugins/)")
    setup.add_argument("--uninstall", action="store_true", help="remove the plugin and the link")
    setup.add_argument("--no-plugin", action="store_true", help="only write the link, do not touch CubeIDE")
    setup.add_argument("-y", "--yes", action="store_true", help="answer yes to every question")
    tray = sub.add_parser("tray", help="tray icon + global hotkey (needs: pipx install autodfu[tray])")
    tray.add_argument("project", nargs="?", type=Path, help="add this project and make it active")
    tray.add_argument("--hotkey", help='e.g. "<ctrl>+<alt>+u" (saved in the tray settings)')
    tray.add_argument("--settings", type=Path, help="tray settings file (default: per-user config folder)")
    return p


def _apply_overrides(cfg, args) -> None:
    if args.build_config:
        cfg.build_config = args.build_config
    if getattr(args, "port", None):
        cfg.dfu.port = args.port
    if getattr(args, "timeout", None) is not None:
        cfg.dfu.wait_timeout = args.timeout
    if getattr(args, "no_go", False):
        cfg.dfu.go = False
    if getattr(args, "no_verify", False):
        cfg.dfu.verify = False


def _do_flash(root, cfg, tools, log, artifact: Path) -> None:
    require(tools, "programmer_cli")
    cli = tools.programmer_cli
    log.step("Looking for a DFU device")
    d = cfg.dfu
    request = None
    if d.enter_serial:
        request = lambda: dfu.send_enter_command(d.enter_serial, d.enter_baud, d.enter_command, log)  # noqa: E731
    port = dfu.wait_for_device(d.port, d.wait_timeout, d.poll_interval, log,
                               lister=lambda: dfu.list_devices(cli), request_entry=request)
    log.step(f"Flashing {artifact.name} via {port}")
    dfu.flash(cli, artifact, port, cfg.dfu, log)


def _doctor(root, cfg, tools, log) -> None:
    log(f"platform      : {sys.platform}")
    if root is not None:
        log(f"project       : {root} ({project.project_name(root)})")
        log(f"build config  : {cfg.build_config}")
        log(f"artifact      : {project.artifact_path(root, cfg)}")
    log(f"CubeIDE       : {tools.cubeide_dir or 'not found'}")
    log(f"make          : {tools.make or 'not found'}")
    log(f"toolchain     : {tools.toolchain_bin or 'not found'}")
    log(f"programmer    : {tools.programmer_cli or 'not found'}")
    if not IS_WINDOWS:
        log("note          : on Linux, DFU access without root needs the udev rules shipped with STM32CubeProgrammer")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    log = Logger(None)
    started = time.monotonic()
    try:
        if args.command == "tray":
            from .tray import run_tray
            return run_tray(args.project, args.hotkey, args.settings)

        if args.command == "setup":
            from . import install
            if args.uninstall:
                return install.uninstall(args.cubeide, args.yes)
            return install.setup(args.cubeide, args.yes, plugin=not args.no_plugin)

        if args.command == "doctor":
            try:
                root = project.find_project_root(Path(args.project))
            except AutoDfuError:
                root = None  # tool check only (used by `autodfu setup`)
            cfg = load_config(root, args.config) if root else load_config(Path("."), args.config)
            _apply_overrides(cfg, args)
            tools = find_tools(cfg.tools)
            _doctor(root, cfg, tools, log)
            missing = [n for n in ("make", "toolchain_bin", "programmer_cli") if getattr(tools, n) is None]
            return 3 if missing else 0

        root = project.find_project_root(Path(args.project))
        if args.command == "init":
            log(f"wrote {write_default_config(root, args.force)}")
            return 0

        cfg = load_config(root, args.config)
        _apply_overrides(cfg, args)
        tools = find_tools(cfg.tools)

        if args.command == "list":
            require(tools, "programmer_cli")
            devices = dfu.list_devices(tools.programmer_cli)
            log("\n".join(devices) if devices else "no DFU devices")
            return 0

        state = project.state_dir(root)
        with RunLock(state / "lock"):
            log = Logger(state / "last.log")
            log(f"AutoDFU {__version__}  {datetime.now():%Y-%m-%d %H:%M:%S}  {args.command}  {root}")
            if args.command in ("run", "build"):
                log.step(f"Building {cfg.build_config}")
                artifact = build.build(root, cfg, tools, log)
            else:
                artifact = project.artifact_path(root, cfg)
            if args.command in ("run", "flash"):
                _do_flash(root, cfg, tools, log, artifact)
            log(f"SUCCESS ({time.monotonic() - started:.1f}s)")
            return 0
    except AutoDfuError as e:
        log(f"FAILED: {e}")
        return e.exit_code
    except KeyboardInterrupt:
        log("CANCELLED")
        return 130
    finally:
        log.close()
