#!/usr/bin/env bash
# AutoDFU installer for Linux.
#
#   ./install.sh                    install / update everything
#   ./install.sh --cubeide DIR      use this STM32CubeIDE (the folder containing "plugins")
#   ./install.sh --tray             also install the optional tray app (autodfu-tray)
#   ./install.sh --uninstall        remove the CubeIDE plugin and ~/.autodfu
#   ./install.sh -y                 answer yes to every question
#
# What it does:
#   1. finds Python 3.10+ (with the venv module)
#   2. creates ~/.autodfu/venv and installs AutoDFU into it
#   3. writes ~/.autodfu/command so the CubeIDE plugin finds AutoDFU by itself
#   4. builds and installs the CubeIDE plugin (CubeIDE must be closed)
#   5. offers the udev rule for the STM32 DFU device and the dialout group (needs sudo)
#   6. checks that make, the GNU Arm toolchain and STM32_Programmer_CLI are found
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE="$HOME/.autodfu"
VENV="$BASE/venv"
CLI="$VENV/bin/autodfu"
COMMAND_FILE="$BASE/command"
UDEV_RULE=/etc/udev/rules.d/49-stm32-dfu-autodfu.rules

CUBEIDE=""; TRAY=0; UNINSTALL=0; YES=0
while [ $# -gt 0 ]; do
    case "$1" in
        --cubeide) CUBEIDE="$2"; shift 2 ;;
        --tray) TRAY=1; shift ;;
        --uninstall) UNINSTALL=1; shift ;;
        -y|--yes) YES=1; shift ;;
        -h|--help) sed -n '2,17p' "$0"; exit 0 ;;
        *) echo "unknown option: $1" >&2; exit 2 ;;
    esac
done

step() { printf '\033[36m==> %s\033[0m\n' "$*"; }
info() { printf '    %s\n' "$*"; }
fail() { printf '\033[31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }
ask() {
    [ "$YES" = 1 ] && return 0
    local a; read -r -p "$1 [y/N] " a || true
    [[ "$a" =~ ^[yY] ]]
}
ide_args=(); [ -n "$CUBEIDE" ] && ide_args=(--cubeide "$CUBEIDE")

wait_cubeide_closed() {
    while pgrep -x stm32cubeide >/dev/null 2>&1; do
        printf '\033[33m    STM32CubeIDE is running. Close it to install the plugin.\033[0m\n'
        [ "$YES" = 1 ] && fail "close STM32CubeIDE and run the installer again"
        read -r -p "    Press Enter after closing STM32CubeIDE (Ctrl+C to stop) " _ || true
    done
}

# ------------------------------------------------------------------ uninstall
if [ "$UNINSTALL" = 1 ]; then
    step "Uninstalling AutoDFU"
    wait_cubeide_closed
    if [ -x "$VENV/bin/python" ]; then
        "$VENV/bin/python" "$REPO/eclipse-plugin/build.py" --uninstall ${ide_args[@]+"${ide_args[@]}"} \
            || info "the CubeIDE plugin was not removed (maybe it was not installed)"
    fi
    if [ -f "$UDEV_RULE" ] && ask "Remove $UDEV_RULE (sudo)?"; then
        sudo rm -f "$UDEV_RULE" && sudo udevadm control --reload-rules || true
    fi
    if [ -d "$BASE" ] && ask "Delete $BASE ?"; then
        rm -rf "$BASE"; info "deleted $BASE"
    fi
    step "Done"; exit 0
fi

# ------------------------------------------------------------------ 1. Python
step "Looking for Python 3.10 or newer"
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$c" >/dev/null 2>&1 \
        && "$c" -c 'import sys, venv, ensurepip; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
        PY="$(command -v "$c")"; break
    fi
done
if [ -z "$PY" ]; then
    fail "Python 3.10+ with venv was not found. On Ubuntu/Debian: sudo apt install python3 python3-venv"
fi
info "$PY"

# ------------------------------------------------------------------ 2. venv + AutoDFU
step "Installing AutoDFU into $VENV"
mkdir -p "$BASE"
[ -x "$VENV/bin/python" ] || "$PY" -m venv "$VENV"
extras=serial; [ "$TRAY" = 1 ] && extras=serial,tray
"$VENV/bin/python" -m pip install --quiet --disable-pip-version-check --upgrade "$REPO[$extras]"
info "$("$CLI" --version)"

# ------------------------------------------------------------------ 3. link for the plugin
step "Linking the CubeIDE plugin to AutoDFU"
printf '%s\n' "$CLI" > "$COMMAND_FILE"
info "$COMMAND_FILE -> $CLI"

# ------------------------------------------------------------------ 4. CubeIDE plugin
step "Installing the STM32CubeIDE plugin"
wait_cubeide_closed
"$VENV/bin/python" "$REPO/eclipse-plugin/build.py" --install ${ide_args[@]+"${ide_args[@]}"}

# ------------------------------------------------------------------ 5. USB / serial permissions
step "Checking USB and serial port permissions"
if grep -rqsi 'df11' /etc/udev/rules.d /lib/udev/rules.d /usr/lib/udev/rules.d 2>/dev/null; then
    info "a udev rule for the STM32 DFU device (0483:df11) is already installed"
elif ask "Install a udev rule so the STM32 DFU device works without root (sudo)?"; then
    echo 'SUBSYSTEMS=="usb", ATTRS{idVendor}=="0483", ATTRS{idProduct}=="df11", MODE="0666", TAG+="uaccess"' \
        | sudo tee "$UDEV_RULE" >/dev/null
    sudo udevadm control --reload-rules && sudo udevadm trigger
    info "installed $UDEV_RULE"
else
    info "skipped: flashing over DFU may need root"
fi
if id -nG | tr ' ' '\n' | grep -qx dialout; then
    info "$USER is in the dialout group (serial DFU request works)"
elif ask "Add $USER to the dialout group for serial ports such as /dev/ttyACM0 (sudo; log in again afterwards)?"; then
    sudo usermod -aG dialout "$USER"
    info "added; log out and in again for it to take effect"
fi

# ------------------------------------------------------------------ 6. check tools
step "Checking tools"
"$CLI" doctor "$HOME" || printf '\033[33m    Some tools are missing (see above). Install STM32CubeIDE / STM32CubeProgrammer.\033[0m\n'

step "Done"
info "Start STM32CubeIDE, select a project and press F10 to build and flash."
info "Put an autodfu.json in the project folder for board settings (see README)."
[ "$TRAY" = 1 ] && info "Tray app: $VENV/bin/autodfu-tray <project>"
exit 0
