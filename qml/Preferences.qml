import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Sheet {
    id: panel
    objectName: "preferences"
    property var choices: []
    property bool advanced: false
    onAboutToShow: {
        advanced=false
        scroll.contentItem.contentY=0
        endpoint.text=win.s.cfg.endpoint
        modelName.text=win.s.cfg.model
        temperature.text=win.s.cfg.temperature
        tokens.text=win.s.cfg.max_tokens
        instructions.text=win.s.cfg.prompt
        warnings.text=win.s.cfg.warnings
        capacity.text=win.s.cfg.capacity
        choices=[]
    }
    Connections {
        target: api
        function onDiscovered(url,names) { if (url===endpoint.text) panel.choices=names }
    }
    contentItem: ScrollView {
        id: scroll
        implicitHeight: form.implicitHeight
        clip: true; contentWidth: availableWidth
        ColumnLayout {
            id: form
            width: parent.width
            spacing: win.t.gap*1.4
            RowLayout {
                Caption { text: "Settings"; font.pixelSize: win.t.size+6*win.zoom; font.bold: true; Layout.fillWidth: true }
                Btn { text: "×"; hint: "Close"; onClicked: panel.close() }
            }
            Caption { text: "Appearance"; color: win.t.muted }
            Flow {
                Layout.fillWidth: true
                spacing: win.t.gap
                Repeater {
                    model: win.s.themes
                    Btn { required property string modelData; objectName: "theme"+modelData; text: modelData; selected: win.s.cfg.theme===text; onClicked: api.act("theme",{value:text}) }
                }
                Btn { text: "↻ Reload"; onClicked: api.act("theme",{value:win.s.cfg.theme}) }
            }
            Caption {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                visible: win.s.cfg.theme==="LiquidGlass" && !win.s.glassAvailable
                text: "LiquidGlass is unavailable. Using Dark until the Kvantum theme is available."
            }
            Caption { text: "Models"; color: win.t.muted }
            Btn { objectName: "localModels"; text: "Manage local models"; selected: true; onClicked: {panel.close();win.modelsPage.open()} }
            Caption { text: "Memory"; color: win.t.muted }
            Btn { objectName: "memory"; text: "Manage what Optime remembers"; selected: true; onClicked: win.memories.open() }
            Btn {
                objectName: "advancedBtn"
                text: panel.advanced ? "▾  Advanced" : "▸  Advanced"
                ink: win.t.muted
                onClicked: panel.advanced=!panel.advanced
            }
            ColumnLayout {
                visible: panel.advanced
                Layout.fillWidth: true
                spacing: win.t.gap
                Btn { objectName: "workspace"; text: "Filesystem access"; selected: true; onClicked: win.workspacePage.open() }
                Caption { text: "Default instructions outside projects"; Layout.fillWidth: true }
                Area { id: instructions; Layout.fillWidth: true; Layout.preferredHeight: Math.round(90*win.zoom); placeholder: "How should the assistant respond?" }
                Caption { text: "API base · raw backend model ID"; color: win.t.muted }
                Field { id: endpoint; Layout.fillWidth: true; placeholderText: "http://127.0.0.1:8080/v1"; onTextChanged: panel.choices=[] }
                RowLayout {
                    Field { id: modelName; Layout.fillWidth: true; placeholderText: "Model ID" }
                    Btn { text: "Discover"; selected: true; onClicked: api.act("discover",{value:endpoint.text}) }
                }
                Repeater {
                    model: panel.choices
                    Btn { required property string modelData; text: modelData; Layout.fillWidth: true; alignLeft: true; onClicked: {modelName.text=text; panel.choices=[]} }
                }
                Caption { text: "Generation · leave blank for server defaults"; color: win.t.muted; Layout.fillWidth: true }
                RowLayout {
                    Field { id: temperature; Layout.fillWidth: true; placeholderText: "Temperature (0–2)" }
                    Field { id: tokens; Layout.fillWidth: true; placeholderText: "Max output tokens" }
                }
                Caption { text: "Context · fallback capacity and warning percentages"; Layout.fillWidth: true; color: win.t.muted }
                RowLayout {
                    Field { id: capacity; Layout.fillWidth: true; placeholderText: "Auto-detect" }
                    Field { id: warnings; Layout.fillWidth: true; placeholderText: "75,90,95" }
                }
                TextEdit {
                    Layout.fillWidth: true
                    readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
                    color: win.t.muted; font.pixelSize: win.t.size-2*win.zoom
                    text: "JSON themes in "+win.s.directory+(win.s.themeErrors ? "\n"+win.s.themeErrors : "")
                }
            }
            RowLayout {
                visible: panel.advanced || instructions.text!==win.s.cfg.prompt
                         || endpoint.text!==win.s.cfg.endpoint || modelName.text!==win.s.cfg.model
                         || temperature.text!==win.s.cfg.temperature || tokens.text!==win.s.cfg.max_tokens
                         || capacity.text!==win.s.cfg.capacity || warnings.text!==win.s.cfg.warnings
                Item { Layout.fillWidth: true }
                Btn { text: "Cancel"; onClicked: panel.close() }
                Btn {
                    objectName: "saveSettings"; text: "Save"; primary: true
                    onClicked: if (api.act("settings",{endpoint:endpoint.text.trim(),model:modelName.text.trim(),
                        capacity:capacity.text.trim(),warnings:warnings.text.trim(),temperature:temperature.text.trim(),max_tokens:tokens.text.trim(),prompt:instructions.text})) panel.close()
                }
            }
        }
    }
}
