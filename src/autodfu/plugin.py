"""Build and install the AutoDFU STM32CubeIDE plugin.

The plugin sources ship inside this package (eclipse_plugin/). They are compiled with the Java
runtime and ECJ compiler bundled in STM32CubeIDE, so no JDK is needed. The result is a p2
repository in ~/.autodfu/eclipse/repository, installed into CubeIDE with the p2 director
(CubeIDE does not scan dropins/, so a plain jar there is not loaded). The same folder can also be
added in CubeIDE with Help > Install New Software > Add > Local...

Used by `autodfu setup`; `python -m autodfu.plugin [--install | --uninstall]` works too.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from .errors import ConfigError
from .tools import IS_WINDOWS, cubeide_candidates

SOURCE = Path(__file__).resolve().parent / "eclipse_plugin"
FEATURE_IU = "autodfu.eclipse.feature.feature.group"
MIN_JAVA = 17  # compiled with --release 17 (Bundle-RequiredExecutionEnvironment: JavaSE-17)

# Bundles the sources compile against (matched by symbolic name).
CLASSPATH_BUNDLES = {
    "org.eclipse.ui.workbench", "org.eclipse.ui.ide", "org.eclipse.ui.console", "org.eclipse.jface",
    "org.eclipse.jface.text", "org.eclipse.text", "org.eclipse.core.commands", "org.eclipse.core.runtime",
    "org.eclipse.core.resources", "org.eclipse.core.jobs", "org.eclipse.core.expressions",
    "org.eclipse.equinox.common", "org.eclipse.equinox.preferences", "org.eclipse.equinox.registry",
    "org.eclipse.osgi", "org.eclipse.cdt.core", "org.eclipse.ui.workbench.texteditor",
}

LICENSE_TEXT = """MIT License

Copyright (c) 2026 SES-ControlTeam

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def default_output() -> Path:
    return Path.home() / ".autodfu" / "eclipse"


