import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Sheet {
    id: review
    objectName: "toolReview"
    property string token
    property string titleText
    property string detailText
    property bool webRequest: false
    panelWidth: 680
    closePolicy: Popup.CloseOnEscape
    onClosed: api.decide(token,false)
    // Allow once is the default action when pressing Enter.
    onOpened: Qt.callLater(() => approveBtn.forceActiveFocus())
    contentItem: ColumnLayout {
        spacing: win.t.gap
        Caption { text: review.titleText; font.pixelSize: win.t.size+4*win.zoom }
        Caption {
            Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone
            text: "Check the exact request below. Deny unexpected changes or disclosure of private data."
        }
        ScrollView {
            Layout.fillWidth: true; Layout.fillHeight: true
            Layout.preferredHeight: Math.min(350*win.zoom,win.height*0.45)
            clip: true
            TextArea {
                id: toolDetail
                objectName: "toolPreview"
                textFormat: TextEdit.PlainText
                readOnly: true; selectByMouse: true; wrapMode: TextEdit.WrapAnywhere
                color: win.t.text; font.pixelSize: win.t.size
                text: review.detailText
                onTextChanged: cursorPosition=0
                background: Rectangle { color: win.t.surface }
            }
        }
        RowLayout {
            Item { Layout.fillWidth: true }
            Btn { objectName: "denyOnce"; text: "Deny"; onClicked: review.close() }
            Btn {
                id: approveBtn
                objectName: "approveOnce"; text: "Allow once"
                onClicked: { api.decide(review.token,true); review.close() }
            }
            Btn {
                objectName: "allowAllChat"; text: "Allow all in this chat"
                visible: review.webRequest
                hint: "Approve web searches and page reads in this chat until Optime closes"
                onClicked: { api.decideAll(review.token); review.close() }
            }
        }
    }
}
