import QtQuick
import QtQuick.Controls.Basic
TextField {
    transform: GlyphOffset {}
    color: win.t.text
    placeholderTextColor: win.t.muted
    selectionColor: win.t.accent
    selectedTextColor: win.t.onAccent
    font.family: win.t.font
    font.hintingPreference: Font.PreferFullHinting
    font.pixelSize: win.t.size
    padding: win.t.padding
    selectByMouse: true
    Accessible.name: placeholderText
    background: Rectangle {
        color: win.t.surface
        radius: win.t.radius
        border.width: parent.activeFocus ? 2 : win.t.line
        border.color: parent.activeFocus ? win.t.accent : win.t.border
    }
}
