"""DFU device detection and flashing through STM32_Programmer_CLI."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Callable

from .config import DfuConfig
from .errors import DeviceNotFoundError, FlashError
from .runner import Log, Runner, run

_DEVICE_RE = re.compile(r"Device Index\s*:\s*(USB\d+)", re.IGNORECASE)
# Lines like "Error: ..." mean failure even if the exit code says otherwise.
_ERROR_RE = re.compile(r"^\s*Error\b", re.IGNORECASE | re.MULTILINE)


def parse_device_list(output: str) -> list[str]:
    return _DEVICE_RE.findall(output)


def list_devices(cli: Path, runner: Runner = run) -> list[str]:
    _, out = runner([str(cli), "-l", "usb"], log=lambda _line: None)
    return parse_device_list(out)


def send_enter_command(serial_port: str, baud: int, command: str, log: Log) -> None:
    """Ask the application firmware to jump into the DFU bootloader."""
    try:
        import serial  # pyserial
    except ImportError as e:
        raise DeviceNotFoundError("dfu.enter_serial needs pyserial: pip install pyserial") from e
    log(f"Sending DFU request {command.strip()!r} on {serial_port}")
    try:
        with serial.Serial(serial_port, baud, timeout=1, write_timeout=1) as s:
            # A line break first ends any partial line the firmware is holding (for example noise
            # received while the board was being plugged in); otherwise "DFU" is appended to it
            # and a line-based parser ignores the request.
            s.write(b"\r\n" + command.encode("ascii"))
            s.flush()
    except (serial.SerialException, OSError) as e:
        # Not fatal: the board may already be in DFU mode, or the user can still use BOOT0.
        log(f"Could not send the DFU request on {serial_port}: {e}")


def wait_for_device(
    port: str, timeout: float, interval: float, log: Log,
    lister: Callable[[], list[str]],
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    request_entry: Callable[[], None] | None = None,
    retry_after: float = 5.0,
) -> str:
    """Return the port to use once a matching DFU device is present.

    If no device is there at first and request_entry is given, it is called to ask the
    firmware to enter DFU mode, and once more if no device has appeared after retry_after
    seconds (the first request can be lost, e.g. right after the board was plugged in).
    """
    deadline = clock() + timeout
    announced = False
    requests_left = 2 if request_entry is not None else 0
    next_request = clock()
    requested = False
    while True:
        devices = lister()
        if port.lower() == "auto" and devices:
            return devices[0]
        if port.upper() in (d.upper() for d in devices):
            return port
        if requests_left and clock() >= next_request and clock() < deadline:
            if requested:
                log(f"No DFU device after {retry_after:g}s; sending the DFU request again")
            request_entry()
            requests_left -= 1
            next_request = clock() + retry_after
            requested = True
            continue
        if clock() >= deadline:
            raise DeviceNotFoundError(
                f"no DFU device{'' if port.lower() == 'auto' else ' ' + port} found within {timeout:g}s. "
                "Hold BOOT0 and press RESET to enter DFU mode.")
        if not announced:
            if requested:
                log(f"Waiting for the board to enter DFU mode (up to {timeout:g}s; "
                    "if it does not, hold BOOT0 and press RESET)...")
            else:
                log(f"Waiting for a DFU device (up to {timeout:g}s): hold BOOT0 and press RESET...")
            announced = True
        sleep(interval)


def flash_command(cli: Path, artifact: Path, port: str, cfg: DfuConfig) -> list[str]:
    cmd = [str(cli), "-c", f"port={port}", "-d", str(artifact)]
    if artifact.suffix.lower() == ".bin":
        cmd.append(cfg.load_address)
    if cfg.verify:
        cmd.append("-v")
    if cfg.go:
        cmd += ["-s", cfg.go_address]
    return cmd


def flash(cli: Path, artifact: Path, port: str, cfg: DfuConfig, log: Log, runner: Runner = run) -> None:
    if not artifact.is_file():
        raise FlashError(f"file to flash not found: {artifact}")
    rc, out = runner(flash_command(cli, artifact, port, cfg), log=log)
    if rc != 0 or _ERROR_RE.search(out):
        raise FlashError(f"flashing failed (STM32_Programmer_CLI exit code {rc})")
