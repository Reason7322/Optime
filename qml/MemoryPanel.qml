import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Sheet {
    id: page
    objectName: "memoryDialog"
    panelWidth: 610
    property int scope: 0
    property var records: []
    property string editing: ""
    function refresh() { records=control.facts(scope) }
    function clear() { editing=""; topic.clear(); fact.text="" }
    onOpened: { scope=win.s.pid; clear(); refresh() }
    Connections {
        target: control
        function onChanged() { if (page.opened) page.refresh() }
    }
    ColumnLayout {
        width: parent.width
        spacing: win.t.gap
        RowLayout {
            Caption { text: "Memory"; font.pixelSize: win.t.size+5*win.zoom; Layout.fillWidth: true }
            Btn {
                text: win.s.cfg.memory==="on" ? "Automatic · On" : "Automatic · Off"
                selected: true
                onClicked: control.action("toggle",{on:win.s.cfg.memory!=="on"})
            }
            Btn { text: "×"; hint: "Close"; onClicked: page.close() }
        }
        Caption {
            Layout.fillWidth: true; color: win.t.muted; font.pixelSize: win.t.size-2*win.zoom
            wrapMode: Text.Wrap
            text: win.runtimeState.memoryStatus+"  ·  "+win.runtimeState.waiting+" pending"
                  +"  ·  "+(win.runtimeState.failed-win.runtimeState.legacy)+" rejected"
                  +(win.runtimeState.legacy ? "  ·  "+win.runtimeState.legacy+" legacy rejected" : "")
                  +(win.runtimeState.issue ? "\n"+win.runtimeState.issue : "")
        }
        RowLayout {
            Btn { text: "Global"; selected: page.scope===0; onClicked: {page.scope=0; page.clear();page.refresh()} }
            Btn {
                visible: !!win.s.pid; selected: page.scope!==0
                text: win.s.project.name || ""; Layout.maximumWidth: page.width*0.5
                onClicked: {page.scope=win.s.pid; page.clear();page.refresh()}
            }
        }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.preferredHeight: Math.max(75,Math.min(260,win.height-415))
            clip: true; model: page.records
            ScrollBar.vertical: ScrollBar {}
            Caption { visible: !list.count; text: "No memories in this scope"; anchors.centerIn: parent; color: win.t.muted }
            delegate: Column {
                required property var modelData
                width: list.width
                RowLayout {
                    width: parent.width
                    Btn {
                        text: modelData.topic+"   ·   "+(modelData.protected ? "protected" : modelData.status)
                        hint: "Edit memory"; alignLeft: true; Layout.fillWidth: true
                        onClicked: {page.editing=modelData.topic;topic.text=modelData.topic;fact.text=modelData.fact}
                    }
                    Btn {
                        text: "History"; typeSize: win.t.size-2*win.zoom
                        onClicked: win.readText(modelData.topic,control.revisions(page.scope,modelData.topic).map(
                            r=>new Date(r.updated*1000).toLocaleString()+" · "+r.status+" · "+(r.source ? "Chat "+r.source : "Manual")+"\n"+r.fact).join("\n\n"))
                    }
                    Btn {
                        text: "Delete"; ink: win.t.danger; typeSize: win.t.size-2*win.zoom
                        onClicked: if (control.action("memory",{scope:page.scope,topic:modelData.topic,fact:"",action:"delete"})) page.clear()
                    }
                }
                Caption { width: parent.width; text: modelData.fact; color: win.t.muted; leftPadding: win.t.padding }
                Item { width: 1; height: win.t.gap }
            }
        }
        Field { id: topic; Layout.fillWidth: true; readOnly: !!page.editing; placeholderText: "Topic" }
        Area { id: fact; Layout.fillWidth: true; Layout.preferredHeight: 78; placeholder: "Fact or preference" }
        RowLayout {
            Btn { text: "New"; onClicked: page.clear() }
            Item { Layout.fillWidth: true }
            Btn {
                text: "Allow updates"
                onClicked: if (control.action("memory",{scope:page.scope,topic:topic.text,fact:fact.text,action:"release"})) page.clear()
            }
            Btn {
                text: "Save & protect"; primary: true
                onClicked: if (control.action("memory",{scope:page.scope,topic:topic.text,fact:fact.text,action:"protect"})) page.clear()
            }
        }
    }
}
