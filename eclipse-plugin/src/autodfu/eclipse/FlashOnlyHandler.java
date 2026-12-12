package autodfu.eclipse;

public class FlashOnlyHandler extends BuildAndFlashHandler {
    @Override
    protected boolean buildFirst() {
        return false;
    }
}
