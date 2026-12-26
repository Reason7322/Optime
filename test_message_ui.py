"""Offscreen component checks without starting Optime or opening a library."""
import os
from pathlib import Path
import unittest

from PySide6.QtCore import QUrl
from PySide6.QtGui import QFontDatabase, QFontMetricsF, QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem

import appearance
import models

ROOT = Path(__file__).resolve().parent


class MessageUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        QFontDatabase.addApplicationFont(str(ROOT/'fonts/IBMPlexSans-Regular.ttf'))

    def test_composer_and_actions(self):
        engine = QQmlEngine()
        component = QQmlComponent(engine)
        component.setData(b'''
            import QtQuick
            Item {
                id: win
                property real zoom: 1
                property var t
                property var s: ({cfg:{name:swiftName}, chat:{source:""}, cid:1, busy:false, glass:false})
                property var attachedFiles: []
                property var api: ({render: function() { return [] }})
                property string stamp: "2026-12-18 14:38:09"
                function effortLabel() { return "High" }
                width: 780*zoom
                Composer { width: parent.width }
                Message {
                    width: parent.width
                    modelData: ({id:1, status:"complete", role:"assistant", body:"Hello",
                                 reasoning:"", metrics:{}, request:"{}", stamp:win.stamp})
                }
            }
        ''', QUrl.fromLocalFile(str(ROOT/'qml/Fixture.qml')))
        engine.rootContext().setContextProperty('swiftName', models.display(str((Path('/models')/models.SWIFT))))
        self.assertTrue(component.isReady(), component.errorString())
        for zoom in (1, 1.65, 2):
            palette = {k: v*zoom if isinstance(v, int) and k != 'line' else v
                       for k, v in appearance.DARK.items()}
            root = component.createWithInitialProperties({'zoom': zoom, 't': palette})
            self.assertIsNotNone(root, component.errorString())
            self.app.processEvents()
            button = root.findChild(QQuickItem, 'modelButton')
            label = button.property('contentItem')
            self.assertTrue(label.property('text').startswith('Qwen 4 Swift · High'))
            self.assertFalse(label.property('truncated'))
            self.assertGreaterEqual(label.width(), label.implicitWidth())
            row = root.findChild(QQuickItem, 'regen1').parentItem()
            copy, regen, info, date = row.childItems()
            row.forceLayout()
            for item in (copy, regen, info):
                self.assertEqual(item.width(), regen.height())
                self.assertEqual(item.height(), regen.height())
                icon = item.property("contentItem")
                bounds = QFontMetricsF(icon.property("font")).tightBoundingRect(icon.property("text"))
                center = icon.y()+icon.baselineOffset()+bounds.center().y()
                self.assertAlmostEqual(center, item.height()/2, delta=1)
            for left, right in zip(row.childItems(), row.childItems()[1:]):
                self.assertEqual(left.y()+left.height()/2, right.y()+right.height()/2)
                self.assertAlmostEqual(right.x()-left.x()-left.width(), palette['gap'], places=5)
            self.assertEqual(date.property('text'), '14:38 18/12/2026')
            root.setProperty('stamp', '2025-02-03T00:07:45.123Z')
            self.assertEqual(date.property('text'), '00:07 03/02/2025')
            root.setProperty('stamp', '')
            self.assertEqual(date.property('text'), '')
