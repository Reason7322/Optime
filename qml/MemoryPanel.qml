import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Sheet {
    id: page
    objectName: "memoryDialog"
    panelWidth: 610
    property int scope: 0
    property var records: []
    property string issue: ""
    property var proposals: []
    property string editing: ""
    height: Math.min(parent.height-40,680*win.zoom)
    property bool advanced: false
    readonly property bool compactSummary: !advanced && height<400*win.zoom
    readonly property bool shortSummary: compactSummary && height<285*win.zoom
    padding: compactSummary ? win.t.gap : win.t.padding*1.6
    property int revision: -1
    property var summary: ({sections:[],updated:0})
    readonly property string savedTime: summary.updated
        ? "Last saved "+Qt.formatDateTime(new Date(summary.updated*1000),"d MMM yyyy · hh:mm")
        : "No saved memories here yet"
    function refresh() {
        issue=control.memory_issue(scope)
        proposals=control.deletion_proposals(scope)
        const current=control.memory_revision(scope)
        if (revision===current) return
        revision=current
        summary=control.memory_summary(scope)
        if (advanced) records=control.facts(scope)
    }
    onAdvancedChanged: if (advanced) records=control.facts(scope)
    function clear() { editing=""; topic.clear(); fact.text="" }
    function choose(pid) {
        scope=pid
        clear()
        request.clear()
        records=[]
        revision=-1
        refresh()
        reader.contentItem.contentY=0
        details.contentItem.contentY=0
    }
    onAboutToShow: { advanced=false; choose(win.s.pid) }
    Connections {
        target: control
        function onChanged() { if (page.opened) page.refresh() }
    }
    ColumnLayout {
        anchors.fill: parent
        spacing: win.t.gap
        RowLayout {
            Caption {
                text: page.advanced ? "Memory details" : "Memory summary"
                font.pixelSize: win.t.size+5*win.zoom
                Layout.fillWidth: true
            }
            Btn {
                objectName: "memoryDetails"
                text: page.advanced ? "Summary" : "Advanced"
                onClicked: page.advanced=!page.advanced
            }
            Btn { text: "×"; hint: "Close"; onClicked: page.close() }
        }
        RowLayout {
            Btn { text: "Global"; selected: page.scope===0; onClicked: page.choose(0) }
            Btn {
                visible: !!win.s.pid; selected: page.scope!==0
                text: win.s.project.name || ""; Layout.maximumWidth: page.width*0.4
                onClicked: page.choose(win.s.pid)
            }
            Item { Layout.fillWidth: true }
            Btn {
                text: win.s.cfg.memory==="on" ? "Automatic · On" : "Automatic · Off"
                selected: true
                onClicked: control.action("toggle",{on:win.s.cfg.memory!=="on"})
            }
        }
        Caption {
            visible: !page.advanced && !page.shortSummary
            Layout.fillWidth: true
            color: win.t.muted
            font.pixelSize: win.t.size-2*win.zoom
            text: page.savedTime
        }
        ScrollView {
            id: reader
            objectName: "summaryReader"
            Layout.bottomMargin: 1.5*win.t.gap
            contentHeight: summaryBody.height+win.t.gap
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            visible: !page.advanced
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            contentWidth: availableWidth
            clip: true
            Column {
                id: summaryBody
                width: reader.availableWidth-14*win.zoom
                spacing: 2.5*win.t.gap
                // Keep metadata and review reachable inside the scrollable
                // region when the fixed rows would crowd out the last line.
                Caption {
                    visible: page.shortSummary
                    width: parent.width
                    color: win.t.muted
                    font.pixelSize: win.t.size-2*win.zoom
                    text: page.savedTime
                }
                Btn {
                    visible: page.shortSummary && page.proposals.length>0
                    text: "Deletions ("+page.proposals.length+")"
                    onClicked: page.advanced=true
                }
                Caption {
                    visible: !page.summary.sections.length
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: "Tell Optime what you’d like it to remember. Your preferences, projects and interests will appear here."
                }
                Repeater {
                    model: page.summary.sections
                    Column {
                        required property var modelData
                        width: parent.width
                        spacing: win.t.gap
                        Caption {
                            text: parent.modelData.title
                            width: parent.width
                            font.pixelSize: win.t.size+2*win.zoom
                            font.weight: Font.Medium
                            wrapMode: Text.Wrap
                        }
                        Caption {
                            width: parent.width
                            wrapMode: Text.Wrap
                            lineHeight: 1.25
                            text: parent.modelData.body
                        }
                    }
                }
            }
        }
        Btn {
            visible: !page.advanced && !page.shortSummary && page.proposals.length>0
            Layout.maximumWidth: page.availableWidth
            text: (page.compactSummary ? "Deletions (" : "Review suggested deletions (")+page.proposals.length+")"
            onClicked: page.advanced=true
        }
        ColumnLayout {
            visible: !page.advanced
            Layout.fillWidth: true
            Caption {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                objectName: "summaryPrompt"
                maximumLineCount: page.compactSummary ? 1 : 3
                text: page.shortSummary && win.preferences.dirty ? "Save Settings first" :
                      page.shortSummary && win.s.cfg.memory==="on" ? "Ask Optime" :
                      win.s.cfg.memory==="on" ? "Ask Optime to remember or correct something in a new chat" :
                                               "Turn on automatic memory to ask for changes."
            }
            RowLayout {
                Field {
                    id: request
                    objectName: "memoryRequest"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    placeholderText: "Remember that I prefer…"
                    onAccepted: if (sendRequest.enabled) sendRequest.clicked()
                }
                Btn {
                    id: sendRequest
                    objectName: "sendMemoryRequest"
                    text: page.width<400*win.zoom ? "Send" : "Send to Optime"; primary: true
                    enabled: !!request.text.trim() && !win.s.busy && !win.s.retry && !win.s.importing &&
                             win.s.cfg.memory==="on" && !win.preferences.dirty
                    onClicked: if (win.requestMemory(request.text,page.scope)) {
                        page.close()
                        win.preferences.close()
                    }
                }
            }
            Caption { visible: win.preferences.dirty && !page.shortSummary; text: "Save or discard Settings changes first."; color: win.t.muted }
        }
        ScrollView {
            id: details
            visible: page.advanced
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                width: details.availableWidth-14*win.zoom
                spacing: win.t.gap
                Caption {
                    Layout.fillWidth: true; color: win.t.muted; font.pixelSize: win.t.size-2*win.zoom
                    wrapMode: Text.Wrap
                    text: win.runtimeState.memoryStatus+" · All chats · "+win.runtimeState.waiting+" pending"
                          +"  ·  "+(win.runtimeState.failed-win.runtimeState.legacy)+" rejected"
                          +(win.runtimeState.legacy ? "  ·  "+win.runtimeState.legacy+" legacy rejected" : "")
                          +(win.runtimeState.deletions ? "  ·  "+win.runtimeState.deletions+" deletion proposal(s)" : "")
                          +(page.issue ? "\n"+page.issue : "")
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
                        width: list.width-12*win.zoom
                        RowLayout {
                            width: parent.width
                            Btn {
                                text: "#"+modelData.id+"  "+modelData.topic+"   ·   "+(modelData.protected ? "protected" : modelData.status)
                                      +"   ·   "+(modelData.origin==="user" ? "user" : modelData.origin==="model" ? "Optime" : modelData.origin==="automatic" ? "automatic" : "legacy")
                                hint: "Edit memory"; alignLeft: true; Layout.fillWidth: true
                                onClicked: {page.editing=modelData.topic;topic.text=modelData.topic;fact.text=modelData.fact}
                            }
                            Btn {
                                text: "History"; typeSize: win.t.size-2*win.zoom
                                onClicked: win.readText("#"+modelData.id,control.revisions(page.scope,modelData.id).map(
                                    r=>new Date(r.updated*1000).toLocaleString()+" · "+r.status+" · "
                                      +(r.origin==="user" ? "User" : r.origin==="model" ? "Optime" : r.origin==="automatic" ? "Automatic" : "Legacy")
                                      +(r.detail && r.detail.basis ? " · "+r.detail.basis : "")+"\n"+r.fact).join("\n\n"))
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
                Column {
                    visible: page.proposals.length>0
                    Layout.fillWidth: true
                    Caption { text: "Deletion proposals (your approval required)"; color: win.t.muted; font.pixelSize: win.t.size-2*win.zoom }
                    Repeater {
                        model: page.proposals
                        delegate: RowLayout {
                            required property var modelData
                            width: parent.width
                            Caption {
                                text: "#"+modelData.mid+" "+modelData.topic+" · "+modelData.reason
                                Layout.fillWidth: true; wrapMode: Text.Wrap
                                font.pixelSize: win.t.size-2*win.zoom
                            }
                            Btn {
                                text: "Approve"; ink: win.t.danger; typeSize: win.t.size-2*win.zoom
                                onClicked: if (control.action("deletion",{id:modelData.id,approve:true})) page.refresh()
                            }
                            Btn {
                                text: "Keep"; typeSize: win.t.size-2*win.zoom
                                onClicked: if (control.action("deletion",{id:modelData.id,approve:false})) page.refresh()
                            }
                        }
                    }
                }
                Field { id: topic; objectName: "memoryTopic"; Layout.fillWidth: true; readOnly: !!page.editing; placeholderText: "Topic" }
                Area { id: fact; objectName: "memoryFact"; Layout.fillWidth: true; Layout.preferredHeight: 78; placeholder: "Fact or preference" }
                RowLayout {
                    Btn { text: "New"; onClicked: page.clear() }
                    Item { Layout.fillWidth: true }
                    Btn {
                        text: "Allow updates"
                        onClicked: if (control.action("memory",{scope:page.scope,topic:topic.text,fact:fact.text,action:"release"})) page.clear()
                    }
                    Btn {
                        objectName: "memoryProtect"; text: "Save & protect"; primary: true
                        onClicked: if (control.action("memory",{scope:page.scope,topic:topic.text,fact:fact.text,action:"protect"})) page.clear()
                    }
                }
            }
        }
    }
}
