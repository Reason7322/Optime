"""Exercise the Advanced model list offscreen without a model runtime."""
import os
import time
from pathlib import Path
import unittest

from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QWheelEvent, QPointingDevice, QInputDevice
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from appearance import DARK
from bridge import Bridge
from library import Library
import tempfile


class ModelsPanelTests(unittest.TestCase):
    def test_long_list(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        app = QGuiApplication.instance() or QGuiApplication([])
        if app.platformName() != 'offscreen':
            self.skipTest('Requires offscreen Qt')
        engine = QQmlEngine()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lib = Library(Path(tmp.name)/'profile')
        self.addCleanup(lib.close)
        api = Bridge(lib, Path(tmp.name)/'themes')
        engine.rootContext().setContextProperty('api',api)
        engine.rootContext().setContextProperty('control',api.runtime)
        component = QQmlComponent(engine)
        component.setData(b'''
            import QtQuick
            import QtQuick.Controls.Basic
            ApplicationWindow {
                id: win
                width: 900; height: 600
                property real zoom: 1
                property var t
                property var s: ({glass:false, cfg:{endpoint:"",name:"Mock"}})
                property var runtimeState
                property Item view: panel.contentItem
                property Item bar: view.ScrollBar.vertical
                property Item flick: view.contentItem
                Sheet {
                    id: panel
                    contentItem: ScrollView {
                        clip: true
                        contentWidth: availableWidth
                        ScrollBar.vertical.opacity: 0
                        Advanced { width: parent.width }
                    }
                }
                onVisibleChanged: if (visible) panel.open()
            }
        ''', QUrl.fromLocalFile(str(Path(__file__).resolve().parent/'qml/Fixture.qml')))
        self.assertTrue(component.isReady(), component.errorString())
        profiles = [dict(path=f'fixture-{i}.gguf', port=8080, context=4096, threads=2,
                         moe=0, gpu=0, reasoning=False) for i in range(40)]
        state = dict(profiles=profiles, owned=False, working=False, status='Idle')
        win = component.createWithInitialProperties(dict(t=DARK, runtimeState=state))
        self.assertIsInstance(win, QQuickWindow)
        try:
            win.show()
            QTest.qWait(80)
            bar, flick = win.property('bar'), win.property('flick')
            self.assertGreater(flick.property('contentHeight'), flick.height()*2)
            edge = bar.mapToScene(QPointF(bar.width()/2, 10)).toPoint()
            def thumb_pixels():
                image = win.grabWindow()
                scale = image.width()/win.width()
                return image.copy(round((edge.x()-3)*scale), round(edge.y()*scale),
                                  round(6*scale), round(30*scale))

            idle = thumb_pixels()
            QTest.mouseMove(win, edge)
            QTest.qWait(30)
            self.assertTrue(bar.property('hovered'))
            self.assertEqual(thumb_pixels(), idle)
            self.assertEqual(bar.opacity(), 0)
            center = flick.mapToScene(QPointF(120, 120))
            touchpad = QPointingDevice('test', 51, QInputDevice.DeviceType.TouchPad,
                                       QPointingDevice.PointerType.Finger,
                                       QInputDevice.Capability.Position | QInputDevice.Capability.PixelScroll, 5, 1)
            for pixels, angle in [(0, -120), (-60, -40)]:
                before = flick.property('contentY')
                phases = [Qt.ScrollBegin, Qt.ScrollUpdate, Qt.ScrollUpdate, Qt.ScrollEnd] if pixels else [Qt.NoScrollPhase]
                for phase in phases:
                    delta = pixels if phase == Qt.ScrollUpdate else 0
                    event = QWheelEvent(center, win.mapToGlobal(center.toPoint()), QPoint(0, delta),
                                        QPoint(0, angle), Qt.NoButton, Qt.NoModifier, phase, False,
                                        Qt.MouseEventSynthesizedBySystem if pixels else Qt.MouseEventNotSynthesized,
                                        touchpad if pixels else QPointingDevice.primaryPointingDevice())
                    event.setTimestamp(int(time.monotonic()*1000))
                    app.sendEvent(win, event)
                    QTest.qWait(30)
                    self.assertEqual(bar.opacity(), 0)
                QTest.qWait(200)
                self.assertGreater(flick.property('contentY'), before)

            thumb = edge + QPoint(0, round(bar.property('position')*bar.height()))
            QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, thumb)
            bottom = edge+QPoint(0, round(bar.height())-12)
            QTest.mouseMove(win, bottom)
            QTest.qWait(30)
            self.assertTrue(bar.property('pressed'))
            self.assertEqual(bar.opacity(), 0)
            QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, bottom)
            self.assertTrue(flick.property('atYEnd'))
            form = flick.property('contentItem').childItems()[0]
            footer = next(c for c in form.childItems() if c.isVisible()).childItems()[-1]
            self.assertIn('Qwen defaults',[c.property('text') for c in footer.childItems()])
            self.assertGreaterEqual(footer.mapToItem(flick, QPointF()).y(), 0)
            self.assertLessEqual(footer.mapToItem(flick, QPointF(0, footer.height())).y(), flick.height()+1)
        finally:
            win.close()
