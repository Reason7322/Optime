import argparse
import os
import sys
from pathlib import Path
os.umask(0o077)
os.environ['QT_QUICK_CONTROLS_STYLE']='Basic'
from PySide6.QtCore import QUrl, QStandardPaths, QCoreApplication, Qt
from PySide6.QtQuick import QQuickWindow  # register concrete QML window binding
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtGui import QFontDatabase, QIcon
from tray import ASSETS, Tray
from PySide6.QtWidgets import QApplication, QMessageBox
import appearance
import native
from library import Library
from bridge import Bridge


def profile_directory():
    # Keep the existing Linux XDG library even though Qt now advertises Optime.
    return Path(QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)) / 'LlmUi'


def configure_picker():
    """Let the desktop choose the portal provider (KDE on the target host)."""
    platform = os.environ.get('QT_QPA_PLATFORM', '').split(';', 1)[0].split(':', 1)[0]
    # Keep controls on Basic. Qt's portal plugin negotiates FileChooser support
    # and version, and Qt Quick Dialogs supplies the non-native implementation.
    if (platform in ('offscreen', 'minimal') or not os.environ.get('DBUS_SESSION_BUS_ADDRESS')
            or os.environ.get('LLMUI_PICKER') == 'qt'):
        os.environ.pop('QT_QPA_PLATFORMTHEME', None)
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
    else:
        os.environ['QT_QPA_PLATFORMTHEME'] = 'xdgdesktopportal'


def main():
    parser = argparse.ArgumentParser(prog="Optime", description='Optime · local chat')
    parser.add_argument('--library',type=Path)
    parser.add_argument('--smoke',type=Path,help='Run isolated UI checks using a fresh test directory')
    args=parser.parse_args()
    configure_picker()
    # Native bitmap glyphs lose individual stem columns at fractional DPR.
    # Sample scalable outlines without RGB subpixel fringes on Wayland.
    os.environ['QSG_DISTANCEFIELD_ANTIALIASING']='gray'
    QQuickWindow.setTextRenderType(QQuickWindow.TextRenderType.QtTextRendering)
    QQuickWindow.setDefaultAlphaBuffer(True)
    app=QApplication([sys.argv[0]])
    # Qt exports applicationName as the StatusNotifierItem Title and Id.
    app.setApplicationName("Optime")
    app.setApplicationVersion("1.2")
    app.setDesktopFileName("LlmUi")
    app.setApplicationDisplayName("Optime")
    app.setWindowIcon(QIcon(str(ASSETS/"LlmUi.svg")))
    # Bundled OFL fonts keep typography identical on every host.
    fonts=Path(__file__).resolve().parent/'fonts'
    for path in sorted(fonts.glob('*.ttf')):
        QFontDatabase.addApplicationFont(str(path))
    if args.smoke:
        args.smoke.mkdir(mode=0o700,parents=True,exist_ok=False)
        import models
        models.SWIFT=args.smoke/"absent-swift.gguf"
        models.ORIGINAL=args.smoke/"absent-original.gguf"
    directory = args.smoke or args.library or profile_directory()
    try:
        lib=Library(directory)
    except Exception as exc:
        QMessageBox.critical(None,'Cannot open Optime library',f"{directory}\n{exc}\nCheck permissions and close other instances.")
        return 1
    app.setFont(appearance.preferred_font())
    glass=native.installed()
    bridge=Bridge(lib,directory/'themes',glass.tokens if glass else None)
    if args.smoke:
        import contextfiles
        bridge.context=contextfiles.ContextFiles(directory,home=directory)
        bridge.context.data=dict(roots=[],instructions=[])
    engine=QQmlApplicationEngine()
    if glass:
        engine.addImageProvider("kvantum",glass)
    engine.rootContext().setContextProperty('api',bridge)
    engine.rootContext().setContextProperty('control',bridge.runtime)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parent/'qml/Main.qml')))
    if not engine.rootObjects():
        lib.close()
        return 1
    if args.smoke:
        from smoke import run
        run(app,engine.rootObjects()[0],bridge,args.smoke)
    # Intercept Ctrl+wheel before Qt dispatches to individual QML items.
    engine.rootObjects()[0].installEventFilter(bridge)
    tray = None if args.smoke else Tray(engine.rootObjects()[0], bridge)
    result=app.exec()
    if tray:
        tray.icon.hide()
        del tray
    bridge.cancel.set()
    bridge.runtime.shutdown()
    del engine
    lib.close()
    return result


if __name__=='__main__':
    sys.exit(main())
