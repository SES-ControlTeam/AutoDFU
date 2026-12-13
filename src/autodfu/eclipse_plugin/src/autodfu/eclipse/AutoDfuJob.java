package autodfu.eclipse;

import java.io.BufferedReader;
import java.io.File;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;

import org.eclipse.cdt.core.model.CoreModel;
import org.eclipse.cdt.core.settings.model.ICConfigurationDescription;
import org.eclipse.cdt.core.settings.model.ICProjectDescription;
import org.eclipse.core.resources.IMarker;
import org.eclipse.core.resources.IProject;
import org.eclipse.core.resources.IResource;
import org.eclipse.core.resources.IncrementalProjectBuilder;
import org.eclipse.core.runtime.CoreException;
import org.eclipse.core.runtime.IProgressMonitor;
import org.eclipse.core.runtime.IStatus;
import org.eclipse.core.runtime.Status;
import org.eclipse.core.runtime.jobs.Job;
import org.eclipse.jface.preference.IPreferenceStore;
import org.eclipse.swt.widgets.Display;
import org.eclipse.ui.console.ConsolePlugin;
import org.eclipse.ui.console.IConsole;
import org.eclipse.ui.console.IConsoleManager;
import org.eclipse.ui.console.MessageConsole;
import org.eclipse.ui.console.MessageConsoleStream;

/** Builds (optionally) and runs the AutoDFU CLI, streaming its output to the "AutoDFU" console. */
public class AutoDfuJob extends Job {

    private static final AtomicBoolean RUNNING = new AtomicBoolean();
    private static final String CDT_NATURE = "org.eclipse.cdt.core.cnature";

    private final IProject project;
    private final boolean buildFirst;

    public AutoDfuJob(IProject project, boolean buildFirst) {
        super("AutoDFU: " + (buildFirst ? "build and flash " : "flash ") + project.getName());
        this.project = project;
        this.buildFirst = buildFirst;
        setUser(false);
    }

    public static boolean isRunning() {
        return RUNNING.get();
    }

    @Override
    protected IStatus run(IProgressMonitor monitor) {
        if (!RUNNING.compareAndSet(false, true)) {
            return Status.CANCEL_STATUS;
        }
        IPreferenceStore prefs = Activator.getDefault().getPreferenceStore();
        MessageConsole console = console();
        if (prefs.getBoolean(Activator.PREF_SHOW_CONSOLE)) {
            ConsolePlugin.getDefault().getConsoleManager().showConsoleView(console);
        }
        console.clearConsole();
        long started = System.nanoTime();
        try (MessageConsoleStream out = console.newMessageStream()) {
            boolean ok = execute(out, prefs, monitor);
            double secs = (System.nanoTime() - started) / 1e9;
            out.println(String.format("AutoDFU %s in %.1fs", ok ? "finished" : "FAILED", secs));
            if (!ok) {
                ConsolePlugin.getDefault().getConsoleManager().showConsoleView(console);
                Display.getDefault().asyncExec(() -> Display.getDefault().beep());
            }
        } catch (IOException e) {
            return new Status(IStatus.ERROR, Activator.PLUGIN_ID, "AutoDFU console error", e);
        } finally {
            RUNNING.set(false);
        }
        return Status.OK_STATUS;
    }

    private boolean execute(MessageConsoleStream out, IPreferenceStore prefs, IProgressMonitor monitor) {
        String config = activeConfiguration(project);
        boolean cdt = hasNature(project, CDT_NATURE);
        boolean ideBuild = buildFirst && cdt && prefs.getBoolean(Activator.PREF_IDE_BUILD);

        if (ideBuild) {
            out.println("==> IDE build: " + project.getName() + (config != null ? " [" + config + "]" : ""));
            try {
                project.build(IncrementalProjectBuilder.INCREMENTAL_BUILD, monitor);
                if (project.findMaxProblemSeverity(IMarker.PROBLEM, true, IResource.DEPTH_INFINITE)
                        >= IMarker.SEVERITY_ERROR) {
                    out.println("FAILED: build has errors (see the Problems view and the CDT Build Console)");
                    return false;
                }
            } catch (CoreException e) {
                out.println("FAILED: build failed: " + e.getMessage());
                return false;
            }
            if (monitor.isCanceled()) {
                out.println("CANCELLED");
                return false;
            }
        }

        List<String> cmd = new ArrayList<>(autodfuCommand(prefs, out));
        if (cmd.isEmpty()) {
            return false;
        }
        cmd.add(ideBuild || !buildFirst ? "flash" : "run");
        cmd.add(project.getLocation().toOSString());
        if (config != null) {
            cmd.add("-b");
            cmd.add(config);
        }
        out.println("==> " + String.join(" ", cmd));

        ProcessBuilder pb = new ProcessBuilder(cmd).redirectErrorStream(true);
        pb.directory(project.getLocation().toFile());
        pb.environment().put("PYTHONIOENCODING", "utf-8");
        try {
            Process proc = pb.start();
            proc.getOutputStream().close();
            try (BufferedReader r = new BufferedReader(
                    new InputStreamReader(proc.getInputStream(), StandardCharsets.UTF_8))) {
                String line;
                while ((line = r.readLine()) != null) {
                    out.println(line);
                    if (monitor.isCanceled()) {
                        proc.destroy();
                    }
                }
            }
            return proc.waitFor() == 0;
        } catch (IOException e) {
            out.println("FAILED: could not start " + cmd.get(0) + ": " + e.getMessage());
            out.println("Set the autodfu command in Window > Preferences > AutoDFU.");
            return false;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return false;
        }
    }

