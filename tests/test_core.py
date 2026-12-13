import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from autodfu import build, cli, dfu, project  # noqa: E402
from autodfu.config import Config, DfuConfig, ToolsConfig, load_config, write_default_config  # noqa: E402
from autodfu.errors import (AlreadyRunningError, BuildError, ConfigError,  # noqa: E402
                            DeviceNotFoundError, FlashError)
from autodfu.lock import RunLock  # noqa: E402
from autodfu.tools import EXE, GCC, MAKE, PROGRAMMER, Tools, find_tools  # noqa: E402

LIST_OUTPUT = """
      -------------------------------------------------------------------
                        STM32CubeProgrammer v2.17.0
      -------------------------------------------------------------------

=====  DFU Interface   =====

Total number of available STM32 device in DFU mode: 2

  Device Index           : USB1
  USB Bus Number         : 001
  Product ID             : DFU in FS Mode
  Device Index           : USB2
"""


def make_project(tmp: Path, name: str = "Blinky") -> Path:
    (tmp / ".project").write_text(
        f"<?xml version='1.0'?><projectDescription><name>{name}</name></projectDescription>",
        encoding="utf-8")
    return tmp


def touch(p: Path) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("", encoding="utf-8")
    return p


class FakeRunner:
    def __init__(self, rc=0, output=""):
        self.rc, self.output, self.calls = rc, output, []

    def __call__(self, cmd, *, cwd=None, env=None, log):
        self.calls.append({"cmd": list(cmd), "cwd": cwd, "env": env})
        for line in self.output.splitlines():
            log(line)
        return self.rc, self.output


class TmpCase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()


class ConfigTests(TmpCase):
    def test_defaults_when_missing(self):
        cfg = load_config(self.tmp)
        self.assertEqual(cfg.build_config, "Debug")
        self.assertEqual(cfg.dfu.port, "auto")

    def test_partial_override(self):
        (self.tmp / "autodfu.json").write_text(json.dumps(
            {"build_config": "Release", "dfu": {"go": False}}), encoding="utf-8")
        cfg = load_config(self.tmp)
        self.assertEqual(cfg.build_config, "Release")
        self.assertFalse(cfg.dfu.go)
        self.assertTrue(cfg.dfu.verify)

    def test_unknown_key_rejected(self):
        (self.tmp / "autodfu.json").write_text(json.dumps({"dfu": {"prot": "USB1"}}), encoding="utf-8")
        with self.assertRaisesRegex(ConfigError, "prot"):
            load_config(self.tmp)

    def test_write_default_roundtrip_and_no_overwrite(self):
        write_default_config(self.tmp)
        self.assertEqual(load_config(self.tmp), Config())
        with self.assertRaises(ConfigError):
            write_default_config(self.tmp)


class ProjectTests(TmpCase):
    def test_find_root_from_subfolder_and_name(self):
        root = make_project(self.tmp)
        sub = root / "Core" / "Src"
        sub.mkdir(parents=True)
        self.assertEqual(project.find_project_root(sub), root.resolve())
        self.assertEqual(project.project_name(root), "Blinky")
        self.assertEqual(project.artifact_path(root, Config()), root / "Debug" / "Blinky.elf")

    def test_no_project(self):
        with self.assertRaises(ConfigError):
            project.find_project_root(self.tmp)


class ToolDiscoveryTests(TmpCase):
    def test_newest_cubeide_plugins_are_used(self):
        ide = self.tmp / "STM32CubeIDE"
        p = ide / "plugins"
        touch(p / "com.st.stm32cube.ide.mcu.externaltools.make.win32_2.1.0.202301" / "tools/bin" / MAKE)
        touch(p / "com.st.stm32cube.ide.mcu.externaltools.make.win32_2.2.0.202405" / "tools/bin" / MAKE)
        touch(p / "com.st.stm32cube.ide.mcu.externaltools.gnu-tools-for-stm32.12.3.rel1.win32_1.0.0" / "tools/bin" / GCC)
        touch(p / "com.st.stm32cube.ide.mcu.externaltools.cubeprogrammer.win32_2.1.0" / "tools/bin" / PROGRAMMER)
        t = find_tools(ToolsConfig(cubeide_dir=str(ide)))
        self.assertIn("2.2.0", str(t.make))
        self.assertTrue(t.toolchain_bin.name == "bin" and (t.toolchain_bin / GCC).is_file())
        self.assertIsNotNone(t.programmer_cli)

    def test_build_env_puts_toolchain_first(self):
        t = Tools(make=self.tmp / "m" / MAKE, toolchain_bin=self.tmp / "gcc")
        path = t.build_env({"PATH": "orig"})["PATH"].split(__import__("os").pathsep)
        self.assertEqual(path, [str(self.tmp / "gcc"), str(self.tmp / "m"), "orig"])


class BuildTests(TmpCase):
    def setUp(self):
        super().setUp()
        self.root = make_project(self.tmp)
        self.tools = Tools(make=Path("make" + EXE), toolchain_bin=self.tmp)

    def test_missing_makefile(self):
        with self.assertRaisesRegex(BuildError, "makefile"):
            build.build(self.root, Config(), self.tools, log=lambda _: None, runner=FakeRunner())

    def test_success_returns_elf(self):
        touch(self.root / "Debug" / "makefile")
        touch(self.root / "Debug" / "Blinky.elf")
        r = FakeRunner()
        cfg = Config(jobs=4)
        out = build.build(self.root, cfg, self.tools, log=lambda _: None, runner=r)
        self.assertEqual(out, self.root / "Debug" / "Blinky.elf")
        self.assertEqual(r.calls[0]["cmd"][1:], ["-j4", "all"])
        self.assertEqual(r.calls[0]["cwd"], self.root / "Debug")

    def test_make_failure(self):
        touch(self.root / "Debug" / "makefile")
        with self.assertRaisesRegex(BuildError, "exit code 2"):
            build.build(self.root, Config(), self.tools, log=lambda _: None, runner=FakeRunner(rc=2))


