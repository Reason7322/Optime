"""Offscreen review dialog: three web actions, default focus and real bridge wiring."""
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, Qt, QUrl
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from appearance import DARK
from bridge import Bridge
from library import Library

ROOT = Path(__file__).resolve().parent
QML = ROOT/'qml'


class ReviewSheetTests(unittest.TestCase):
    def test_web_dialog_actions_and_default_focus(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        app = QGuiApplication.instance() or QGuiApplication([])
        if app.platformName() != 'offscreen':
            self.skipTest('Requires offscreen Qt')
        QFontDatabase.addApplicationFont(str(ROOT/'fonts/IBMPlexSans-Regular.ttf'))
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp))
            self.addCleanup(lib.close)
            api = Bridge(lib, Path(tmp)/'themes')
            pid = lib.project(0, 'Chat', '')
            cid, _, _ = lib.start(0, pid, 'question')
            api.act('open', dict(id=cid))
            engine = QQmlEngine()
            engine.rootContext().setContextProperty('api', api)
            component = QQmlComponent(engine)
            component.setData(b'''
                import QtQuick
                import QtQuick.Controls.Basic
                ApplicationWindow {
                    id: win
                    width: 2048; height: 1152
                    property real zoom: 1
                    property var t
                    property var s: ({glass:false})
                    ReviewSheet { id: review }
                    Connections {
                        target: api
                        function onReviewRequested(token,action,detail,web) {
                            review.token=token
                            review.titleText=action
                            review.detailText=detail
                            review.webRequest=web
                            review.open()
                        }
                    }
                }
            ''', QUrl.fromLocalFile(str(QML/'Fixture.qml')))
            self.assertTrue(component.isReady(), component.errorString())
            win = component.createWithInitialProperties(dict(t=DARK))
            self.assertIsInstance(win, QQuickWindow)
            win.show()
            QTest.qWait(80)

            def item(name):
                found = win.findChild(QObject, name)
                self.assertIsNotNone(found, name)
                return found

            def click(name):
                button = item(name)
                self.assertTrue(button.isVisible(), name)
                point = button.mapToScene(QPointF(button.width()/2, button.height()/2))
                QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, point.toPoint())
                QTest.qWait(50)

            def ask(web):
                box = {}
                def run():
                    box['result'] = api.approve_once('Send public search', 'detail', web=web)
                thread = threading.Thread(target=run, daemon=True)
                thread.start()
                sheet = item('toolReview')
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline and not sheet.property('opened'):
                    QTest.qWait(20)
                self.assertTrue(sheet.property('opened'))
                QTest.qWait(80)
                return box, thread

            try:
                # Non-web review: only Deny and Allow once; Allow once is the focused default.
                box, thread = ask(web=False)
                self.assertFalse(item('allowAllChat').isVisible())
                self.assertTrue(item('denyOnce').isVisible())
                self.assertTrue(item('approveOnce').isVisible())
                self.assertTrue(item('approveOnce').property('activeFocus'))
                self.assertEqual(item('toolPreview').property('text'), 'detail')
                click('approveOnce')
                thread.join(5)
                self.assertFalse(thread.is_alive())
                self.assertTrue(box['result'])
                self.assertFalse(api.webAllowed())

                # Web review: three actions; Allow all grants the chat.
                box, thread = ask(web=True)
                self.assertTrue(item('allowAllChat').isVisible())
                click('allowAllChat')
                thread.join(5)
                self.assertFalse(thread.is_alive())
                self.assertTrue(box['result'])
                self.assertTrue(api.webAllowed())

                # Deny still rejects, even with chat web authorization revoked.
                api.revokeWeb()
                box, thread = ask(web=True)
                click('denyOnce')
                thread.join(5)
                self.assertFalse(thread.is_alive())
                self.assertFalse(box['result'])
            finally:
                win.close()


if __name__ == '__main__':
    unittest.main()
