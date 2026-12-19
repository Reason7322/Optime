"""Isolated offscreen controls with a disposable library and cached model options."""
import os
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import QObject, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from bridge import Bridge
from library import Library

QML = Path(__file__).resolve().parent/'qml'


class HeaderTests(unittest.TestCase):
    def test_controls(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        app = QGuiApplication.instance() or QGuiApplication([])
        if app.platformName() != 'offscreen':
            self.skipTest('Requires offscreen Qt')
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp))
            self.addCleanup(lib.close)
            api = Bridge(lib, Path(tmp)/'themes')
            pid = lib.project(0, 'Chat', '')
            cid, mid, _ = lib.start(0, pid, 'Saved question')
            lib.finish(mid, 'Saved answer', '', 'complete')
            api.act('open', dict(id=cid))
            history = lib.history(cid)
            lib.save(model='First', reasoning='low')
            settings = lib.settings()
            endpoint = settings['endpoint']
            api.advertised[endpoint] = ['First', 'Second']
            api.caps[endpoint] = dict(supports_reasoning_effort=True, reasoning_effort_levels=['low','high'])

            # Exercise the production header and history offset without loading the app.
            source = (QML/'Main.qml').read_text()
            start = source.index('        RowLayout {\n            id: top')
            header = source[start:source.index('        Caption {', start)]
            offset = source.split('objectName: "history"', 1)[1].split('y: ', 1)[1].splitlines()[0]
            engine = QQmlEngine()
            engine.rootContext().setContextProperty('api', api)
            component = QQmlComponent(engine)
            fixture = '''
                import QtQuick
                import QtQuick.Controls.Basic
                import QtQuick.Layouts
                ApplicationWindow {
                    id: win
                    width: 2048; height: 1152
                    property var s: api.state()
                    property var t: s.palette
                    property real zoom: 1
                    property bool sidebar: true
                    property Item sidebarTrigger: null
                    property var attachedFiles: []
                    property var usage: ({label:"Context", warning:0})
                    property bool webAllowedNow: false
                    function refreshWebPerm() { webAllowedNow = api.webAllowed() }
                    Connections {
                        target: api
                        function onWebPermissionChanged() { win.refreshWebPerm() }
                    }
                    property alias modelMenu: menu
                    function effortLabel() { return "Low" }
                    function openChat(cid,pid) { api.act("open",{id:cid,pid:pid}) }
                    Sidebar { id: rail; height: parent.height }
                    ModelMenu { id: menu }
                    Item {
                        id: main
                        x: rail.width; width: parent.width-x; height: parent.height
                        Item { id: home; visible: false }
                        HEADER
                        Item {
                            objectName: "column"; width: Math.min(780,main.width-48)
                            anchors.horizontalCenter: parent.horizontalCenter
                            y: OFFSET
                        }
                        Composer { width: 780; anchors.bottom: parent.bottom }
                    }
                }
            '''.replace('HEADER', header).replace('OFFSET', offset)
            component.setData(fixture.encode(), QUrl.fromLocalFile(str(QML/'Fixture.qml')))
            self.assertTrue(component.isReady(), component.errorString())
            win = component.create()
            self.assertIsInstance(win, QQuickWindow)
            win.show()
            QTest.qWait(80)

            def item(name):
                pending = [win.contentItem()]
                while pending:
                    child = pending.pop()
                    if child.objectName() == name:
                        return child
                    pending.extend(child.childItems())
                self.fail(name)

            def click(name):
                button = item(name)
                self.assertTrue(button.isVisible(), name)
                point = button.mapToScene(QPointF(button.width()/2, button.height()/2))
                QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, point.toPoint())
                QTest.qWait(50)

            try:
                top = item('conversationHeader')
                self.assertEqual([c.objectName() for c in top.childItems() if c.isVisible()], ['context'])
                # Per-chat web authorization chip: hidden until granted, one click revokes.
                api.web_allowed.add(cid)
                api.webPermissionChanged.emit()
                QTest.qWait(50)
                self.assertTrue(item('webAllowedChip').isVisible())
                click('webAllowedChip')
                self.assertFalse(api.webAllowed())
                QTest.qWait(50)
                self.assertFalse(item('webAllowedChip').isVisible())
                self.assertEqual(item('column').y(), api.state()['palette']['gap'])
                win.resize(900, 700)
                QTest.qWait(50)
                self.assertGreater(item('column').y(), top.y()+top.height())
                win.resize(2048, 1152)
                QTest.qWait(50)
                click('modelButton')
                self.assertTrue(win.findChild(QObject, 'modelMenu').property('visible'))
                click('effortHigh')
                click('modelOpt1')
                self.assertEqual(lib.settings(), settings | dict(model='Second', reasoning='high'))
                click('newChat')
                self.assertEqual((api.cid, api.pid), (0, 0))
                new_cid, reply, _ = lib.start(api.cid, api.pid, "New question")
                lib.finish(reply, "New answer", "", "complete")
                self.assertNotEqual(new_cid, cid)
                self.assertEqual(lib.settings(), settings | dict(model="Second", reasoning="high"))
                self.assertEqual(lib.history(cid), history)
            finally:
                win.close()
