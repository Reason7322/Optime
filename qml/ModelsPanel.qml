import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs
Sheet {
    id: panel
    panelWidth: 610
    property string selectedPath: ""
    property bool tuning: false
    property bool advanced: false
    function choose(p) {
        selectedPath=p.path
        port.text=p.port; capacity.text=p.context; moe.text=p.moe
        threads.text=p.threads; gpu.text=p.gpu; tuning=p.reasoning
        endpoint.text="http://127.0.0.1:"+p.port+"/v1"
    }
    function profile() {
        return {path:selectedPath,port:Number(port.text),context:Number(capacity.text),
                moe:Number(moe.text),threads:Number(threads.text),gpu:Number(gpu.text),reasoning:tuning}
    }
    onOpened: {
        if (!selectedPath && win.runtimeState.profiles.length) choose(win.runtimeState.profiles[0])
        endpoint.text=win.s.cfg.endpoint
    }
    FileDialog {
        id: file
        nameFilters: ["GGUF files (*.gguf)"]
        onAccepted: {
            let path=api.localPath(selectedFile)
            if (control.action("add",{path:path})) panel.choose(win.runtimeState.profiles.find(p=>p.path===path))
        }
    }
    FolderDialog {
        id: folder
        onAccepted: control.action("add",{path:api.localPath(selectedFolder)})
    }
    contentItem: ScrollView {
        // Keep the thumb draggable without painting it on hover or scroll.
        ScrollBar.vertical.opacity: 0
        implicitHeight: form.implicitHeight
        clip: true; contentWidth: availableWidth
        ColumnLayout {
            id: form
            width: parent.width
            spacing: win.t.gap*1.5
            RowLayout {
                Caption { text: "Local models"; font.pixelSize: win.t.size+5*win.zoom; Layout.fillWidth: true }
                Btn { text: "＋ GGUF"; selected: true; onClicked: file.open() }
                Btn { text: "Folder…"; selected: true; onClicked: folder.open() }
                Btn { text: "×"; hint: "Close"; onClicked: panel.close() }
            }
            Caption {
                Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone
                text: win.runtimeState.status; color: win.t.accent
            }
            Repeater {
                model: win.runtimeState.profiles
                Btn {
                    required property var modelData
                    Layout.fillWidth: true; alignLeft: true
                    text: modelData.path.split("/").pop()
                    hint: modelData.path
                    selected: panel.selectedPath===modelData.path
                    onClicked: panel.choose(modelData)
                }
            }
            Caption { visible: !win.runtimeState.profiles.length; text: "Add a local GGUF or connect below."; color: win.t.muted }
            GridLayout {
                columns: 2; visible: panel.advanced
                Caption { text: "Server port" }
                Field { objectName: "modelPort"; id: port; Layout.fillWidth: true }
                Caption { text: "Context tokens" }
                Field { objectName: "modelCapacity"; id: capacity; Layout.fillWidth: true }
                Caption { text: "CPU threads" }
                Field { id: threads; Layout.fillWidth: true }
                Caption { text: "CPU MoE layers" }
                Field { id: moe; Layout.fillWidth: true }
                Caption { text: "GPU layers" }
                Field { id: gpu; Layout.fillWidth: true }
                Btn { text: panel.tuning ? "Qwen tuning · On" : "Qwen tuning · Off"; onClicked: panel.tuning=!panel.tuning }
                Btn { objectName: "saveProfile"; text: "Save profile"; selected: true; onClicked: if (control.action("save",panel.profile())) panel.advanced=false }
            }
            RowLayout {
                Btn { objectName: "parameters"; text: panel.advanced ? "Hide parameters" : "Parameters"; enabled: !!panel.selectedPath; onClicked: panel.advanced=!panel.advanced }
                Item { Layout.fillWidth: true }
                Btn {
                    objectName: "unloadModel"
                    text: win.runtimeState.working ? "Cancel load" : "Unload"
                    enabled: win.runtimeState.owned || win.runtimeState.status.startsWith("Loading")
                    onClicked: control.action(win.runtimeState.working ? "cancel":"unload",{})
                }
                Btn {
                    objectName: "loadModel"
                    primary: true; text: "Load"
                    enabled: !!panel.selectedPath && !win.runtimeState.owned && !win.runtimeState.working
                    onClicked: control.action("load",panel.profile())
                }
            }
            Rectangle { Layout.fillWidth: true; height: win.t.line; color: win.t.border }
            Caption { text: "Connect to an existing server"; Layout.fillWidth: true }
            RowLayout {
                Field { id: endpoint; Layout.fillWidth: true; placeholderText: "Loopback API base" }
                Btn { objectName: "connect"; text: "Connect"; selected: true; enabled: !win.runtimeState.working; onClicked: control.action("connect",{endpoint:endpoint.text}) }
            }
            Caption { text: "External servers stay running when Optime closes."; color: win.t.muted; Layout.fillWidth: true; font.pixelSize: win.t.size-2*win.zoom }
        }
    }
}
