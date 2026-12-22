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
    property int fileHeight: win.attachedFiles.length ? Math.round(44*win.zoom) : 0
    height: fileHeight+Math.max(Math.round(56*win.zoom),Math.min(input.contentHeight+win.t.padding*2,Math.round(156*win.zoom)))
    ListView {
        id: chips
        x: win.t.padding; y: win.t.gap
        width: parent.width-2*x; height: composer.fileHeight
        orientation: ListView.Horizontal
        clip: true
        model: win.attachedFiles
        spacing: win.t.gap
        ScrollBar.horizontal: ScrollBar {}
        delegate: Btn {
            required property var modelData
            required property int index
            objectName: "removeFile"+index
            text: modelData.name+" · "+win.formattedSize(modelData.size)+"  ×"
            hint: "Remove "+modelData.name
            selected: true
            onClicked: api.act("remove",{id:index})
        }
    }
    RowLayout {
        anchors.topMargin: composer.fileHeight+win.t.gap
        anchors.fill: parent
        anchors.margins: win.t.gap
        spacing: win.t.gap
        Btn {
            objectName: "plus"; text: "＋"; typeSize: 20*win.zoom; hint: "Chat options"
            onClicked: win.context({kind:"composer"},this)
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
                placeholderText: win.s.pid && !win.s.cid ? (composer.width<320*win.zoom ? "New chat" : "New chat in "+win.s.project.name) : "Ask anything"
                placeholderTextColor: win.t.muted
                Accessible.name: "Message"
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
                selectByMouse: true
                background: null
                Keys.onPressed: event => {
                    if ((event.key===Qt.Key_Return || event.key===Qt.Key_Enter) && !(event.modifiers & Qt.ShiftModifier) && !input.inputMethodComposing) {
                        event.accepted=true
                        if (!win.s.busy && (text.trim() || win.attachedFiles.length)) win.send(text,0)
                    }
                }
            }
        }
        Btn {
            Layout.maximumWidth: composer.width*0.4
            visible: composer.width>370*(win.s.pid && !win.s.cid ? win.zoom : 1)
            objectName: "modelButton"
            text: win.runtimeState?.working ? win.runtimeState.status :
                  win.s.cfg.name+(win.effortLabel() ? " · "+win.effortLabel() : "")+"  ⌄"
            ink: win.t.muted
            hint: win.modelMenu?.visible ? "" : "Choose model and reasoning effort"
            onClicked: win.modelMenu.openFrom(this)
        }
        Btn {
            objectName: "submit"
            text: win.s.retry ? "↻" : win.s.busy ? "■" : "↑"
            typeSize: 21*win.zoom
            hint: win.s.retry ? "Retry save" : win.s.busy ? "Stop generating" : "Send"
            primary: true
            rounding: height/2
            enabled: win.s.busy || !!input.text.trim() || !!win.attachedFiles.length
            onClicked: win.s.retry ? api.act("retry",{}) : win.s.busy ? api.act("stop",{}) : win.send(input.text,0)
        }
    }
}
