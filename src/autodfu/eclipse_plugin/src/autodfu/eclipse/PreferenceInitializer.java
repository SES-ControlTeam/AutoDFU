package autodfu.eclipse;

import org.eclipse.core.runtime.preferences.AbstractPreferenceInitializer;
import org.eclipse.jface.preference.IPreferenceStore;

public class PreferenceInitializer extends AbstractPreferenceInitializer {
    @Override
    public void initializeDefaultPreferences() {
        IPreferenceStore store = Activator.getDefault().getPreferenceStore();
        store.setDefault(Activator.PREF_COMMAND, "");   // empty = find autodfu automatically
        store.setDefault(Activator.PREF_SAVE_BEFORE, true);
        store.setDefault(Activator.PREF_IDE_BUILD, true);
        store.setDefault(Activator.PREF_SHOW_CONSOLE, true);
    }
}
