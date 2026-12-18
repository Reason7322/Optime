"""Check the real sidebar across two independent Qt application launches."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback
import unittest


class SidebarTests(unittest.TestCase):
    def test_drag_survives_restart(self):
        with tempfile.TemporaryDirectory() as root:
            env = dict(os.environ, HOME=root, XDG_CONFIG_HOME=root, XDG_DATA_HOME=root,
                       XDG_CACHE_HOME=root, QT_QPA_PLATFORM='offscreen',
                       QT_QUICK_BACKEND='software', LLMUI_PICKER='qt')
            for phase in ('drag', 'restore', 'defaults'):
                result = subprocess.run([sys.executable, __file__, phase, root],
                                        env=env, capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


def probe(phase, root):
    import main
    import models
    from PySide6.QtCore import QObject, QPoint, Qt, QTimer
    from PySide6.QtTest import QTest

    class Probe(main.QApplication):
        def exec(self):
            QTimer.singleShot(200, self.check_width)
            return super().exec()

        def check_width(self):
            try:
                win = next(w for w in self.topLevelWindows() if isinstance(w, main.QQuickWindow))
                rail = win.findChild(QObject, 'sidebar')
                if phase == 'drag':
                    assert rail.width() == 300
                    QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, QPoint(300, 240))
                    QTest.mouseMove(win, QPoint(410, 240))
                    QTest.qWait(80)
                    QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, QPoint(410, 240))
                assert rail.width() == 410, rail.width()
                def click(name):
                    obj=win.findChild(QObject,name)
                    QTest.mouseClick(win,Qt.LeftButton,Qt.NoModifier,
                                     obj.mapToScene(obj.boundingRect().center()).toPoint())
                    QTest.qWait(120)
                click('settings')
                wheel=win.findChild(QObject,'wheelSpeed')
                sensitivity=win.findChild(QObject,'sensitivitySpeed')
                def speeds():
                    return wheel.property('value'),sensitivity.property('value')
                if phase=='drag':
                    assert speeds()==(100,100),speeds()
                    for obj,key in [(wheel,Qt.Key_Left),(sensitivity,Qt.Key_Right)]:
                        obj.forceActiveFocus()
                        for _ in range(45):
                            QTest.keyClick(win,key)
                    QTest.qWait(650)
                if phase=='defaults':
                    assert speeds()==(100,100),speeds()
                else:
                    assert speeds()==(25,300),(phase,speeds())
                if phase=='restore':
                    click('resetScrolling')
                    QTest.qWait(650)
                    assert speeds()==(100,100),speeds()
            except Exception:
                traceback.print_exc()
                self.exit(1)
            else:
                self.exit(0)

    models.SWIFT = models.ORIGINAL = Path(root) / 'absent.gguf'
    main.QApplication = Probe
    sys.argv = ['main.py', '--library', root]
    return main.main()


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] in ('drag', 'restore', 'defaults'):
        sys.exit(probe(*sys.argv[1:]))
    unittest.main()
