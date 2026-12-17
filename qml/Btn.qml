import QtQuick
import QtQuick.Controls.Basic
Button {
    id: b
    property string hint: ""
    property bool rowHovered: hovered
    property bool selected: false
    property bool primary: false
    property color ink: primary ? win.t.onAccent : win.t.text
    property int typeSize: win.t.size
    property bool alignLeft: false
    property int rounding: win.t.radius
    implicitHeight: Math.max(36*win.zoom,typeSize+win.t.padding*1.6)
    implicitWidth: Math.max(implicitHeight,Math.ceil(contentItem.implicitWidth)+2*padding+4)
    padding: win.t.padding*0.75
    hoverEnabled: true
    Accessible.name: hint || text
    contentItem: Caption {
        text: b.text
        font.pixelSize: b.typeSize
        horizontalAlignment: b.alignLeft ? Text.AlignLeft : Text.AlignHCenter
        color: !b.enabled ? win.t.disabled : b.ink
    }
    background: Rectangle {
        radius: b.rounding
        color: b.down ? win.t.active : b.primary && b.enabled ? win.t.accent :
               b.selected ? win.t.selected : b.rowHovered ? win.t.hover : "transparent"
        Image {
            anchors.fill: parent
            source: win.s.glass && (b.primary || b.selected) ? "image://kvantum/button" : ""
            sourceSize: Qt.size(Math.max(1,width),Math.max(1,height))
        }
        border.width: b.visualFocus ? 2 : win.s.glass && b.selected ? 1 : 0
        border.color: win.t.accent
    }
    ToolTip.visible: hovered && !!hint
    ToolTip.delay: 550
    ToolTip.text: hint
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
