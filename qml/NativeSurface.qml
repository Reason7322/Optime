import QtQuick

// A Rectangle's radius does not clip its children. Pass the inner outline
// to the style renderer and leave the parent's focus/border pixels clear.
Image {
    required property string element
    property bool active: true
    anchors.fill: parent
    anchors.margins: parent.border.width
    readonly property real curve: Math.max(0, parent.radius - anchors.margins)
    source: win.s.glass && active && width>0 && height>0
            ? "image://kvantum/"+element+"/"+curve : ""
    sourceSize: Qt.size(Math.max(1,width),Math.max(1,height))
}
