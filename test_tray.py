"""Run tray checks in a fresh QApplication, separate from QGuiApplication tests."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


class TrayTests(unittest.TestCase):
    def test_isolated_tray(self):
        with tempfile.TemporaryDirectory() as home:
            subprocess.run([sys.executable, '-B', __file__], check=True, timeout=20,
                           env=dict(os.environ, HOME=home, QT_QPA_PLATFORM='offscreen',
                                    QT_QUICK_BACKEND='software', DBUS_SESSION_BUS_ADDRESS=''))


def exercise():
    from PySide6.QtWidgets import QApplication
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from library import Library
    from bridge import Bridge
    import models
    from tray import ASSETS, Tray
    from PySide6.QtGui import QIcon

    app = QApplication([])
    temp = tempfile.TemporaryDirectory()
    root = Path(temp.name)
    lib = Library(root/'data')
    bridge = Bridge(lib, root/'themes')
    rt = bridge.runtime
    manager = rt.manager = Mock()
    manager.owned.return_value = False
    win = QQuickWindow()
    win.show()
    tray = Tray(win, bridge)
    for size in (16,20,24,64):
        icon = tray.icon.icon() if size < 64 else QIcon(str(ASSETS/'LlmUi.svg'))
        img = icon.pixmap(size).toImage()
        assert img.width() == size and img.pixelColor(0,0).alpha() == 0
        assert any(img.pixelColor(x,size//2).alpha() > 150 for x in range(size))
    with patch.object(tray,'available',return_value=True) as host:
        for i in range(3):
            win.close()
            assert not win.isVisible() and tray.hidden
            tray.menu.actions()[3].trigger()
            assert win.windowState() == Qt.WindowFullScreen
            win.close()
            tray.menu.actions()[2].trigger()
            assert win.isVisible() and win.windowState() == Qt.WindowNoState
        win.close()
        host.return_value = False
        tray.check_host()
        assert win.isVisible()
    manager.unload.assert_not_called()
    file = root/'Fake.gguf'
    file.touch()
    profile = models.profile(file)
    assert rt.action('save',profile)
    assert not tray.unload.isEnabled()
    manager.ready.return_value = ('http://127.0.0.1:12345/v1','alias')
    manager.start.side_effect = lambda _: setattr(manager.owned,'return_value',True)
    manager.unload.side_effect = lambda: setattr(manager.owned,'return_value',False)
    tray.load.actions()[0].trigger()
    assert rt.working and not bridge.chooseModel(str(file))
    rt.worker.join(1)
    QTest.qWait(20)
    manager.start.assert_called_once_with(rt.profiles()[0])
    assert all(manager.start.call_args.args[0][k]==v for k,v in profile.items())
    assert tray.load.actions()[0].isChecked() and tray.unload.isEnabled()
    assert bridge.model_options()[0]['loaded'] and lib.settings()['model']=='alias'
    assert bridge.act('effort',{'value':'low'})
    manager.start.assert_called_once()
    tray.unload.trigger()
    assert not rt.action('unload',{})
    rt.worker.join(1)
    QTest.qWait(20)
    manager.unload.assert_called_once()
    assert not rt.served and not tray.unload.isEnabled()
    messages = []
    bridge.notice.connect(messages.append)
    manager.start.side_effect = ValueError('fake failure')
    assert bridge.chooseModel(str(file))
    rt.worker.join(1)
    QTest.qWait(20)
    assert 'fake failure' in messages[-1] and not rt.working
    file.unlink()
    tray.refresh()
    assert not tray.load.actions()[0].isEnabled()
    rt.connected('http://127.0.0.1:12345/v1','external','')
    assert not tray.unload.isEnabled() and not rt.action('unload',{})
    manager.unload.assert_called_once()
    with patch.object(tray,'available',return_value=False):
        assert win.close() and not tray.hidden
    win.show()
    with patch.object(tray,'available',return_value=True):
        win.close()
        tray.menu.actions()[-1].trigger()
        assert not win.isVisible() and not tray.hidden
    rt.pause()
    tray.icon.hide()
    lib.close()


if __name__ == '__main__':
    with patch("inference.check"), patch("models.SERVER",sys.executable):
        exercise()
