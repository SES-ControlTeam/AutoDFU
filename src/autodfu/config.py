"""Per-project settings, read from autodfu.json in the project root."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .errors import ConfigError

CONFIG_NAME = "autodfu.json"


@dataclass
class DfuConfig:
    port: str = "auto"            # "auto" = first DFU device found, or e.g. "USB1"
    wait_timeout: float = 30.0    # seconds to wait for the board to appear in DFU mode
    poll_interval: float = 0.5
    verify: bool = True
    go: bool = True               # start the application after flashing
    go_address: str = "0x08000000"
    load_address: str = "0x08000000"  # used only for .bin artifacts
    # Optional: ask the running firmware to enter DFU by sending a command on a
    # serial port (needs pyserial). None = enter DFU by hand (BOOT0 + RESET).
    enter_serial: str | None = None   # e.g. "COM5" or "/dev/ttyACM0"
    enter_baud: int = 115200
    enter_command: str = "DFU\r\n"


@dataclass
class ToolsConfig:
    cubeide_dir: str | None = None     # folder containing "plugins" (…/STM32CubeIDE)
    programmer_cli: str | None = None  # STM32_Programmer_CLI executable
    make: str | None = None
    toolchain_bin: str | None = None   # folder containing arm-none-eabi-gcc


@dataclass
class Config:
    build_config: str = "Debug"
    artifact: str | None = None   # default: <build_config>/<project name>.elf
    jobs: int = 0                 # 0 = number of CPUs
    dfu: DfuConfig = field(default_factory=DfuConfig)
    tools: ToolsConfig = field(default_factory=ToolsConfig)

    def to_dict(self) -> dict:
        return asdict(self)


def _fill(cls, data: dict, where: str):
    if not isinstance(data, dict):
        raise ConfigError(f"{where}: object expected")
    known = {f.name: f for f in fields(cls)}
    unknown = set(data) - set(known)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s): {', '.join(sorted(unknown))}")
    obj = cls()
    for key, value in data.items():
        current = getattr(obj, key)
        if isinstance(current, (DfuConfig, ToolsConfig)):
            value = _fill(type(current), value, f"{where}.{key}")
        setattr(obj, key, value)
    return obj


def config_from_dict(data: dict) -> Config:
    return _fill(Config, data, CONFIG_NAME)


def load_config(project_root: Path, path: Path | None = None) -> Config:
    """Load the config. A missing file (when no explicit path is given) means defaults."""
    explicit = path is not None
    path = path or project_root / CONFIG_NAME
    if not path.exists():
        if explicit:
            raise ConfigError(f"config file not found: {path}")
        return Config()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ConfigError(f"{path}: invalid JSON: {e}") from e
    return config_from_dict(data)


def write_default_config(project_root: Path, force: bool = False) -> Path:
    path = project_root / CONFIG_NAME
    if path.exists() and not force:
        raise ConfigError(f"{path} already exists (use --force to overwrite)")
    path.write_text(json.dumps(Config().to_dict(), indent=2) + "\n", encoding="utf-8")
    return path
