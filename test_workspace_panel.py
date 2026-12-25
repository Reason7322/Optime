"""Offscreen Advanced access sheet with disposable grants and no Optime runtime."""
import os
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QFontDatabase, QGuiApplication, QWheelEvent
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from appearance import DARK
from bridge import Bridge
from library import Library

ROOT = Path(__file__).resolve().parent


class WorkspacePanelTests(unittest.TestCase):
    def test_access_layout(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        app = QGuiApplication.instance() or QGuiApplication([])
        if app.platformName() != 'offscreen':
            self.skipTest('Requires offscreen Qt')
        QFontDatabase.addApplicationFont(str(ROOT/'fonts/IBMPlexSans-Regular.ttf'))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        lib = Library(base/'profile')
        self.addCleanup(lib.close)
        api = Bridge(lib, base/'themes')
        long_path = str(base/('long-directory-'*10)/'reference-notes')
        roots = [dict(path=str(base/f'folder-{i}'), write=bool(i%2)) for i in range(5)]
        roots[0]['path'] = long_path
        profile = str(base/'documents'/'personal-profile.md')
        api.context.save(dict(roots=roots, instructions=[dict(path=profile, identity=True)],
                              web=dict(enabled=True, provider='')))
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
                property Item view: panel.contentItem
                property Item bar: view.ScrollBar.vertical
                property Item flick: view.contentItem
                Sheet {
                    id: panel
                    objectName: "testSheet"
                    panelWidth: 1160
                    property alias rootPath: access.rootPath
                    onOpened: access.reset()
                    contentItem: ScrollView {
                        clip: true
                        contentWidth: availableWidth
                        ScrollBar.vertical.opacity: 0
                        WorkspacePanel { id: access; width: parent.width }
                    }
                }
            }
        ''', QUrl.fromLocalFile(str(ROOT/'qml/Fixture.qml')))
        self.assertTrue(component.isReady(), component.errorString())
        win = component.createWithInitialProperties(dict(t=DARK))
        self.assertIsInstance(win, QQuickWindow)
        try:
            win.show()
            panel = win.findChild(QObject, 'testSheet')
            panel.open()
            QTest.qWait(80)
            view, bar, flick = (win.property(name) for name in ('view','bar','flick'))
            form = flick.property('contentItem').childItems()[0]

            def controls(parent):
                for child in parent.childItems():
                    if child.isVisible():
                        if child.property('text') is not None:
                            yield child
                        else:
                            yield from controls(child)

            def find(text):
                return next(c for c in controls(form) if c.property('text') == text)

            def check_layout(width, height, zoom):
                win.resize(width, height)
                win.setProperty('zoom', zoom)
                win.setProperty('t', {k:v*zoom if isinstance(v,int) and k!='line' else v for k,v in DARK.items()})
                QTest.qWait(100)
                self.assertEqual(panel.property('width'), min(width-32, round(1160*zoom)))
                self.assertAlmostEqual(panel.property('x')*2+panel.property('width'), width, delta=1)
                self.assertAlmostEqual(panel.property('y')*2+panel.property('height'), height, delta=1)
                for c in controls(form):
                    x = c.mapToItem(form, QPointF()).x()
                    label = c.property('text')
                    self.assertGreaterEqual(x, -1, label)
                    self.assertLessEqual(x+c.width(), view.width()+1, label)
                    self.assertFalse(c.property('truncated'), label)
                    if c.property('hint') is not None:
                        self.assertFalse(c.property('contentItem').property('truncated'), label)
                for path in (long_path, panel.property('rootPath')):
                    if path:
                        field = find(path)
                        self.assertGreater(field.height(), 0)
                        self.assertLessEqual(field.property('contentHeight'), field.height()+1)
                        self.assertLessEqual(field.property('contentWidth'), field.width()+1)
                rects = []
                for item in controls(form):
                    rect = item.mapRectToItem(form, item.boundingRect()).adjusted(1,1,-1,-1)
                    self.assertFalse(any(rect.intersects(r) for r in rects), item.property('text'))
                    rects.append(rect)

            added = str(base/('selected-folder-'*11))
            panel.setProperty('rootPath', added)
            check_layout(2048, 1152, 1)
            check_layout(2048, 1152, 1.65)
            check_layout(780, 560, 1)
            check_layout(480, 470, 1)
            check_layout(480, 470, 2)
            check_layout(2048, 1152, 1)
            folder_row = find('Folder…').parentItem()

            def click(row, text):
                next(c for c in controls(row) if c.property('text') == text).click()
                QTest.qWait(30)

            click(form, 'Ask each time')
            self.assertFalse(win.findChild(QObject, 'webProvider').isVisible())
            click(form, 'Off')
            self.assertTrue(win.findChild(QObject, 'webProvider').isVisible())
            click(find(profile).parentItem(), 'Personal profile')
            click(folder_row, 'Add')
            click(find(added).parentItem(), 'Can view')
            click(form, 'Save access')
            self.assertEqual(api.workspace_state()['roots'], roots+[dict(path=added, write=True)])
            self.assertEqual(api.workspace_state()['instructions'], [dict(path=profile, identity=False)])
            click(find(profile).parentItem(), 'Whole file')
            click(find(added).parentItem(), '×')
            click(form, 'Save access')
            self.assertEqual(api.workspace_state()['roots'], roots)
            self.assertEqual(api.workspace_state()['instructions'], [dict(path=profile, identity=True)])
            check_layout(780, 560, 1)
            edge = bar.mapToScene(QPointF(bar.width()/2, 12)).toPoint()
            QTest.mouseMove(win, edge)
            QTest.qWait(40)
            self.assertTrue(bar.property('hovered'))
            self.assertEqual(bar.opacity(), 0)
            view.forceActiveFocus()
            before = flick.property('contentY')
            QTest.keyClick(win, Qt.Key_Down)
            QTest.qWait(180)
            self.assertGreater(flick.property('contentY'), before)
            center = flick.mapToScene(QPointF(90, 90))
            before = flick.property('contentY')
            event = QWheelEvent(center, win.mapToGlobal(center.toPoint()), QPoint(), QPoint(0,-120),
                                Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
            app.sendEvent(win,event)
            QTest.qWait(220)
            self.assertGreater(flick.property('contentY'), before)
            self.assertEqual(bar.opacity(), 0)

            before = flick.property('contentY')
            for phase in (Qt.ScrollBegin, Qt.ScrollUpdate, Qt.ScrollUpdate, Qt.ScrollEnd):
                event = QWheelEvent(center, win.mapToGlobal(center.toPoint()), QPoint(0,-50), QPoint(0,-35),
                                    Qt.NoButton, Qt.NoModifier, phase, False, Qt.MouseEventSynthesizedBySystem)
                app.sendEvent(win, event)
                QTest.qWait(30)
                self.assertEqual(bar.opacity(), 0)
            QTest.qWait(180)
            self.assertGreater(flick.property('contentY'), before)
            for _ in range(12):
                QTest.keyClick(win, Qt.Key_Down)
            QTest.qWait(250)
            self.assertTrue(flick.property('atYEnd'))
            self.assertLessEqual(find('No recent tool activity').mapToItem(flick, QPointF()).y(), view.height())
        finally:
            win.close()
