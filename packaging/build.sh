#!/usr/bin/env bash
# Fedora 45 x86_64. Reuse the pinned Type 2 runtime without network access.
set -euo pipefail
cd "$(dirname "$0")/.."
unset LD_LIBRARY_PATH PYTHONHOME PYTHONPATH
tool=${APPIMAGETOOL:-$(command -v appimagetool || true)}
[[ -x "$tool" ]] || { echo "Set APPIMAGETOOL to the pinned x86_64 AppImage" >&2; exit 1; }
expected=${APPIMAGETOOL_SHA256:-a6d71e2b6cd66f8e8d16c37ad164658985e0cf5fcaa950c90a482890cb9d13e0}
[[ "$expected" =~ ^[0-9a-f]{64}$ ]]
tool=$(realpath "$tool")
[[ $(sha256sum < "$tool" | cut -d' ' -f1) == "$expected" ]] || {
    echo 'Unexpected appimagetool digest. Verify its origin before selecting a different build.' >&2
    exit 1
}
offset=$("$tool" --appimage-offset)
[[ "$offset" =~ ^[1-9][0-9]+$ ]]
mkdir -p build/pkg
work=$(mktemp -d build/pkg/bundle.XXXXXX)
(cd "$work" && "$tool" --appimage-extract >/dev/null)
bin=$work/squashfs-root/usr/bin
dir=$work/AppDir
usr=$dir/usr
lib=$usr/lib64
site=$lib/python3.15/site-packages
mkdir -p "$usr"/{app,bin,plugins,qml,share/licenses} "$site"/{PySide6,shiboken6}
# Keep the desktop ID and icon aligned with Qt and existing window rules.
cp packaging/{AppRun,LlmUi.desktop,LlmUi.svg} "$dir/"
# optime is the installed launcher icon key. Keep the Wayland class alias.
ln -s LlmUi.svg "$dir/optime.svg"
ln -s optime.svg "$dir/.DirIcon"
"$bin/desktop-file-validate" "$dir/LlmUi.desktop"
cp -L /usr/bin/python3.15 "$usr/bin/"
printf '[Paths]\nPrefix=..\nLibraries=lib64\nPlugins=plugins\nQmlImports=qml\n' >"$usr/bin/qt.conf"
rsync -rltp --exclude=__pycache__ --exclude=site-packages --exclude=config-* \
    --exclude=_tkinter* --exclude=tkinter --exclude=ensurepip \
    /usr/lib64/python3.15/ "$lib/python3.15/"
src=/usr/lib/python3.15/site-packages
cp "$src"/PySide6/{*.py,Qt{Core,Gui,Qml,Quick,QuickControls2,Network,Test,Widgets,OpenGL,DBus,Svg}.*.so} "$site/PySide6/"
rsync -rltp --exclude=__pycache__ "$src/PySide6/support" "$site/PySide6/"
cp "$src"/shiboken6/{*.so,*.py} "$site/shiboken6/"
cp -r /usr/share/licenses/{python3-{pyside6,shiboken6},qt6-qt{base,declarative,svg,wayland}} "$usr/share/licenses/"
qt=/usr/lib64/qt6
for module in Qt/labs/folderlistmodel QtQuick/Dialogs/quickimpl/qml QML QtCore QtQml QtQml/{Models,WorkerScript} QtQuick \
    QtQuick/{Window,Layouts,Templates,Dialogs,Dialogs/quickimpl,Shapes,Effects,Controls,Controls/impl,Controls/Basic,Controls/Basic/impl}; do
    mkdir -p "$usr/qml/$module"
    rsync -rltp --exclude='*/' --exclude='*.qmltypes' "$qt/qml/$module/" "$usr/qml/$module/"
done
for plugin in platformthemes/libqxdgdesktopportal platforms/libq{wayland,xcb,offscreen} iconengines/libqsvgicon imageformats/libq{jpeg,svg} \
    platforminputcontexts/lib{compose,ibus}platforminputcontextplugin \
    wayland-graphics-integration-client/libqt-plugin-wayland-egl \
    wayland-shell-integration/libxdg-shell wayland-decoration-client/libbradient \
    xcbglintegrations/libqxcb-{egl,glx}-integration; do
    install -D "$qt/plugins/$plugin.so" "$usr/plugins/$plugin.so"
done

# Resolve the complete ELF closure. Use host libc, graphics drivers and GL dispatch.
find "$usr" -type f \( -name '*.so' -o -name python3.15 \) \
    -print0 | xargs -0 -n1 /lib64/ld-linux-x86-64.so.2 --list >"$work/links"
awk '$2 == "=>" && $3 ~ /^\// {print $3}' "$work/links" | sort -u >"$work/libs"
bundled=()
while read -r dep; do
    case "${dep##*/}" in
        libc.so.*|libm.so.*|libdl.so.*|librt.so.*|libpthread.so.*|libresolv.so.*|libutil.so.*|libGL*|libEGL*|libOpenGL*|libdrm*|libvulkan*) continue ;;
    esac
    cp -L "$dep" "$lib/"
    bundled+=("$dep")
done <"$work/libs"
python3 -B packaging/notices.py "$dir" "${bundled[@]}"
cp inference.py tray.py documents.py analysis_run.py native.py webtools.py workspace.py contextfiles.py toolflow.py attachments.py metrics.py memory.py models.py runtime.py main.py appearance.py library.py bridge.py client.py archive.py smoke.py "$usr/app/"
rsync -rltp --exclude=__pycache__ qml "$usr/app/"
mkdir -p "$usr/app/packaging"
cp packaging/{LlmUi,optime-symbolic}.svg "$usr/app/packaging/"
install -Dm644 packaging/LlmUi.svg "$usr/share/icons/hicolor/scalable/apps/optime.svg"
ln -s optime.svg "$usr/share/icons/hicolor/scalable/apps/LlmUi.svg"
install -Dm644 packaging/optime-symbolic.svg "$usr/share/icons/hicolor/symbolic/apps/optime-symbolic.svg"
install -Dm644 packaging/LlmUi.desktop "$usr/share/applications/LlmUi.desktop"
ln -s ../../AppRun "$usr/bin/LlmUi"
install -Dm644 LICENSE "$usr/share/licenses/optime/LICENSE"
cp -r fonts "$usr/app/"
mkdir -p "$usr/share/licenses/ibm-plex"
cp fonts/LICENSE-IBMPlex-Sans.txt fonts/LICENSE-IBMPlex-Mono.txt fonts/README.md "$usr/share/licenses/ibm-plex/"
destination=${OPTIME_DIST:-dist}
mkdir -p "$destination"
out=$work/Optime-x86_64.AppImage
head -c "$offset" "$tool" >"$work/runtime"
nice -n 10 "$bin/mksquashfs" "$dir" "$out" -noappend -all-root -no-progress \
    -offset "$offset" -processors 2 -comp zstd -Xcompression-level 3
dd if="$work/runtime" of="$out" conv=notrunc status=none
chmod 755 "$out"
sha256sum "$out"
mv "$out" "$destination/"
