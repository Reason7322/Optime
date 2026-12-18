import QtQuick
Text {
    color: win.t.text
    font.family: win.t.font
    font.hintingPreference: wrapMode===Text.NoWrap ? Font.PreferFullHinting : Font.PreferDefaultHinting
    transform: GlyphOffset {}
    font.pixelSize: win.t.size
    textFormat: Text.PlainText
    elide: Text.ElideRight
    verticalAlignment: Text.AlignVCenter
}
