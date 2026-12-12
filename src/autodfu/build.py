"""Building with the makefiles STM32CubeIDE generates (works while the IDE is open)."""

from __future__ import annotations

import os
from pathlib import Path

from . import project
from .config import Config
from .errors import BuildError
from .runner import Log, Runner, run
from .tools import Tools, require


def make_command(tools: Tools, jobs: int) -> list[str]:
    jobs = jobs or os.cpu_count() or 1
    return [str(tools.make), f"-j{jobs}", "all"]


def build(root: Path, cfg: Config, tools: Tools, log: Log, runner: Runner = run) -> Path:
    require(tools, "make", "toolchain_bin")
    bdir = project.build_dir(root, cfg)
    if not (bdir / "makefile").is_file():
        raise BuildError(
            f"{bdir / 'makefile'} not found. Build the '{cfg.build_config}' configuration "
            "once in STM32CubeIDE so it generates the makefiles.")
    rc, _ = runner(make_command(tools, cfg.jobs), cwd=bdir, env=tools.build_env(), log=log)
    if rc != 0:
        raise BuildError(f"build failed (make exit code {rc})")
    artifact = project.artifact_path(root, cfg)
    if not artifact.is_file():
        raise BuildError(f"build succeeded but {artifact} was not produced")
    return artifact
