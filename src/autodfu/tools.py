"""Finding make, the GNU Arm toolchain and STM32_Programmer_CLI on Windows and Linux.

Order for each tool: autodfu.json > environment variable > well-known install
locations. make and the toolchain come from STM32CubeIDE's own plugins first, so
the build matches what the IDE does.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from .config import ToolsConfig
from .errors import ToolNotFoundError

IS_WINDOWS = sys.platform == "win32"
EXE = ".exe" if IS_WINDOWS else ""

PROGRAMMER = "STM32_Programmer_CLI" + EXE
GCC = "arm-none-eabi-gcc" + EXE
MAKE = "make" + EXE

PLUGIN_PROGRAMMER = "com.st.stm32cube.ide.mcu.externaltools.cubeprogrammer.*"
PLUGIN_MAKE = "com.st.stm32cube.ide.mcu.externaltools.make.*"
PLUGIN_GCC = "com.st.stm32cube.ide.mcu.externaltools.gnu-tools-for-stm32.*"


def _version_key(p: Path) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", str(p)))


def _newest(paths) -> list[Path]:
    return sorted(set(paths), key=_version_key, reverse=True)


def _home() -> Path:
    return Path.home()


def cubeide_candidates() -> list[Path]:
    """CubeIDE install folders (the one containing 'plugins'), newest first."""
    found: list[Path] = []
    env = os.environ.get("AUTODFU_CUBEIDE")
    if env:
        found.append(Path(env))
    if IS_WINDOWS:
        roots = [Path("C:/ST"), Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "STMicroelectronics"]
        patterns = ["STM32CubeIDE*/STM32CubeIDE", "STM32CubeIDE*"]
    else:
        roots = [Path("/opt/st"), _home() / "st", _home() / "STM32CubeIDE", Path("/usr/local/st")]
        patterns = ["stm32cubeide*", "STM32CubeIDE*"]
    globbed = [p for r in roots if r.is_dir() for pat in patterns for p in r.glob(pat)]
    found += _newest(globbed)
    return [p for p in found if (p / "plugins").is_dir()]


def _plugin_bin(ide: Path, pattern: str, exe: str) -> Path | None:
    for plugin in _newest((ide / "plugins").glob(pattern)):
        candidate = plugin / "tools" / "bin" / exe
        if candidate.is_file():
            return candidate
    return None


def _programmer_installs() -> list[Path]:
    if IS_WINDOWS:
        bases = [Path(os.environ.get("ProgramFiles", "C:/Program Files")),
                 Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"))]
        dirs = [b / "STMicroelectronics/STM32Cube/STM32CubeProgrammer/bin" for b in bases]
    else:
        dirs = [_home() / "STMicroelectronics/STM32Cube/STM32CubeProgrammer/bin",
                Path("/usr/local/STMicroelectronics/STM32Cube/STM32CubeProgrammer/bin"),
                Path("/opt/st/STM32CubeProgrammer/bin")]
    return [d / PROGRAMMER for d in dirs]


@dataclass
class Tools:
    programmer_cli: Path | None = None
    make: Path | None = None
    toolchain_bin: Path | None = None
    cubeide_dir: Path | None = None

    def build_env(self, base: dict[str, str] | None = None) -> dict[str, str]:
        """Environment for make: toolchain and make's folder (with busybox on Windows) first on PATH."""
        env = dict(os.environ if base is None else base)
        extra = [str(p) for p in (self.toolchain_bin, self.make.parent if self.make else None) if p]
        if extra:
            env["PATH"] = os.pathsep.join(extra + [env.get("PATH", "")])
        return env


def _explicit(value: str | None, env_name: str, what: str) -> Path | None:
    raw = value or os.environ.get(env_name)
    if not raw:
        return None
    p = Path(raw).expanduser()
    if not p.exists():
        raise ToolNotFoundError(f"{what} not found at {p} (set by config or {env_name})")
    return p


def find_tools(cfg: ToolsConfig) -> Tools:
    """Find whatever tools are available; missing ones stay None."""
    ides = [Path(cfg.cubeide_dir).expanduser()] if cfg.cubeide_dir else cubeide_candidates()
    ide = ides[0] if ides else None

    t = Tools(cubeide_dir=ide)

    t.programmer_cli = _explicit(cfg.programmer_cli, "AUTODFU_PROGRAMMER", "STM32_Programmer_CLI")
    if t.programmer_cli is None:
        standalone = next((p for p in _programmer_installs() if p.is_file()), None)
        on_path = shutil.which("STM32_Programmer_CLI")
        bundled = _plugin_bin(ide, PLUGIN_PROGRAMMER, PROGRAMMER) if ide else None
        t.programmer_cli = standalone or (Path(on_path) if on_path else None) or bundled

    t.make = _explicit(cfg.make, "AUTODFU_MAKE", "make")
    if t.make is None:
        bundled = _plugin_bin(ide, PLUGIN_MAKE, MAKE) if ide else None
        on_path = shutil.which("make")
        t.make = bundled or (Path(on_path) if on_path else None)

    t.toolchain_bin = _explicit(cfg.toolchain_bin, "AUTODFU_TOOLCHAIN", "toolchain folder")
    if t.toolchain_bin is None:
        gcc = _plugin_bin(ide, PLUGIN_GCC, GCC) if ide else None
        if gcc is None:
            on_path = shutil.which("arm-none-eabi-gcc")
            gcc = Path(on_path) if on_path else None
        t.toolchain_bin = gcc.parent if gcc else None
    return t


def require(tools: Tools, *names: str) -> None:
    hints = {
        "programmer_cli": "install STM32CubeProgrammer or STM32CubeIDE, or set tools.programmer_cli",
        "make": "install STM32CubeIDE, or set tools.make / tools.cubeide_dir",
        "toolchain_bin": "install STM32CubeIDE, or set tools.toolchain_bin / tools.cubeide_dir",
    }
    missing = [n for n in names if getattr(tools, n) is None]
    if missing:
        raise ToolNotFoundError("; ".join(f"{n} not found: {hints[n]}" for n in missing))
