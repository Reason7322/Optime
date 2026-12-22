"""One tray for the lifetime of the existing Quick window."""
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

ASSETS = Path(__file__).resolve().parent / 'packaging'


class Tray(QObject):
    def __init__(self, window, bridge):
        super().__init__(window)
        self.window = window
        self.bridge = bridge
        self.runtime = bridge.runtime
        self.quitting = False
        self.hidden = False
        icon = QIcon.fromTheme('optime-symbolic', QIcon(str(ASSETS/'optime-symbolic.svg')))
        self.icon = QSystemTrayIcon(icon, self)
        self.menu = QMenu()
        self.menu.addAction('Optime').setEnabled(False)
        self.menu.addSeparator()
        self.menu.addAction('Open windowed', self.restore)
        self.menu.addAction('Open fullscreen', lambda: self.restore(True))
        self.menu.addSeparator()
        self.load = self.menu.addMenu('Load model')
        self.unload = self.menu.addAction('Unload model', lambda: self.runtime.action('unload', {}))
        self.menu.addSeparator()
        self.menu.addAction('Quit Optime', self.quit)
        self.entries = None
        self.refresh()
        self.menu.aboutToShow.connect(self.refresh)
        self.load.aboutToShow.connect(self.refresh)
        self.runtime.changed.connect(self.refresh)
        bridge.changed.connect(self.refresh)
        bridge.notice.connect(self.message)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self.activate)
        self.icon.show()
        window.installEventFilter(self)
        self.check = QTimer(self, interval=2000)
        self.check.timeout.connect(self.check_host)

    def refresh(self):
        rt = self.runtime
        self.icon.setToolTip('Optime · ' + rt.status)
        idle = not (rt.working or self.bridge.mid)
        self.unload.setEnabled(idle and rt.manager.owned())
        entries = [(p['path'], rt.profile_label(p), rt.is_loaded(p['path']),
                    rt.can_load(p)) for p in rt.profiles()]
        if self.entries == entries:
            return
        self.entries = entries
        self.load.clear()
        if not entries:
            self.load.addAction('No configured profiles').setEnabled(False)
        for path, label, loaded, enabled in entries:
            action = self.load.addAction(label.replace('&', '&&'))
            action.setCheckable(True)
            action.setChecked(loaded)
            action.setEnabled(enabled)
            action.triggered.connect(lambda checked=False, p=path: self.runtime.choose(p))

    def message(self, text):
        if self.hidden:
            self.icon.showMessage('Optime', text, QSystemTrayIcon.MessageIcon.Information)

    def available(self):
        return self.icon.isVisible() and QSystemTrayIcon.isSystemTrayAvailable()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Close and not self.quitting and self.available():
            event.ignore()
            self.hidden = True
            self.window.hide()
            self.check.start()
            return True
        return False

    def check_host(self):
        if self.hidden and not self.available():
            self.restore()

    def activate(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.restore()

    def restore(self, fullscreen=False):
        self.hidden = False
        self.check.stop()
        if fullscreen:
            self.window.showFullScreen()
        else:
            self.window.showNormal()
        self.window.requestActivate()

    def quit(self):
        # Let Main.qml veto a close during import or an unsaved response.
        if self.hidden:
            self.restore()
        self.quitting = True
        try:
            self.window.close()
        finally:
            self.quitting = False
