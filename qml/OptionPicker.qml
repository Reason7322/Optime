import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ComboBox {
    id: picker
    property string value: ""
    property bool invalid: false
    property string emptyLabel: "Server default"
    signal chosen(string choice)
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    implicitHeight: 34*win.zoom
    currentIndex: model ? model.indexOf(value) : -1
    onActivated: index => chosen(model[index])
    padding: 8*win.zoom
    rightPadding: 28*win.zoom
    indicator: Caption {
        text: "⌄"
        anchors.right: parent.right
        anchors.rightMargin: 10*win.zoom
        anchors.verticalCenter: parent.verticalCenter
    }
    contentItem: Caption { text: picker.value || picker.emptyLabel }
    background: Rectangle {
        color: win.t.surface
        radius: win.t.radius
        border.width: picker.visualFocus ? 2 : win.t.line
        border.color: picker.invalid ? win.t.danger : picker.visualFocus ? win.t.accent : win.t.border
    }
    delegate: Btn {
        required property int index
        required property string modelData
        width: ListView.view.width
        text: modelData || picker.emptyLabel
        alignLeft: true
        selected: picker.highlightedIndex===index
        ink: picker.value===modelData ? win.t.accent : win.t.text
    }
    popup: Popup {
        y: picker.height+2
        width: picker.width
        padding: 4*win.zoom
        margins: 8*win.zoom
        implicitHeight: Math.min(contentItem.implicitHeight+2*padding,win.height-32*win.zoom,300*win.zoom)
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: picker.popup.visible ? picker.delegateModel : null
            currentIndex: picker.highlightedIndex
            ScrollBar.vertical: ScrollBar {}
        }
        background: Rectangle { radius: win.t.radius; color: win.t.dialog; border.color: win.t.border }
    }
}
