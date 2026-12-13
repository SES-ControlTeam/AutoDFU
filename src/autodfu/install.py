"""`autodfu setup`: connect an installed AutoDFU to STM32CubeIDE.

Install AutoDFU with pipx (same on Windows and Linux), then run `autodfu setup`:
  1. writes ~/.autodfu/command, so the CubeIDE plugin runs this autodfu by itself
  2. builds and installs the CubeIDE plugin (CubeIDE must be closed)
  3. Linux: offers the udev rule for the STM32 DFU device and the dialout group (sudo)
  4. checks that make, the GNU Arm toolchain and STM32_Programmer_CLI are found

`autodfu setup --uninstall` undoes 1-3; `pipx uninstall autodfu` then removes AutoDFU itself.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from .errors import ConfigError
from .tools import IS_WINDOWS

UDEV_RULE = Path("/etc/udev/rules.d/49-stm32-dfu-autodfu.rules")
UDEV_LINE = 'SUBSYSTEMS=="usb", ATTRS{idVendor}=="0483", ATTRS{idProduct}=="df11", MODE="0666", TAG+="uaccess"\n'


def base_dir() -> Path:
    return Path.home() / ".autodfu"


def command_file() -> Path:
    return base_dir() / "command"


def plugin_command(executable: str | None = None) -> list[str]:
    """The command the plugin should run: this environment's autodfu script, else `python -m autodfu`."""
    python = Path(executable or sys.executable)
    script = python.parent / ("autodfu.exe" if IS_WINDOWS else "autodfu")
    if script.is_file():
        return [str(script)]
    return [str(python), "-m", "autodfu"]


def write_command_file(args: list[str], path: Path | None = None) -> Path:
    """One argument per line; the plugin reads this file (AutoDfuJob.readCommandFile)."""
    path = path or command_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(a + "\n" for a in args), encoding="utf-8")
    return path


class Ui:
    def __init__(self, yes: bool):
        self.yes = yes

    def step(self, text: str) -> None:
        print(f"==> {text}", flush=True)

    def info(self, text: str) -> None:
        print(f"    {text}", flush=True)

    def ask(self, question: str) -> bool:
        if self.yes:
            self.info(f"{question} yes (-y)")
            return True
        if not sys.stdin or not sys.stdin.isatty():
            self.info(f"{question} no (not interactive; pass -y to answer yes)")
            return False
        return input(f"    {question} [y/N] ").strip().lower().startswith("y")


def wait_cubeide_closed(ui: Ui) -> None:
    from .plugin import cubeide_running

    while cubeide_running():
        if ui.yes or not (sys.stdin and sys.stdin.isatty()):
            raise ConfigError("close STM32CubeIDE and run `autodfu setup` again")
        input("    STM32CubeIDE is running. Close it, then press Enter (Ctrl+C to stop) ")


def _sudo(*cmd: str) -> bool:
    return subprocess.run(["sudo", *cmd]).returncode == 0


def linux_permissions(ui: Ui) -> None:
    rule_dirs = [Path("/etc/udev/rules.d"), Path("/lib/udev/rules.d"), Path("/usr/lib/udev/rules.d")]
    has_rule = False
    for d in rule_dirs:
        for f in d.glob("*.rules") if d.is_dir() else []:
            try:
                if "df11" in f.read_text(errors="ignore").lower():
                    has_rule = True
                    break
            except OSError:
                pass
    if has_rule:
        ui.info("a udev rule for the STM32 DFU device (0483:df11) is already installed")
    elif ui.ask("Install a udev rule so the STM32 DFU device works without root (sudo)?"):
        p = subprocess.run(["sudo", "tee", str(UDEV_RULE)], input=UDEV_LINE, text=True, stdout=subprocess.DEVNULL)
        if p.returncode == 0 and _sudo("udevadm", "control", "--reload-rules") and _sudo("udevadm", "trigger"):
            ui.info(f"installed {UDEV_RULE}; plug the board in again")
        else:
            ui.info("could not install the udev rule")
    else:
        ui.info("skipped: flashing over DFU may need root")

    user = os.environ.get("USER") or Path.home().name
    groups = subprocess.run(["id", "-nG"], capture_output=True, text=True).stdout.split()
    if "dialout" in groups:
        ui.info(f"{user} is in the dialout group (serial DFU request works)")
    elif ui.ask(f"Add {user} to the dialout group for serial ports such as /dev/ttyACM0 (sudo)?"):
        if _sudo("usermod", "-aG", "dialout", user):
            ui.info("added; log out and in again for it to take effect")


def setup(cubeide: str | None = None, yes: bool = False, plugin: bool = True) -> int:
    from .plugin import PluginBuilder, find_ide

    ui = Ui(yes)
    ui.step("Linking the CubeIDE plugin to this AutoDFU")
    cmd = plugin_command()
    ui.info(f"{write_command_file(cmd)} -> {' '.join(cmd)}")

    if plugin:
        ui.step("Installing the STM32CubeIDE plugin")
        ide = find_ide(cubeide)
        ui.info(f"STM32CubeIDE: {ide}")
        wait_cubeide_closed(ui)
        repo = PluginBuilder(ide, log=ui.info).install()
        ui.info(f"installed (p2 repository: {repo})")

    if not IS_WINDOWS:
        ui.step("Checking USB and serial port permissions")
        linux_permissions(ui)

    ui.step("Checking tools")
    from .cli import main as cli_main

    if cli_main(["doctor", str(Path.home())]) != 0:
        ui.info("Some tools are missing (see above). Install STM32CubeIDE / STM32CubeProgrammer.")

    ui.step("Done")
    ui.info("Start STM32CubeIDE, select a project and press F10 to build and flash.")
    ui.info("Put an autodfu.json in the project folder for board settings (see README).")
    return 0


def uninstall(cubeide: str | None = None, yes: bool = False) -> int:
    from .plugin import PluginBuilder, find_ide

    ui = Ui(yes)
    ui.step("Removing the STM32CubeIDE plugin")
    try:
        ide = find_ide(cubeide)
        wait_cubeide_closed(ui)
        ui.info("removed" if PluginBuilder(ide, log=ui.info).uninstall() else "the plugin was not installed")
    except ConfigError as e:
        ui.info(f"skipped: {e}")

    ui.step("Removing the link and build files")
    for p in (command_file(), base_dir() / "eclipse"):
        if not p.exists():
            continue
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink()
        ui.info(f"removed {p}")

    if not IS_WINDOWS and UDEV_RULE.exists() and ui.ask(f"Remove {UDEV_RULE} (sudo)?"):
        _sudo("rm", "-f", str(UDEV_RULE))
        _sudo("udevadm", "control", "--reload-rules")

    ui.step("Done")
    ui.info("Remove AutoDFU itself with: pipx uninstall autodfu")
    return 0
