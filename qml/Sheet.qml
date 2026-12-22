import QtQuick
import QtQuick.Controls.Basic
Popup {
    id: panel
    property int panelWidth: 530
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(parent.width-32,Math.round(panelWidth*win.zoom))
    height: Math.min(parent.height-40,implicitContentHeight+padding*2)
    modal: true
    focus: true
    padding: win.t.padding*1.6
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle {
        radius: win.t.radius*1.6
        // Opaque base under the Kvantum artwork: dialogs stay readable under
        // LiquidGlass while the artwork still paints its glass texture,
        // border and palette on top.
        color: win.t.dialog
        NativeSurface { element: "dialog" }
        border.color: win.t.border
        border.width: win.t.line
    }
    Overlay.modal: Rectangle { color: Qt.rgba(0,0,0,0.52) }
}