    /**
     * The command that runs autodfu, in this order: the preference, the file `autodfu setup` writes
     * (~/.autodfu/command, one argument per line), then autodfu on PATH / in the usual Python script folders.
     */
    static List<String> autodfuCommand(IPreferenceStore prefs, MessageConsoleStream out) {
        String configured = prefs.getString(Activator.PREF_COMMAND).trim();
        if (!configured.isEmpty()) {
            return splitCommand(configured);
        }
        String home = System.getProperty("user.home");
        List<String> installed = readCommandFile(new File(home, ".autodfu" + File.separator + "command"), out);
        if (!installed.isEmpty()) {
            return installed;
        }
        boolean windows = System.getProperty("os.name", "").toLowerCase().contains("win");
        String exe = windows ? "autodfu.exe" : "autodfu";
        List<File> dirs = new ArrayList<>();
        String path = System.getenv("PATH");
        if (path != null) {
            for (String p : path.split(File.pathSeparator)) {
                if (!p.isBlank()) {
                    dirs.add(new File(p));
                }
            }
        }
        if (windows) {
            String local = System.getenv("LOCALAPPDATA");
            File pyRoot = new File(local != null ? local : home + "\\AppData\\Local", "Programs\\Python");
            File[] versions = pyRoot.listFiles(File::isDirectory);
            if (versions != null) {
                java.util.Arrays.sort(versions, (a, b) -> b.getName().compareTo(a.getName()));
                for (File v : versions) {
                    dirs.add(new File(v, "Scripts"));
                }
            }
            String appdata = System.getenv("APPDATA");
            File userPy = new File(appdata != null ? appdata : home + "\\AppData\\Roaming", "Python");
            File[] userVersions = userPy.listFiles(File::isDirectory);
            if (userVersions != null) {
                for (File v : userVersions) {
                    dirs.add(new File(v, "Scripts"));
                }
            }
        }
        dirs.add(new File(home, ".local" + File.separator + "bin")); // pipx (Windows and Linux)
        for (File d : dirs) {
            File f = new File(d, exe);
            if (f.isFile()) {
                return List.of(f.getAbsolutePath());
            }
        }
        out.println("FAILED: the autodfu command was not found. Install it with pipx and run "
                + "`autodfu setup` (see README), or set it in Window > Preferences > AutoDFU.");
        return List.of();
    }

    /** Reads ~/.autodfu/command; returns an empty list if it is missing or points nowhere. */
    static List<String> readCommandFile(File file, MessageConsoleStream out) {
        if (!file.isFile()) {
            return List.of();
        }
        try {
            List<String> args = new ArrayList<>();
            for (String line : java.nio.file.Files.readAllLines(file.toPath(), StandardCharsets.UTF_8)) {
                if (!line.isBlank()) {
                    args.add(line.strip());
                }
            }
            if (!args.isEmpty() && new File(args.get(0)).isFile()) {
                return args;
            }
            out.println("note: " + file + " points to a missing program; run `autodfu setup` again");
        } catch (IOException e) {
            out.println("note: cannot read " + file + ": " + e.getMessage());
        }
        return List.of();
    }

    /** Splits a command line on spaces, keeping "double quoted" parts together. */
    static List<String> splitCommand(String s) {
        List<String> parts = new ArrayList<>();
        StringBuilder cur = new StringBuilder();
        boolean quoted = false;
        for (char c : s.toCharArray()) {
            if (c == '"') {
                quoted = !quoted;
            } else if (Character.isWhitespace(c) && !quoted) {
                if (cur.length() > 0) {
                    parts.add(cur.toString());
                    cur.setLength(0);
                }
            } else {
                cur.append(c);
            }
        }
        if (cur.length() > 0) {
            parts.add(cur.toString());
        }
        return parts;
    }

    private static boolean hasNature(IProject p, String nature) {
        try {
            return p.hasNature(nature);
        } catch (CoreException e) {
            return false;
        }
    }

    private static String activeConfiguration(IProject p) {
        if (!hasNature(p, CDT_NATURE)) {
            return null;
        }
        try {
            ICProjectDescription d = CoreModel.getDefault().getProjectDescription(p, false);
            ICConfigurationDescription c = d != null ? d.getActiveConfiguration() : null;
            return c != null ? c.getName() : null;
        } catch (RuntimeException | LinkageError e) {
            return null;
        }
    }

    private static MessageConsole console() {
        IConsoleManager mgr = ConsolePlugin.getDefault().getConsoleManager();
        for (IConsole c : mgr.getConsoles()) {
            if (c instanceof MessageConsole mc && "AutoDFU".equals(c.getName())) {
                return mc;
            }
        }
        MessageConsole mc = new MessageConsole("AutoDFU", null);
        mgr.addConsoles(new IConsole[] { mc });
        return mc;
    }
}
