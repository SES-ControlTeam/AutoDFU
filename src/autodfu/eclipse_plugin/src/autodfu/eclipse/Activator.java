package autodfu.eclipse;

import org.eclipse.ui.plugin.AbstractUIPlugin;
import org.osgi.framework.BundleContext;

public class Activator extends AbstractUIPlugin {
    public static final String PLUGIN_ID = "autodfu.eclipse";

    public static final String PREF_COMMAND = "command";
    public static final String PREF_SAVE_BEFORE = "saveBeforeBuild";
    public static final String PREF_IDE_BUILD = "useIdeBuild";
    public static final String PREF_SHOW_CONSOLE = "showConsole";

    private static Activator plugin;

    @Override
    public void start(BundleContext context) throws Exception {
        super.start(context);
        plugin = this;
    }

    @Override
    public void stop(BundleContext context) throws Exception {
        plugin = null;
        super.stop(context);
    }

    public static Activator getDefault() {
        return plugin;
    }
}
