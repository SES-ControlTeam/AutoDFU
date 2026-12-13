package autodfu.eclipse;

import org.eclipse.core.commands.AbstractHandler;
import org.eclipse.core.commands.ExecutionEvent;
import org.eclipse.core.resources.IProject;
import org.eclipse.core.resources.IResource;
import org.eclipse.core.runtime.Adapters;
import org.eclipse.jface.dialogs.MessageDialog;
import org.eclipse.jface.viewers.ISelection;
import org.eclipse.jface.viewers.IStructuredSelection;
import org.eclipse.ui.IEditorInput;
import org.eclipse.ui.IEditorPart;
import org.eclipse.ui.IWorkbenchPart;
import org.eclipse.ui.IWorkbenchWindow;
import org.eclipse.ui.PlatformUI;
import org.eclipse.ui.handlers.HandlerUtil;

public class BuildAndFlashHandler extends AbstractHandler {

    /** The project used last time, for when nothing in the window points to one. */
    private static IProject lastProject;

    protected boolean buildFirst() {
        return true;
    }

    @Override
    public Object execute(ExecutionEvent event) {
        IWorkbenchWindow window = HandlerUtil.getActiveWorkbenchWindow(event);
        if (AutoDfuJob.isRunning()) {
            return null; // a second key press while running is ignored, like the tray app
        }
        IProject project = resolveProject(event);
        if (project == null) {
            MessageDialog.openInformation(window != null ? window.getShell() : null, "AutoDFU",
                    "Select a project (or open one of its files) first.");
            return null;
        }
        lastProject = project;
        if (buildFirst() && Activator.getDefault().getPreferenceStore().getBoolean(Activator.PREF_SAVE_BEFORE)) {
            PlatformUI.getWorkbench().saveAllEditors(false);
        }
        new AutoDfuJob(project, buildFirst()).schedule();
        return null;
    }

    private static IProject resolveProject(ExecutionEvent event) {
        IWorkbenchPart part = HandlerUtil.getActivePart(event);
        if (part instanceof IEditorPart editor) {
            IProject p = projectOf(editor.getEditorInput());
            if (p != null) {
                return p;
            }
        }
        ISelection selection = HandlerUtil.getCurrentSelection(event);
        if (selection instanceof IStructuredSelection s && !s.isEmpty()) {
            IProject p = projectOf(s.getFirstElement());
            if (p != null) {
                return p;
            }
        }
        IEditorPart editor = HandlerUtil.getActiveEditor(event);
        if (editor != null) {
            IProject p = projectOf(editor.getEditorInput());
            if (p != null) {
                return p;
            }
        }
        return lastProject != null && lastProject.isOpen() ? lastProject : null;
    }

    private static IProject projectOf(Object o) {
        if (o instanceof IEditorInput input) {
            o = input;
        }
        IResource r = Adapters.adapt(o, IResource.class);
        return r != null && r.getProject() != null && r.getProject().isOpen() ? r.getProject() : null;
    }
}
