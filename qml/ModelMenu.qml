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
    property var labels: ({"":"Auto",off:"Off",low:"Low",high:"High",xhigh:"Max"})
    property string effort: ""
    property var runtime: typeof control === "undefined" ? null : control
    property var state: ({})
    width: Math.min(Overlay.overlay.width-16, Math.round(300*win.zoom))
    padding: win.t.gap*1.3
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle {
        radius: win.t.radius*1.4
        color: win.t.dialog
        border.color: win.t.border
        border.width: win.t.line
    }
    function selectModel(key) {
        // A successful selection rebuilds the delegates synchronously.
        if (api.chooseModel(key)) menu.close()
    }
    function refresh() {
        if (runtime) state=runtime.info()
        options=api.model_options()
        caps=api.effort_caps()
    }
    function positionMenu() {
        if (!source) return
        const p=source.mapToItem(null,source.width,0)
        const below=p.y+source.height+6
        x=Math.max(8,Math.min(parent.width-width-8,p.x-width))
        y=(below+height+8<parent.height) ? below : Math.max(8,p.y-height-6)
    }
    function openFrom(item) {
        source=item
        effort=win.s.cfg.reasoning
        refresh()
        api.probe_caps()
        open()
        positionMenu()
    }
    onHeightChanged: if (visible) positionMenu()
    onOpened: {
        list.currentIndex=Math.max(0,options.findIndex(o=>o.selected))
        list.forceActiveFocus(source.visualFocus ? Qt.TabFocusReason : Qt.MouseFocusReason)
    }
    Connections {
        target: api
        function onChanged(_) { if (menu.visible) menu.refresh() }
    }
    Connections {
        target: menu.runtime
        function onChanged() { if (menu.visible) menu.refresh() }
    }
    contentItem: ColumnLayout {
        spacing: 4*win.zoom
        RowLayout {
            Layout.fillWidth: true
            Caption {
                Layout.fillWidth: true
                text: menu.state.working ? menu.state.status : "Model"
                color: win.t.muted
                font.pixelSize: win.t.size-2*win.zoom
            }
            Btn {
                visible: !!menu.state.owned && !menu.state.working
                enabled: !win.s.busy
                text: "Unload"
                typeSize: win.t.size-2*win.zoom
                implicitHeight: 28*win.zoom
                onClicked: menu.runtime.action("unload",{})
            }
        }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(176*win.zoom, menu.parent.height*0.42, contentHeight)
            clip: true
            model: menu.options
            activeFocusOnTab: true
            keyNavigationEnabled: true
            Keys.onReturnPressed: if (currentItem && currentItem.enabled) currentItem.click()
            Keys.onEnterPressed: if (currentItem && currentItem.enabled) currentItem.click()
            ScrollBar.vertical: ScrollBar {}
            delegate: Btn {
                id: row
                required property var modelData
                required property int index
                objectName: "modelOpt"+index
                width: ListView.view.width
                height: 34*win.zoom
                padding: 5*win.zoom
                activeFocusOnTab: false
                selected: modelData.selected
                enabled: modelData.available || modelData.loaded
                text: modelData.name
                readonly property string status: modelData.loaded ? "Loaded" :
                    modelData.local ? (enabled ? "Load" : "Unavailable") :
                    modelData.advertised ? "Available" : "Not running"
                hint: text+" · "+status
                contentItem: RowLayout {
                    Caption {
                        Layout.fillWidth: true
                        text: row.text
                        color: row.enabled ? win.t.text : win.t.disabled
                    }
                    Caption {
                        text: row.status+(row.selected ? "  ✓" : "")
                        color: !row.enabled ? win.t.disabled : row.selected ? win.t.text : win.t.muted
                        font.pixelSize: win.t.size-2*win.zoom
                    }
                }
                onClicked: {
                    if (modelData.loaded && selected) menu.close()
                    else menu.selectModel(modelData.id)
                }
            }
        }
        Rectangle {
            visible: reasoning.visible
            Layout.fillWidth: true
            implicitHeight: 1
            color: win.t.border
        }
        ColumnLayout {
            id: reasoning
            visible: !!(menu.caps.supports_reasoning_effort && menu.caps.reasoning_effort_levels?.length)
            Layout.fillWidth: true
            spacing: 3*win.zoom
            Caption { text: "Reasoning"; color: win.t.muted; font.pixelSize: win.t.size-2*win.zoom }
            RowLayout {
                Layout.fillWidth: true
                spacing: 1
                Repeater {
                    model: ["","off"].concat(menu.caps.reasoning_effort_levels || [])
                    Btn {
                        required property string modelData
                        objectName: "effort"+(modelData ? modelData.charAt(0).toUpperCase()+modelData.slice(1) : "Auto")
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        padding: 2*win.zoom
                        implicitHeight: 31*win.zoom
                        typeSize: win.t.size-win.zoom
                        text: menu.labels[modelData]
                        selected: menu.effort===modelData
                        Accessible.checked: selected
                        onClicked: {
                            const value=modelData
                            if (api.act("effort",{value:value})) menu.effort=value
                        }
                    }
                }
            }
        }
    }
}
