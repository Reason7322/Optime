import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: section
    property alias title: toggle.text
    property alias key: toggle.objectName
    property bool expanded: false
    default property alias childrenInSection: body.data
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    spacing: win.t.gap
    Btn {
        id: toggle
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        alignLeft: true
        selected: true
        rightPadding: 32*win.zoom
        Accessible.expanded: section.expanded
        onClicked: section.expanded=!section.expanded
        Caption {
            anchors.right: parent.right
            anchors.rightMargin: win.t.padding
            anchors.verticalCenter: parent.verticalCenter
            color: win.t.accent
            text: section.expanded ? "−" : "+"
        }
    }
    ColumnLayout {
        id: body
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        visible: section.expanded
        spacing: win.t.gap
        Layout.bottomMargin: win.t.padding
    }
}