class PluginBuilder:
    def __init__(self, ide: Path, out: Path | None = None, log=print):
        self.ide = ide
        self.out = out or default_output()
        self.log = log
        # "0.1.0.qualifier" becomes e.g. "0.1.0.v20261212165000", so every build is newer than the
        # installed one and p2 actually updates it.
        self.qualifier = datetime.now().strftime("v%Y%m%d%H%M%S")

    # ---------------------------------------------------------------- helpers
    def stamped(self, path: Path) -> str:
        return path.read_text(encoding="utf-8").replace(".qualifier", "." + self.qualifier)

    def version(self) -> str:
        return re.search(r"^Bundle-Version:\s*(\S+)", self.stamped(SOURCE / "META-INF" / "MANIFEST.MF"), re.M).group(1)

    def java(self) -> Path:
        exe = "java.exe" if IS_WINDOWS else "java"
        for jre in sorted((self.ide / "plugins").glob("com.st.stm32cube.ide.jre.*"), reverse=True):
            java = jre / "jre" / "bin" / exe
            if java.is_file():
                return java
        found = shutil.which("java")
        if not found:
            raise ConfigError(f"no Java runtime found in {self.ide} or on PATH")
        return Path(found)

    def classpath(self) -> list[Path]:
        entries = []
        for p in (self.ide / "plugins").iterdir():
            name = p.name.removesuffix(".jar").split("_")[0]
            if name in CLASSPATH_BUNDLES or name.startswith("org.eclipse.swt."):
                entries.append(p)
        return entries

    def run(self, cmd: list[str], what: str, check: bool = True) -> int:
        rc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace")
        if rc.returncode != 0 and check:
            raise ConfigError(f"{what} failed ({rc.returncode}):\n{rc.stdout.strip()}")
        return rc.returncode

    def headless(self, *args: str, what: str, check: bool = True) -> int:
        """Run an Eclipse application with CubeIDE's console launcher."""
        exe = self.ide / ("stm32cubeidec.exe" if IS_WINDOWS else "stm32cubeide")
        if not exe.is_file():
            raise ConfigError(f"{exe} not found")
        return self.run([str(exe), "--launcher.suppressErrors", "-nosplash", "-consoleLog", *args], what, check)

    # ---------------------------------------------------------------- steps
    def compile(self) -> Path:
        java = self.java()
        major = java_major(java)
        if major < MIN_JAVA:
            raise ConfigError(f"{java} is Java {major}; the AutoDFU plugin needs Java {MIN_JAVA} or newer "
                              "(AutoDFU is tested with STM32CubeIDE 1.19.0)")
        ecj = sorted((self.ide / "plugins").glob("org.eclipse.jdt.core.compiler.batch_*.jar"))
        if not ecj:
            raise ConfigError("the ECJ compiler (org.eclipse.jdt.core.compiler.batch) is not in this "
                              "STM32CubeIDE; AutoDFU is tested with STM32CubeIDE 1.19.0")
        classes = self.out / "classes"
        shutil.rmtree(classes, ignore_errors=True)
        classes.mkdir(parents=True)
        sources = [str(p) for p in (SOURCE / "src").rglob("*.java")]
        self.log(f"compiling {len(sources)} files with {java}")
        self.run([str(java), "-cp", str(ecj[-1]), "org.eclipse.jdt.internal.compiler.batch.Main",
                  "--release", "17", "-encoding", "UTF-8", "-warn:-unused",
                  "-cp", os.pathsep.join(str(p) for p in self.classpath()), "-d", str(classes), *sources],
                 "compiling the plugin")

        jar = self.out / f"autodfu.eclipse_{self.version()}.jar"
        with zipfile.ZipFile(jar, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("META-INF/MANIFEST.MF", self.stamped(SOURCE / "META-INF" / "MANIFEST.MF"))
            z.write(SOURCE / "plugin.xml", "plugin.xml")
            z.writestr("LICENSE", LICENSE_TEXT)
            for f in (SOURCE / "icons").iterdir():
                z.write(f, f"icons/{f.name}")
            for f in classes.rglob("*.class"):
                z.write(f, f.relative_to(classes).as_posix())
        shutil.rmtree(classes, ignore_errors=True)
        return jar

    def publish(self, jar: Path) -> Path:
        """Wrap the jar in a feature and publish both as a p2 repository."""
        source = self.out / "site-source"
        shutil.rmtree(source, ignore_errors=True)
        (source / "plugins").mkdir(parents=True)
        (source / "features").mkdir()
        shutil.move(str(jar), source / "plugins" / jar.name)
        with zipfile.ZipFile(source / "features" / f"autodfu.eclipse.feature_{self.version()}.jar", "w",
                             zipfile.ZIP_DEFLATED) as z:
            z.writestr("feature.xml", self.stamped(SOURCE / "feature.xml"))
        repo = self.out / "repository"
        shutil.rmtree(repo, ignore_errors=True)
        uri = repo.as_uri()
        self.headless("-application", "org.eclipse.equinox.p2.publisher.FeaturesAndBundlesPublisher",
                      "-metadataRepository", uri, "-artifactRepository", uri, "-source", str(source),
                      "-publishArtifacts", "-compress", what="publishing the plugin")
        self.headless("-application", "org.eclipse.equinox.p2.publisher.CategoryPublisher",
                      "-metadataRepository", uri, "-categoryDefinition", (SOURCE / "category.xml").as_uri(),
                      "-categoryQualifier", "autodfu", "-compress", what="publishing the plugin category")
        shutil.rmtree(source, ignore_errors=True)
        return repo

    def build(self) -> Path:
        self.out.mkdir(parents=True, exist_ok=True)
        return self.publish(self.compile())

    def director(self, *args: str, what: str, check: bool = True) -> int:
        return self.headless("-application", "org.eclipse.equinox.p2.director", *args, what=what, check=check)

    def install(self) -> Path:
        repo = self.build()
        # Remove an older build first (fails harmlessly when none is installed).
        self.director("-uninstallIU", FEATURE_IU, what="removing the old plugin", check=False)
        self.director("-repository", repo.as_uri(), "-installIU", FEATURE_IU, what="installing the plugin")
        return repo

    def uninstall(self) -> bool:
        return self.director("-uninstallIU", FEATURE_IU, what="removing the plugin", check=False) == 0


def java_major(java: Path) -> int:
    out = subprocess.run([str(java), "-version"], capture_output=True, text=True)
    m = re.search(r'version "(\d+)(?:\.(\d+))?', out.stderr + out.stdout)
    if not m:
        return 0
    major = int(m.group(1))
    return int(m.group(2) or 0) if major == 1 else major  # "1.8.0" -> 8


def find_ide(arg: str | Path | None) -> Path:
    if arg:
        ide = Path(arg)
        if not (ide / "plugins").is_dir():
            raise ConfigError(f"{ide} is not an STM32CubeIDE folder (it has no plugins folder)")
        return ide
    ides = cubeide_candidates()
    if not ides:
        raise ConfigError("STM32CubeIDE was not found; pass --cubeide <the folder that contains 'plugins'>")
    return ides[0]


def cubeide_running() -> bool:
    if IS_WINDOWS:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq stm32cubeide.exe"], capture_output=True, text=True)
        return "stm32cubeide.exe" in out.stdout.lower()
    return subprocess.run(["pgrep", "-x", "stm32cubeide"], capture_output=True).returncode == 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m autodfu.plugin", description="Build the AutoDFU CubeIDE plugin.")
    ap.add_argument("--cubeide", help="STM32CubeIDE folder (the one containing plugins/)")
    ap.add_argument("--out", type=Path, help=f"output folder (default: {default_output()})")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--install", action="store_true", help="install (or update) the plugin in CubeIDE")
    g.add_argument("--uninstall", action="store_true", help="remove the plugin from CubeIDE")
    args = ap.parse_args(argv)
    try:
        b = PluginBuilder(find_ide(args.cubeide), args.out)
        if (args.install or args.uninstall) and cubeide_running():
            raise ConfigError("close STM32CubeIDE first")
        if args.uninstall:
            print("removed" if b.uninstall() else "the plugin was not installed")
        elif args.install:
            print("installed from", b.install())
        else:
            print("p2 repository", b.build())
        return 0
    except ConfigError as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return e.exit_code


if __name__ == "__main__":
    sys.exit(main())