class DfuTests(TmpCase):
    def test_parse_list(self):
        self.assertEqual(dfu.parse_device_list(LIST_OUTPUT), ["USB1", "USB2"])
        self.assertEqual(dfu.parse_device_list("Total number of available STM32 device in DFU mode: 0"), [])

    def _clock(self):
        t = {"now": 0.0}
        return t, (lambda: t["now"]), (lambda s: t.__setitem__("now", t["now"] + s))

    def test_wait_auto_after_board_appears(self):
        t, clock, sleep = self._clock()
        answers = iter([[], [], ["USB1"]])
        msgs = []
        port = dfu.wait_for_device("auto", 10, 0.5, msgs.append, lambda: next(answers), sleep, clock)
        self.assertEqual(port, "USB1")
        self.assertEqual(len(msgs), 1)  # the "hold BOOT0" hint is shown once

    def test_wait_specific_port(self):
        _, clock, sleep = self._clock()
        self.assertEqual(dfu.wait_for_device("usb2", 1, 0.5, print, lambda: ["USB1", "USB2"], sleep, clock), "usb2")

    def test_wait_requests_entry_once_when_absent(self):
        _, clock, sleep = self._clock()
        answers = iter([[], ["USB1"]])
        requests = []
        port = dfu.wait_for_device("auto", 10, 0.5, lambda _: None, lambda: next(answers), sleep, clock,
                                   request_entry=lambda: requests.append(1))
        self.assertEqual((port, requests), ("USB1", [1]))

    def test_wait_resends_the_request_once_if_the_first_is_lost(self):
        t, clock, sleep = self._clock()
        requests = []

        def lister():
            return ["USB1"] if t["now"] >= 7 else []

        msgs = []
        port = dfu.wait_for_device("auto", 20, 0.5, msgs.append, lister, sleep, clock,
                                   request_entry=lambda: requests.append(t["now"]))
        self.assertEqual(port, "USB1")
        self.assertEqual(requests, [0.0, 5.0])
        self.assertTrue(any("again" in m for m in msgs))

    def test_wait_sends_at_most_two_requests(self):
        _, clock, sleep = self._clock()
        requests = []
        with self.assertRaises(DeviceNotFoundError):
            dfu.wait_for_device("auto", 20, 0.5, lambda _: None, lambda: [], sleep, clock,
                                request_entry=lambda: requests.append(1))
        self.assertEqual(len(requests), 2)

    def test_enter_command_starts_with_a_line_break(self):
        written = []

        class FakeSerial:
            def __init__(self, *a, **k):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def write(self, data):
                written.append(data)

            def flush(self):
                pass

        fake = type(sys)("serial")
        fake.Serial = FakeSerial
        fake.SerialException = OSError
        with mock.patch.dict(sys.modules, {"serial": fake}):
            dfu.send_enter_command("COM9", 115200, "DFU\r\n", lambda _: None)
        self.assertEqual(written, [b"\r\nDFU\r\n"])

    def test_wait_no_entry_request_when_already_present(self):
        _, clock, sleep = self._clock()
        requests = []
        dfu.wait_for_device("auto", 10, 0.5, lambda _: None, lambda: ["USB1"], sleep, clock,
                            request_entry=lambda: requests.append(1))
        self.assertEqual(requests, [])

    def test_wait_timeout(self):
        _, clock, sleep = self._clock()
        with self.assertRaises(DeviceNotFoundError):
            dfu.wait_for_device("auto", 2, 0.5, lambda _: None, lambda: [], sleep, clock)

    def test_flash_command_elf_and_bin(self):
        cfg = DfuConfig()
        cmd = dfu.flash_command(Path("cli"), Path("a.elf"), "USB1", cfg)
        self.assertEqual(cmd, ["cli", "-c", "port=USB1", "-d", "a.elf", "-v", "-s", "0x08000000"])
        cfg = DfuConfig(verify=False, go=False, load_address="0x08004000")
        cmd = dfu.flash_command(Path("cli"), Path("a.bin"), "USB1", cfg)
        self.assertEqual(cmd, ["cli", "-c", "port=USB1", "-d", "a.bin", "0x08004000"])

    def test_flash_error_text_fails_even_with_rc0(self):
        elf = touch(self.tmp / "a.elf")
        with self.assertRaises(FlashError):
            dfu.flash(Path("cli"), elf, "USB1", DfuConfig(), lambda _: None,
                      runner=FakeRunner(0, "Error: failed to download"))
        dfu.flash(Path("cli"), elf, "USB1", DfuConfig(), lambda _: None,
                  runner=FakeRunner(0, "File download complete"))


class LockTests(TmpCase):
    def test_second_lock_fails_then_releases(self):
        path = self.tmp / "lock"
        with RunLock(path):
            with self.assertRaises(AlreadyRunningError):
                with RunLock(path):
                    pass
        with RunLock(path):
            pass


class CliTests(TmpCase):
    def test_init_then_build_reports_missing_makefile(self):
        root = make_project(self.tmp)
        self.assertEqual(cli.main(["init", str(root)]), 0)
        cfg = json.loads((root / "autodfu.json").read_text(encoding="utf-8"))
        cfg["tools"].update(make=str(touch(self.tmp / "fake" / MAKE)), toolchain_bin=str(self.tmp))
        (root / "autodfu.json").write_text(json.dumps(cfg), encoding="utf-8")
        self.assertEqual(cli.main(["build", str(root)]), BuildError.exit_code)
        self.assertIn("makefile", (root / ".autodfu" / "last.log").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
