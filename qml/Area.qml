import QtQuick
import QtQuick.Controls.Basic
ScrollView {
    id: view
    implicitWidth: 200*win.zoom
    property alias text: editor.text
    property alias placeholder: editor.placeholderText
    property alias editor: editor
    property alias readOnly: editor.readOnly
    contentWidth: availableWidth
    clip: true
    background: Rectangle {
        color: win.t.surface
        radius: win.t.radius
        border.width: editor.activeFocus ? 2 : win.t.line
        border.color: editor.activeFocus ? win.t.accent : win.t.border
    }
    TextArea {
        transform: GlyphOffset {}
        id: editor
        textFormat: TextEdit.PlainText
        color: win.t.text
        placeholderTextColor: win.t.muted
        font.family: win.t.font
        font.pixelSize: win.t.size
        padding: win.t.padding
        selectByMouse: true
        wrapMode: TextEdit.Wrap
        background: null
        Accessible.name: placeholderText
    }
}
