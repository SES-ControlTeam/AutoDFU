"""Build the AutoDFU Eclipse plugin with the Java runtime and ECJ compiler bundled in STM32CubeIDE.

    python eclipse-plugin/build.py [--cubeide DIR] [--install | --uninstall]

No JDK is needed. The result is a p2 repository (update site) in eclipse-plugin/build/repository:
  - --install installs it into CubeIDE with the p2 director (close CubeIDE first), or
  - in CubeIDE: Help > Install New Software > Add > Local... > that folder.
(CubeIDE does not scan dropins/, so a plain jar there is not loaded.)
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from autodfu.tools import cubeide_candidates  # noqa: E402

# Bundles the sources compile against (matched by symbolic name).
CLASSPATH_BUNDLES = {
    "org.eclipse.ui.workbench", "org.eclipse.ui.ide", "org.eclipse.ui.console", "org.eclipse.jface",
    "org.eclipse.jface.text", "org.eclipse.text", "org.eclipse.core.commands", "org.eclipse.core.runtime",
    "org.eclipse.core.resources", "org.eclipse.core.jobs", "org.eclipse.core.expressions",
    "org.eclipse.equinox.common", "org.eclipse.equinox.preferences", "org.eclipse.equinox.registry",
    "org.eclipse.osgi", "org.eclipse.cdt.core", "org.eclipse.ui.workbench.texteditor",
}


# "0.1.0.qualifier" in MANIFEST.MF / feature.xml becomes e.g. "0.1.0.v202612121650", so every
# build is newer than the installed one and p2 actually updates it.
QUALIFIER = datetime.now().strftime("v%Y%m%d%H%M%S")


def stamped(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace(".qualifier", "." + QUALIFIER)


def manifest_version() -> str:
    return re.search(r"^Bundle-Version:\s*(\S+)", stamped(HERE / "META-INF" / "MANIFEST.MF"), re.M).group(1)


def find_ide(arg: str | None) -> Path:
    if arg:
        return Path(arg)
    ides = cubeide_candidates()
    if not ides:
        sys.exit("STM32CubeIDE not found; pass --cubeide <folder containing plugins>")
    return ides[0]


def find_java(ide: Path) -> Path:
    exe = "java.exe" if sys.platform == "win32" else "java"
    for jre in sorted((ide / "plugins").glob("com.st.stm32cube.ide.jre.*"), reverse=True):
        java = jre / "jre" / "bin" / exe
        if java.is_file():
            return java
    found = shutil.which("java")
    if not found:
        sys.exit("no Java runtime found in CubeIDE or on PATH")
    return Path(found)


MIN_JAVA = 17  # the plugin is compiled with --release 17 (Bundle-RequiredExecutionEnvironment: JavaSE-17)


def java_major(java: Path) -> int:
    out = subprocess.run([str(java), "-version"], capture_output=True, text=True)
    m = re.search(r'version "(\d+)(?:\.(\d+))?', out.stderr + out.stdout)
    if not m:
        return 0
    major = int(m.group(1))
    return int(m.group(2) or 0) if major == 1 else major  # "1.8.0" -> 8


def classpath(ide: Path) -> list[Path]:
    entries = []
    for p in (ide / "plugins").iterdir():
        name = p.name.removesuffix(".jar").split("_")[0]
        if name in CLASSPATH_BUNDLES or name.startswith("org.eclipse.swt."):
            entries.append(p)
    return entries


def build(ide: Path) -> Path:
    java = find_java(ide)
    if java_major(java) < MIN_JAVA:
        sys.exit(f"{java} is Java {java_major(java)}; the AutoDFU plugin needs Java {MIN_JAVA} or newer "
                 "(AutoDFU is tested with STM32CubeIDE 1.19.0)")
    ecj = sorted((ide / "plugins").glob("org.eclipse.jdt.core.compiler.batch_*.jar"))
    if not ecj:
        sys.exit("the ECJ compiler (org.eclipse.jdt.core.compiler.batch) is not in this STM32CubeIDE; "
                 "AutoDFU is tested with STM32CubeIDE 1.19.0")
    out = HERE / "build"
    classes = out / "classes"
    shutil.rmtree(classes, ignore_errors=True)
    classes.mkdir(parents=True)

    sources = [str(p) for p in (HERE / "src").rglob("*.java")]
    import os
    cmd = [str(java), "-cp", str(ecj[-1]), "org.eclipse.jdt.internal.compiler.batch.Main",
           "--release", "17", "-encoding", "UTF-8", "-warn:-unused",
           "-cp", os.pathsep.join(str(p) for p in classpath(ide)), "-d", str(classes), *sources]
    print("compiling", len(sources), "files")
    rc = subprocess.run(cmd).returncode
    if rc != 0:
        sys.exit(f"compile failed ({rc})")

    jar = out / f"autodfu.eclipse_{manifest_version()}.jar"
    with zipfile.ZipFile(jar, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("META-INF/MANIFEST.MF", stamped(HERE / "META-INF" / "MANIFEST.MF"))
        z.write(HERE / "plugin.xml", "plugin.xml")
        z.write(HERE.parent / "LICENSE", "LICENSE")
        for f in (HERE / "icons").iterdir():
            z.write(f, f"icons/{f.name}")
        for f in classes.rglob("*.class"):
            z.write(f, f.relative_to(classes).as_posix())
    print("built", jar)
    return jar


FEATURE_IU = "autodfu.eclipse.feature.feature.group"


def headless(ide: Path, *args: str, check: bool = True) -> int:
    """Run an Eclipse application with CubeIDE's console launcher."""
    exe = ide / ("stm32cubeidec.exe" if sys.platform == "win32" else "stm32cubeide")
    cmd = [str(exe), "--launcher.suppressErrors", "-nosplash", "-consoleLog", *args]
    rc = subprocess.run(cmd).returncode
    if rc != 0 and check:
        sys.exit(f"{args[1]} failed ({rc})")
    return rc


