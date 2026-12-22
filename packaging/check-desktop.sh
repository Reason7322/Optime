#!/usr/bin/env bash
# Usage: check-desktop.sh AppDir offscreen|wayland
set -euo pipefail
umask 077
root=$(realpath "$1")/usr
home=$(mktemp -d "$PWD/dist/probe.XXXXXX")
echo "$home"
touch "$home/optime-probe"
mkdir -p "$home/.config/Kvantum/LiquidGlass"
cp -L "$HOME/.config/Kvantum/kvantum.kvconfig" "$home/.config/Kvantum/"
cp -L "$HOME/.config/Kvantum/LiquidGlass/LiquidGlass."{svg,kvconfig} "$home/.config/Kvantum/LiquidGlass/"
args=()
case "$2" in
    wayland) args=("OPTIME_CHECK_PANEL=${OPTIME_CHECK_PANEL:-0}" "HYPRLAND_INSTANCE_SIGNATURE=$HYPRLAND_INSTANCE_SIGNATURE" "WAYLAND_DISPLAY=$WAYLAND_DISPLAY" "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR"
                   "DBUS_SESSION_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS" "XDG_CURRENT_DESKTOP=$XDG_CURRENT_DESKTOP");;
    offscreen) args=(QT_QUICK_BACKEND=software);;
    *) exit 2;;
esac
timeout 24 env -i PATH=/usr/bin LANG=C.UTF-8 HOME="$home" QT_QPA_PLATFORM="$2" "${args[@]}" \
    LD_LIBRARY_PATH="$root/lib64" QT_PLUGIN_PATH="$root/plugins" QML_IMPORT_PATH="$root/qml" \
    "$root/bin/python3.15" -EsB packaging/check_desktop.py
