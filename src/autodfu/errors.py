"""Exceptions. Each carries the process exit code the CLI returns for it."""


class AutoDfuError(Exception):
    exit_code = 3


class ConfigError(AutoDfuError):
    exit_code = 3


class ToolNotFoundError(AutoDfuError):
    exit_code = 3


class BuildError(AutoDfuError):
    exit_code = 1


class DeviceNotFoundError(AutoDfuError):
    exit_code = 2


class FlashError(AutoDfuError):
    exit_code = 2


class AlreadyRunningError(AutoDfuError):
    exit_code = 4
