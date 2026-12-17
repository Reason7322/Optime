import QtQuick
import QtQuick.Layouts

// Minimal live-activity indicator: one softly pulsing dot plus a single
// human-readable line. Shown only while Optime has work in flight.
RowLayout {
    id: row
    objectName: "activity"
    property string statusText: ""
    property bool pulsing: true
    spacing: win.t.gap*1.3
    Item {
        Layout.alignment: Qt.AlignVCenter
        implicitWidth: 12*win.zoom
        implicitHeight: 12*win.zoom
        Rectangle {
            id: dot
            anchors.centerIn: parent
            width: 7*win.zoom
            height: width
            radius: width/2
            color: win.t.accent
            SequentialAnimation on scale {
                running: row.pulsing
                loops: Animation.Infinite
                NumberAnimation { to: 1.35; duration: 640; easing.type: Easing.InOutSine }
                NumberAnimation { to: 0.75; duration: 640; easing.type: Easing.InOutSine }
            }
            ParallelAnimation on opacity {
                running: row.pulsing
                loops: Animation.Infinite
                NumberAnimation { to: 1; duration: 640; easing.type: Easing.InOutSine }
                NumberAnimation { to: 0.45; duration: 640; easing.type: Easing.InOutSine }
            }
        }
    }
    Caption {
        Layout.alignment: Qt.AlignVCenter
        text: row.statusText
        color: win.t.muted
        font.pixelSize: win.t.size-1*win.zoom
    }
}
