"""Locating a CubeIDE project and its build output."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from .config import Config
from .errors import ConfigError


def find_project_root(start: Path) -> Path:
    """Walk up from start to the folder holding the Eclipse .project file."""
    start = start.resolve()
    for d in [start, *start.parents]:
        if (d / ".project").is_file():
            return d
    raise ConfigError(f"no STM32CubeIDE project (.project) found at or above {start}")


def project_name(root: Path) -> str:
    try:
        name = ET.parse(root / ".project").getroot().findtext("name")
    except ET.ParseError as e:
        raise ConfigError(f"cannot read {root / '.project'}: {e}") from e
    if not name:
        raise ConfigError(f"{root / '.project'} has no <name>")
    return name.strip()


def build_dir(root: Path, cfg: Config) -> Path:
    return root / cfg.build_config


def artifact_path(root: Path, cfg: Config) -> Path:
    if cfg.artifact:
        p = Path(cfg.artifact)
        return p if p.is_absolute() else root / p
    return build_dir(root, cfg) / f"{project_name(root)}.elf"


def state_dir(root: Path) -> Path:
    d = root / ".autodfu"
    d.mkdir(exist_ok=True)
    return d
