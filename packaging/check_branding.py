"""Run with system Python against an extracted AppDir, without launching Optime."""
import os
from pathlib import Path
import sys
import tempfile
from configparser import ConfigParser

from PySide6.QtCore import QStandardPaths
from PySide6.QtGui import QGuiApplication, QIcon

source = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(source))
from main import profile_directory


def check(appdir):
    assets = source/'packaging'
    icons = appdir/'usr/share/icons/hicolor'
    entry = appdir/'LlmUi.desktop'
    desktop = ConfigParser()
    desktop.read(entry)
    fields = desktop['Desktop Entry']
    assert fields['Name']=='Optime' and fields['StartupWMClass']=='LlmUi'
    assert fields['Icon']=='optime'
    assert entry.read_bytes()==(appdir/'usr/share/applications/LlmUi.desktop').read_bytes()
    assert os.access(appdir/'usr/bin'/fields['Exec'],os.X_OK)
    for path in (appdir/'.DirIcon', appdir/'optime.svg', icons/'scalable/apps/optime.svg',
                 icons/'scalable/apps/LlmUi.svg', appdir/'usr/app/packaging/LlmUi.svg'):
        assert path.read_bytes()==(assets/'LlmUi.svg').read_bytes(),path
    assert (icons/'symbolic/apps/optime-symbolic.svg').read_bytes()==(assets/'optime-symbolic.svg').read_bytes()

    with tempfile.TemporaryDirectory() as tmp:
        os.environ['QT_QPA_PLATFORM']='offscreen'
        if len(sys.argv)>2:
            from gi.repository import GioUnix
            launcher = GioUnix.DesktopAppInfo.new_from_filename(str(Path(sys.argv[2]).resolve()))
            assert launcher.get_startup_wm_class()==fields['StartupWMClass']
            assert launcher.get_icon().to_string()==fields['Icon']
        os.environ['XDG_DATA_HOME']=tmp
        app = QGuiApplication([])
        app.setApplicationName('LlmUi')
        old = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
        app.setApplicationName('Optime')
        assert old == profile_directory() == Path(tmp)/'LlmUi'
        QIcon.setThemeName('YAMIS')
        if len(sys.argv)>2:
            # Simulate the minimum upgrade with the existing launcher unchanged.
            user_icons = Path(tmp)/'icons'
            target = user_icons/'hicolor/scalable/apps/optime.svg'
            target.parent.mkdir(parents=True)
            target.write_bytes((icons/'scalable/apps/optime.svg').read_bytes())
            QIcon.setThemeSearchPaths([str(user_icons), *QIcon.themeSearchPaths()])
            resolved = QIcon.fromTheme(launcher.get_icon().to_string()).pixmap(96)
            assert resolved.toImage()==QIcon(str(assets/'LlmUi.svg')).pixmap(96).toImage()
            print('PASS existing launcher with only optime.svg replaced in private XDG tree')
        QIcon.setThemeSearchPaths([str(icons.parent), *QIcon.themeSearchPaths()])
        for size in (16,24,64,128):
            expected = QIcon(str(assets/'LlmUi.svg')).pixmap(size).toImage()
            assert not expected.isNull()
            for key in (fields['Icon'], fields['StartupWMClass']):
                assert QIcon.fromTheme(key).pixmap(size).toImage()==expected,(key,size)
        print('PASS desktop, AppImage, launcher and class icon resolution, XDG profile compatibility')


if __name__=='__main__':
    check(Path(sys.argv[1]).resolve())
