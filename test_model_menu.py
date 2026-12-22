"""Model dropdown contents and dialog surface opacity under LiquidGlass.

The dropdown must offer only model choice and reasoning effort — no
general settings shortcut — and shared Sheet dialogs must
keep an opaque base under the Kvantum artwork so LiquidGlass stays
readable without flattening the glass artwork itself.
"""
import os
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import QObject, QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from bridge import Bridge
from library import Library

QML = Path(__file__).resolve().parent/'qml'

# Mirrors native.Glass.tokens for the installed LiquidGlass Kvantum theme:
# translucent base/sidebar, opaque window/dialog color, smoked-glass artwork.
GLASS = dict(bg='transparent', sidebar='#B8343e44', surface='#B8343e44',
             dialog='#FF232627', menu='#FF2b3338', text='#FFfcfcfc',
             bubble='#B8343e44', code='#FF232627', border='#FF46545c',
             hover='#FF46535b', selected='#FF46545c', active='#FF2b3338',
             accent='#FF3daee9', onAccent='#FF141618', disabled='#FF627179')


class UiFixture(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        self.app = QGuiApplication.instance() or QGuiApplication([])
        if self.app.platformName() != 'offscreen':
            self.skipTest('Requires offscreen Qt')

    def build(self, api, body):
        # The engine owns the created window; keep both referenced for the
        # whole test or garbage collection destroys the window mid-assert.
        engine = QQmlEngine()
        self._keep = getattr(self, '_keep', [])
        self._keep.append(engine)
        engine.rootContext().setContextProperty('api', api)
        component = QQmlComponent(engine)
        self._keep.append(component)
        component.setData(body.encode(), QUrl.fromLocalFile(str(QML/'Fixture.qml')))
        self.assertTrue(component.isReady(), component.errorString())
        win = component.create()
        self.assertIsInstance(win, QQuickWindow)
        win.show()
        QTest.qWait(80)
        self.addCleanup(win.destroy)
        return win

    def item(self, win, name):
        pending = [win.contentItem()]
        while pending:
            child = pending.pop()
            if child.objectName() == name:
                return child
            pending.extend(child.childItems())
        self.fail(name)

    def exists(self, win, name):
        pending = [win.contentItem()]
        while pending:
            child = pending.pop()
            if child.objectName() == name:
                return True
            pending.extend(child.childItems())
        return False

    def click(self, win, name):
        button = self.item(win, name)
        self.assertTrue(button.isVisible(), name)
        point = button.mapToScene(QPointF(button.width()/2, button.height()/2))
        QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, point.toPoint())
        QTest.qWait(50)


