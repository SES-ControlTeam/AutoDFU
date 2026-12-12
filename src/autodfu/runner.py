"""Running external tools while streaming their output."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable, Mapping, Protocol, Sequence

Log = Callable[[str], None]


class Runner(Protocol):
    def __call__(self, cmd: Sequence[str], *, cwd: Path | None = None,
                 env: Mapping[str, str] | None = None, log: Log) -> tuple[int, str]: ...


def run(cmd: Sequence[str], *, cwd: Path | None = None,
        env: Mapping[str, str] | None = None, log: Log) -> tuple[int, str]:
    """Run cmd, send each output line to log, and return (exit code, full output)."""
    lines: list[str] = []
    with subprocess.Popen(
        [str(c) for c in cmd], cwd=cwd, env=dict(env) if env is not None else None,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        text=True, encoding="utf-8", errors="replace",
    ) as proc:
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.rstrip("\r\n")
            lines.append(line)
            log(line)
        rc = proc.wait()
    return rc, "\n".join(lines)
