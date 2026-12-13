package autodfu.eclipse;

import org.eclipse.jface.preference.BooleanFieldEditor;
import org.eclipse.jface.preference.FieldEditorPreferencePage;
import org.eclipse.jface.preference.StringFieldEditor;
import org.eclipse.ui.IWorkbench;
import org.eclipse.ui.IWorkbenchPreferencePage;

public class AutoDfuPreferencePage extends FieldEditorPreferencePage implements IWorkbenchPreferencePage {

    public AutoDfuPreferencePage() {
        super(GRID);
        setPreferenceStore(Activator.getDefault().getPreferenceStore());
        setDescription("AutoDFU builds the project and flashes it over USB DFU (F10; change it in General > Keys).\n"
                + "Board settings (DFU port, serial DFU request, ...) are read from autodfu.json in the project.");
    }

    @Override
    protected void createFieldEditors() {
        addField(new StringFieldEditor(Activator.PREF_COMMAND,
                "autodfu command (empty = auto-detect, e.g. \"C:\\...\\python.exe -m autodfu\"):",
                getFieldEditorParent()));
        addField(new BooleanFieldEditor(Activator.PREF_SAVE_BEFORE,
                "Save all editors before building", getFieldEditorParent()));
        addField(new BooleanFieldEditor(Activator.PREF_IDE_BUILD,
                "Build with the IDE (regenerates makefiles); otherwise AutoDFU runs make itself",
                getFieldEditorParent()));
        addField(new BooleanFieldEditor(Activator.PREF_SHOW_CONSOLE,
                "Show the AutoDFU console when a run starts", getFieldEditorParent()));
    }

    @Override
    public void init(IWorkbench workbench) {
    }
}
