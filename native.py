"""Render installed Kvantum artwork synchronously on the GUI thread."""
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QRectF, QSettings, QStandardPaths, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPalette
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtWidgets import (QDialog, QPushButton, QStyle, QStyleFactory,
                               QStyleOptionButton, QWidget)


def installed():
    root=Path(QStandardPaths.writableLocation(QStandardPaths.GenericConfigLocation))/'Kvantum'
    config=QSettings(str(root/'kvantum.kvconfig'),QSettings.IniFormat)
    if config.value('theme')!='LiquidGlass' or not all(
            (root/'LiquidGlass'/('LiquidGlass.'+ext)).is_file() for ext in ('svg','kvconfig')):
        return None
    # AppRun confines Qt to bundled plugins. Only discover a system style
    # during this lookup. Qt's factory checks plugin ABI compatibility.
    paths=QCoreApplication.libraryPaths()
    try:
        for directory in ('/usr/lib64/qt6/plugins','/usr/lib/qt6/plugins',
                          '/usr/lib/x86_64-linux-gnu/qt6/plugins'):
            if (Path(directory)/'styles/libkvantum.so').is_file():
                QCoreApplication.addLibraryPath(directory)
        style=QStyleFactory.create('kvantum')
    finally:
        QCoreApplication.setLibraryPaths(paths)
    if style:
        return Glass(style)
    return None


class Glass(QQuickImageProvider):
    def __init__(self,style):
        super().__init__(QQuickImageProvider.Image)
        self.style=style
        p=style.standardPalette()
        style.polish(p)
        self.widgets={'window':QWidget(),'dialog':QDialog(),'button':QPushButton()}
        for w in self.widgets.values():
            w.setStyle(style)
            w.setPalette(p)
            w.setAttribute(Qt.WA_TranslucentBackground)
            w.ensurePolished()
        color=lambda brush: brush.color().name(QColor.HexArgb)
        base=color(p.base())
        self.tokens=dict(bg='transparent',sidebar=base,surface=base,dialog=color(p.window()),
                         menu=color(p.button()),text=color(p.windowText()),bubble=base,
                         code=color(p.window()),border=color(p.mid()),hover=color(p.light()),
                         selected=color(p.mid()),active=color(p.button()),accent=color(p.highlight()),
                         onAccent=color(p.highlightedText()),disabled=p.color(QPalette.Disabled,QPalette.Text).name())

    def requestImage(self,key,size,requestedSize):
        key,_,radius=key.partition('/')
        w=self.widgets[key]
        w.resize(requestedSize if requestedSize.isValid() else w.sizeHint().expandedTo(w.size()))
        image=QImage(w.size(),QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        option=QStyleOptionButton()
        option.initFrom(w)
        with QPainter(image) as painter:
            if key=='button':
                self.style.drawControl(QStyle.CE_PushButtonBevel,option,painter,w)
            else:
                self.style.drawPrimitive(QStyle.PE_Widget,option,painter,w)
        # Clear the four outside corners after the style has painted. This
        # also covers styles which replace the painter's clip internally.
        if radius and float(radius)>0:
            rect=QRectF(image.rect())
            r=min(float(radius),rect.width()/2,rect.height()/2)
            corners=QPainterPath()
            corners.addRect(rect)
            corners.addRoundedRect(rect,r,r)
            with QPainter(image) as painter:
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setCompositionMode(QPainter.CompositionMode_Clear)
                painter.fillPath(corners,Qt.black)
        size.setWidth(image.width())
        size.setHeight(image.height())
        return image