class ModelMenuTests(UiFixture):
    FIXTURE = '''
        import QtQuick
        import QtQuick.Controls.Basic
        import QtQuick.Layouts
        ApplicationWindow {
            id: win
            width: 900; height: 700
            property var s: api.state()
            property var t: s.palette
            property real zoom: 1
            Item {
                id: anchor
                objectName: "menuAnchor"
                width: 120; height: 32
                Btn { anchors.fill: parent; text: "model"; onClicked: menu.openFrom(anchor) }
            }
            ModelMenu { id: menu }
        }
    '''

    def test_dropdown_contents_and_effort(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp))
            self.addCleanup(lib.close)
            api = Bridge(lib, Path(tmp)/'themes')
            endpoint = lib.settings()['endpoint']
            lib.save(model='First')
            api.advertised[endpoint] = ['First', 'Second']
            api.caps[endpoint] = dict(supports_reasoning_effort=True,
                                      reasoning_effort_levels=['low', 'high'])
            win = self.build(api, self.FIXTURE)
            self.click(win, 'menuAnchor')
            menu = win.findChild(QObject, 'modelMenu')
            self.assertIsNotNone(menu)
            self.assertTrue(menu.property('visible'))
            # Only models and effort controls remain: no settings shortcut,
            # no model-management shortcut in the dropdown.
            self.assertFalse(self.exists(win, 'modelSettings'))
            self.assertFalse(self.exists(win, 'manageModels'))
            # Models keep their selection and availability indication.
            self.assertEqual(self.item(win, 'modelOpt0').property('text'), 'First')
            self.assertTrue(self.item(win, 'modelOpt0').property('selected'))
            self.assertEqual(self.item(win, 'modelOpt1').property('text'), 'Second')
            self.assertEqual(self.item(win, 'modelOpt1').property('status'), 'Available')
            # Only levels the backend advertises are offered, plus an honest Off.
            self.assertFalse(self.exists(win, 'effortXhigh'))
            self.assertTrue(self.item(win, 'effortOff').isVisible())
            self.assertTrue(self.item(win, 'effortLow').isVisible())
            self.assertTrue(self.item(win, 'effortHigh').isVisible())
            # Changing effort persists to the inference settings without
            # touching the conversation and highlights the new selection.
            cid, mid, _ = lib.start(0, 0, 'Question')
            lib.finish(mid, 'Answer', '', 'complete')
            history = lib.history(cid)
            self.click(win, 'effortHigh')
            self.assertEqual(lib.settings()['reasoning'], 'high')
            self.assertTrue(self.item(win, 'effortHigh').property('selected'))
            self.assertFalse(self.item(win, 'effortLow').property('selected'))
            self.assertEqual(lib.history(cid), history)
            # Model choice still works and closes the dropdown.
            self.click(win, 'modelOpt1')
            self.assertEqual(lib.settings()['model'], 'Second')
            self.assertFalse(menu.property('visible'))

    def test_shared_button_hover_focus_and_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp))
            self.addCleanup(lib.close)
            api = Bridge(lib, Path(tmp)/'themes', glass=GLASS)
            for theme in ('Dark','Light','LiquidGlass'):
                self.assertTrue(api.act('theme',dict(value=theme)))
                win = self.build(api, self.FIXTURE)
                button = self.item(win,'menuAnchor').childItems()[0]
                background = button.property('background')
                QTest.mouseMove(win, QPointF(400,400).toPoint())
                QTest.qWait(20)
                self.assertEqual(background.property('color').alpha(),0)
                QTest.mouseMove(win, QPointF(48,15).toPoint())
                QTest.qWait(20)
                self.assertTrue(button.property('hovered'))
                self.assertIn(background.property('color').alpha(),range(8,17))
                button.forceActiveFocus(Qt.TabFocusReason)
                self.assertTrue(button.property('visualFocus'))
                button.setProperty('selected',True)
                self.assertEqual(background.property('color'), QColor(api.state()['palette']['selected']))
                button.setEnabled(False)
                self.assertEqual(background.property('color').alpha(),0)
                win.hide()

    def test_keyboard_selection_and_effort_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp))
            self.addCleanup(lib.close)
            api = Bridge(lib, Path(tmp)/'themes')
            endpoint = lib.settings()['endpoint']
            lib.save(model='First')
            api.advertised[endpoint] = ['First','Second']
            api.caps[endpoint] = dict(supports_reasoning_effort=True,
                                      reasoning_effort_levels=['low','future'])
            win = self.build(api, self.FIXTURE)
            self.click(win, 'menuAnchor')
            self.assertTrue(self.item(win,'effortAuto').property('selected'))
            self.assertFalse(self.exists(win,'effortFuture'))
            self.click(win,'effortLow')
            self.assertTrue(self.item(win,'effortLow').property('selected'))
            self.assertIsNone(api.runtime.worker)
            _,_,payload = lib.start(0,0,'Question')
            self.assertEqual(payload['chat_template_kwargs'], {'reasoning_effort':'low'})
            QTest.keyClick(win,Qt.Key_Escape)
            self.click(win,'menuAnchor')
            QTest.keyClick(win,Qt.Key_Down)
            QTest.keyClick(win,Qt.Key_Return)
            QTest.qWait(40)
            self.assertEqual(lib.settings()['model'],'Second')

    def test_unsupported_backend_hides_effort_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp))
            self.addCleanup(lib.close)
            api = Bridge(lib, Path(tmp)/'themes')
            endpoint = lib.settings()['endpoint']
            api.caps[endpoint] = dict(supports_reasoning_effort=False,
                                      reasoning_effort_levels=[])
            win = self.build(api, self.FIXTURE)
            self.click(win, 'menuAnchor')
            self.assertIsNotNone(win.findChild(QObject, 'modelMenu'))
            # The effort section is present but hidden when the backend
            # advertises no reasoning levels.
            self.assertFalse(self.item(win, 'effortOff').isVisible())
            self.assertFalse(self.exists(win, 'effortHigh'))


class SheetSurfaceTests(UiFixture):
    FIXTURE = '''
        import QtQuick
        import QtQuick.Controls.Basic
        import QtQuick.Layouts
        ApplicationWindow {
            id: win
            width: 900; height: 700
            property var s: api.state()
            property var t: s.palette
            property real zoom: 1
            Item {
                anchors.fill: parent
                Sheet {
                    id: sheet
                    objectName: "sheetUnderTest"
                    visible: true
                    contentItem: Item { implicitWidth: 200; implicitHeight: 160 }
                }
            }
        }
    '''

    def sheet_background(self, api, theme):
        self.assertTrue(api.act('theme', dict(value=theme)))
        win = self.build(api, self.FIXTURE)
        sheet = win.findChild(QObject, 'sheetUnderTest')
        self.assertIsNotNone(sheet)
        QTest.qWait(50)
        background = sheet.property('background')
        self.assertIsNotNone(background)
        return api.state()['palette'], background

    def assert_surface(self, palette, background):
        expected = QColor(palette['dialog'])
        color = background.property('color')
        # Fully opaque base under every theme, matching the palette hue.
        self.assertEqual(color.alpha(), 255)
        self.assertEqual((color.red(), color.green(), color.blue()),
                         (expected.red(), expected.green(), expected.blue()))
        # LiquidGlass character survives: the Kvantum artwork surface is
        # still painted on top of the opaque base.
        self.assertTrue(any('NativeSurface' in child.metaObject().className()
                            for child in background.childItems()))

    def test_opaque_under_liquidglass(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp))
            self.addCleanup(lib.close)
            api = Bridge(lib, Path(tmp)/'themes', glass=GLASS)
            self.assertTrue(api.act('theme', dict(value='LiquidGlass')))
            self.assertTrue(api.state()['glass'])
            self.assert_surface(*self.sheet_background(api, 'LiquidGlass'))

    def test_dark_and_light_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp))
            self.addCleanup(lib.close)
            api = Bridge(lib, Path(tmp)/'themes', glass=GLASS)
            for theme, dialog in [('Dark', '#232220'), ('Light', '#fbfaf8')]:
                with self.subTest(theme=theme):
                    palette, background = self.sheet_background(api, theme)
                    self.assertEqual(palette['dialog'], dialog)
                    self.assert_surface(palette, background)


if __name__ == '__main__':
    unittest.main()