def publish(ide: Path, jar: Path) -> Path:
    """Wrap the jar in a feature and publish both as a p2 repository."""
    out = HERE / "build"
    source = out / "site-source"
    shutil.rmtree(source, ignore_errors=True)
    (source / "plugins").mkdir(parents=True)
    (source / "features").mkdir()
    shutil.copy2(jar, source / "plugins" / jar.name)
    feature_jar = source / "features" / f"autodfu.eclipse.feature_{manifest_version()}.jar"
    with zipfile.ZipFile(feature_jar, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("feature.xml", stamped(HERE / "feature.xml"))

    repo = out / "repository"
    shutil.rmtree(repo, ignore_errors=True)
    uri = repo.as_uri()
    headless(ide, "-application", "org.eclipse.equinox.p2.publisher.FeaturesAndBundlesPublisher",
             "-metadataRepository", uri, "-artifactRepository", uri, "-source", str(source),
             "-publishArtifacts", "-compress")
    headless(ide, "-application", "org.eclipse.equinox.p2.publisher.CategoryPublisher",
             "-metadataRepository", uri, "-categoryDefinition", (HERE / "category.xml").as_uri(),
             "-categoryQualifier", "autodfu", "-compress")
    print("p2 repository", repo)
    return repo


def director(ide: Path, *args: str, check: bool = True) -> int:
    return headless(ide, "-application", "org.eclipse.equinox.p2.director", *args, check=check)


def cubeide_running() -> bool:
    if sys.platform == "win32":
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq stm32cubeide.exe"], capture_output=True, text=True)
        return "stm32cubeide.exe" in out.stdout.lower()
    return subprocess.run(["pgrep", "-x", "stm32cubeide"], capture_output=True).returncode == 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cubeide", help="STM32CubeIDE folder (the one containing plugins/)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--install", action="store_true", help="install (or update) the plugin in CubeIDE")
    g.add_argument("--uninstall", action="store_true", help="remove the plugin from CubeIDE")
    args = ap.parse_args()
    ide = find_ide(args.cubeide)
    if (args.install or args.uninstall) and cubeide_running():
        sys.exit("close STM32CubeIDE first")
    if args.uninstall:
        director(ide, "-uninstallIU", FEATURE_IU)
        print("uninstalled - restart STM32CubeIDE")
        return
    repo = publish(ide, build(ide))
    if args.install:
        # Remove an older build first (fails harmlessly when none is installed).
        director(ide, "-uninstallIU", FEATURE_IU, check=False)
        director(ide, "-repository", repo.as_uri(), "-installIU", FEATURE_IU)
        print("installed - start STM32CubeIDE to load it")


if __name__ == "__main__":
    main()
