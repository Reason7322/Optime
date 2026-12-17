import argparse
import os
import sys
from pathlib import Path
os.umask(0o077)
os.environ['QT_QUICK_CONTROLS_STYLE']='Basic'
os.environ.pop('QT_QPA_PLATFORMTHEME', None)
from PySide6.QtCore import QUrl, QStandardPaths
from PySide6.QtQuick import QQuickWindow  # register concrete QML window binding
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication, QMessageBox
from library import Library
from bridge import Bridge


def main():
    parser = argparse.ArgumentParser(prog="LlmUi", description='LlmUi · local chat')
    parser.add_argument('--library',type=Path)
    parser.add_argument('--smoke',type=Path,help='Run isolated UI checks using a fresh test directory')
    args=parser.parse_args()
    app=QApplication([sys.argv[0]])
    app.setApplicationName("LlmUi")
    app.setDesktopFileName("LlmUi")
    if args.smoke:
        args.smoke.mkdir(mode=0o700,parents=True,exist_ok=False)
    directory = args.smoke or args.library or Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
    try:
        lib=Library(directory)
    except Exception as exc:
        QMessageBox.critical(None,'Cannot open LlmUi library',f"{directory}\n{exc}\nCheck permissions and close other instances.")
        return 1
    bridge=Bridge(lib,directory/'themes')
    engine=QQmlApplicationEngine()
    engine.rootContext().setContextProperty('api',bridge)
    engine.rootContext().setContextProperty('control',bridge.runtime)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parent/'qml/Main.qml')))
    if not engine.rootObjects():
        lib.close()
        return 1
    if args.smoke:
        from smoke import run
        run(app,engine.rootObjects()[0],bridge,args.smoke)
    result=app.exec()
    bridge.cancel.set()
    bridge.runtime.shutdown()
    del engine
    lib.close()
    return result


if __name__=='__main__':
    sys.exit(main())
