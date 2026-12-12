import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from autodfu.errors import ConfigError  # noqa: E402
from autodfu.tray import Controller, Result, TraySettings  # noqa: E402


def make_project(folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".project").write_text(f"<projectDescription><name>{name}</name></projectDescription>",
                                     encoding="utf-8")
    return folder


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_roundtrip_and_add_project(self):
        a = make_project(self.tmp / "a", "A")
        b = make_project(self.tmp / "b", "B")
        s = TraySettings()
        s.add_project(a / "Core")          # a subfolder resolves to the project root
        s.add_project(b)
        s.add_project(a)                   # re-adding just selects it
        self.assertEqual(len(s.projects), 2)
        self.assertEqual(s.active_project(), a.resolve())
        path = self.tmp / "cfg" / "tray.json"
        s.save(path)
        self.assertEqual(TraySettings.load(path), s)

    def test_not_a_project(self):
        with self.assertRaises(ConfigError):
            TraySettings().add_project(self.tmp)

    def test_unknown_key(self):
        path = self.tmp / "tray.json"
        path.write_text('{"hotkye": "x"}', encoding="utf-8")
        with self.assertRaises(ConfigError):
            TraySettings.load(path)


class ControllerTests(unittest.TestCase):
    def make(self, spawn, projects=("C:/proj",)):
        states, results = [], []
        c = Controller(TraySettings(projects=list(projects)), states.append, results.append, spawn=spawn)
        return c, states, results

    def test_success_flow(self):
        calls = []

        def spawn(cmd):
            calls.append(cmd)
            return 0, ["==> Building Debug", "SUCCESS (1.4s)"]

        c, states, results = self.make(spawn)
        self.assertTrue(c.trigger("run"))
        c.wait(5)
        self.assertEqual(states, ["busy", "ok"])
        self.assertEqual(calls[0][-3:], ["autodfu", "run", str(Path("C:/proj"))])
        self.assertTrue(results[0].ok)

    def test_failure_summary_uses_failed_line(self):
        c, states, results = self.make(lambda cmd: (2, ["x", "FAILED: no DFU device found within 20s."]))
        c.trigger("flash")
        c.wait(5)
        self.assertEqual(states[-1], "fail")
        self.assertEqual(results[0].summary, "no DFU device found within 20s.")

    def test_second_trigger_ignored_while_busy(self):
        release = threading.Event()

        def spawn(cmd):
            release.wait(5)
            return 0, []

        c, states, results = self.make(spawn)
        self.assertTrue(c.trigger())
        self.assertFalse(c.trigger())
        release.set()
        c.wait(5)
        self.assertEqual(len(results), 1)
        self.assertTrue(c.trigger())     # free again afterwards
        c.wait(5)

    def test_no_project(self):
        c, states, results = self.make(lambda cmd: (0, []), projects=())
        self.assertFalse(c.trigger())
        self.assertEqual(states, ["fail"])
        self.assertIn("no project", results[0].summary)

    def test_summary_fallback(self):
        self.assertEqual(Result("run", None, 1, 0, ["make: *** error"]).summary, "Build failed")


if __name__ == "__main__":
    unittest.main()
