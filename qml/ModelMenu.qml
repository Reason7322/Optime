import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Popup {
    id: menu
    objectName: "modelMenu"
    parent: Overlay.overlay
    property Item source: null
    property var options: []
    property var caps: ({})
    property var labels: ({low:"Low",high:"High",xhigh:"Max"})
    width: Math.round(320*win.zoom)
    padding: win.t.gap*1.4
    modal: false
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle { radius: win.t.radius*1.4; color: win.t.dialog; border.color: win.t.border; border.width: win.t.line }
    function selectModel(modelId) {
        // The settings change rebuilds the delegate list synchronously.
        if (api.act("selectModel",{value:modelId})) menu.close()
    }
    function openFrom(item) {
        source=item
        options=api.model_options()
        caps=api.effort_caps()
        api.probe_caps()
        const p=item.mapToItem(null,item.width/2,0)
        const below=p.y+item.height+8
        x=Math.max(8,Math.min(Overlay.overlay.width-width-8,p.x-width/2))
        y=(below+implicitHeight+8<Overlay.overlay.height) ? below : Math.max(8,p.y-implicitHeight-8)
        open()
    }
    function effortLevels() {
        // Only levels the backend actually advertises, plus an honest Off.
        return ["off"].concat((caps.reasoning_effort_levels || []).filter(l => labels[l]))
    }
    onOpened: { options=api.model_options(); caps=api.effort_caps(); api.probe_caps() }
    Connections {
        target: api
        function onChanged(_) { if (menu.opened) { menu.options=api.model_options(); menu.caps=api.effort_caps() } }
    }
    contentItem: ColumnLayout {
        spacing: win.t.gap
        Caption { text: "Model"; color: win.t.muted; font.pixelSize: win.t.size-1*win.zoom }
        ListView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(Math.round(232*win.zoom),contentHeight)
            clip: true
            model: menu.options
            ScrollBar.vertical: ScrollBar {}
            delegate: Btn {
                required property var modelData
                required property int index
                objectName: "modelOpt"+index
                width: ListView.view.width
                alignLeft: true
                selected: modelData.selected
                text: modelData.name+(modelData.selected ? "  ✓" : modelData.loaded ? "" : "  · not running")
                hint: modelData.selected ? "Current model" : "Use "+modelData.name
                onClicked: menu.selectModel(modelData.id)
            }
            Caption { visible: menu.options.length===0; text: "No models found yet"; color: win.t.muted }
        }
        Caption {
            visible: menu.options.some(o=>o.selected && !o.loaded)
            Layout.fillWidth: true; wrapMode: Text.Wrap; color: win.t.muted; font.pixelSize: win.t.size-1*win.zoom
            text: "The selected model is not running. Loading stays an explicit action."
        }
        Btn {
            visible: menu.options.some(o=>o.selected && !o.loaded)
            objectName: "manageModels"; text: "Open local models"; selected: true
            onClicked: { menu.close(); win.modelsPage.open() }
        }
        ColumnLayout {
            visible: !!(menu.caps.supports_reasoning_effort && menu.caps.reasoning_effort_levels?.length)
            Layout.fillWidth: true
            spacing: win.t.gap
            Caption { text: "Reasoning"; color: win.t.muted; font.pixelSize: win.t.size-1*win.zoom }
            Flow {
                Layout.fillWidth: true
                spacing: win.t.gap
                Repeater {
                    model: menu.effortLevels()
                    Btn {
                        required property string modelData
                        objectName: "effort"+modelData.charAt(0).toUpperCase()+modelData.slice(1)
                        text: modelData==="off" ? "Off" : menu.labels[modelData]
                        // Empty setting means the backend default; this template
                        // family defaults to high, so highlight it truthfully.
                        selected: modelData==="off" ? win.s.cfg.reasoning==="off"
                                 : win.s.cfg.reasoning==="" ? modelData==="high" && menu.caps.reasoning_effort_levels.includes("high")
                                 : win.s.cfg.reasoning===modelData
                        onClicked: api.act("effort",{value:modelData})
                    }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; height: win.t.line; color: win.t.border }
        Btn {
            objectName: "modelSettings"; text: "Model & server settings…"; selected: true
            onClicked: { menu.close(); win.preferences.open() }
        }
    }
}
