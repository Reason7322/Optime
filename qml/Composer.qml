import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Rectangle {
    id: composer
    property alias input: input
    radius: Math.min(height/2,win.t.radius*2.7)
    color: win.t.surface
    border.color: input.activeFocus ? win.t.disabled : win.t.border
    border.width: win.t.line
    height: Math.max(56,Math.min(input.contentHeight+win.t.padding*2,156))
    RowLayout {
        anchors.fill: parent
        anchors.margins: win.t.gap
        spacing: win.t.gap
        Btn {
            text: "＋"; typeSize: 20; hint: "Chat options"
            onClicked: win.context(win.s.cid ? Object.assign({kind:"chat"},win.s.chat) : {kind:"new"},this)
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            TextArea {
                id: input
                objectName: "composer"
                color: win.t.text
                font.family: win.t.font
                font.pixelSize: win.t.size
                verticalAlignment: TextEdit.AlignVCenter
                placeholderText: win.s.pid && !win.s.cid ? "New chat in "+win.s.project.name : "Ask anything"
                placeholderTextColor: win.t.muted
                Accessible.name: "Message"
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
                selectByMouse: true
                background: null
                Keys.onPressed: event => {
                    if ((event.key===Qt.Key_Return || event.key===Qt.Key_Enter) && !(event.modifiers & Qt.ShiftModifier) && !input.inputMethodComposing) {
                        event.accepted=true
                        if (!win.s.busy && text.trim()) win.send(text,0)
                    }
                }
            }
        }
        Btn {
            Layout.maximumWidth: Math.min(160,composer.width*0.26)
            visible: composer.width>370
            text: win.s.cfg.model+"  ⌄"
            ink: win.t.muted
            hint: "Model and generation settings"
            onClicked: win.preferences.open()
        }
        Btn {
            objectName: "submit"
            text: win.s.retry ? "↻" : win.s.busy ? "■" : "↑"
            typeSize: 21
            hint: win.s.retry ? "Retry save" : win.s.busy ? "Stop generating" : "Send"
            primary: true
            rounding: height/2
            enabled: win.s.busy || !!input.text.trim()
            onClicked: win.s.retry ? api.act("retry",{}) : win.s.busy ? api.act("stop",{}) : win.send(input.text,0)
        }
    }
}
