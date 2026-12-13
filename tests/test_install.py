import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from autodfu import install, plugin  # noqa: E402
from autodfu.errors import ConfigError  # noqa: E402


class PluginCommandTest(unittest.TestCase):
    def test_uses_the_script_next_to_python(self):
        with tempfile.TemporaryDirectory() as d:
            bindir = Path(d)
            script = bindir / ("autodfu.exe" if install.IS_WINDOWS else "autodfu")
            script.write_text("")
            python = bindir / "python"
            self.assertEqual(install.plugin_command(str(python)), [str(script)])

    def test_falls_back_to_python_dash_m(self):
        with tempfile.TemporaryDirectory() as d:
            python = Path(d) / "python"
            self.assertEqual(install.plugin_command(str(python)), [str(python), "-m", "autodfu"])

    def test_command_file_has_one_argument_per_line(self):
        with tempfile.TemporaryDirectory() as d:
            path = install.write_command_file(["C:/py/python.exe", "-m", "autodfu"], Path(d) / "sub" / "command")
            self.assertEqual(path.read_text(encoding="utf-8"), "C:/py/python.exe\n-m\nautodfu\n")


class UiTest(unittest.TestCase):
    def test_yes_answers_without_reading_stdin(self):
        with mock.patch("builtins.input", side_effect=AssertionError("asked")):
            self.assertTrue(install.Ui(yes=True).ask("ok?"))

    def test_not_interactive_means_no(self):
        with mock.patch.object(sys, "stdin", None):
            self.assertFalse(install.Ui(yes=False).ask("ok?"))


class PluginSourcesTest(unittest.TestCase):
    def test_sources_ship_with_the_package(self):
        for rel in ("plugin.xml", "feature.xml", "category.xml", "META-INF/MANIFEST.MF", "icons/autodfu.png"):
            self.assertTrue((plugin.SOURCE / rel).is_file(), rel)
        self.assertTrue(list((plugin.SOURCE / "src").rglob("*.java")))

    def test_qualifier_is_stamped(self):
        b = plugin.PluginBuilder(Path("."), Path("."))
        self.assertRegex(b.version(), r"^0\.1\.0\.v\d{14}$")

    def test_find_ide_rejects_a_folder_without_plugins(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ConfigError):
                plugin.find_ide(d)


if __name__ == "__main__":
    unittest.main()
