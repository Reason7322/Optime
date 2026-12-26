import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Sheet {
    id: panel
    objectName: "preferences"
    panelWidth: 1050
    height: Math.min(parent.height-40,600*win.zoom)
    padding: Math.min(24*win.zoom,width*0.04,height*0.032)
    readonly property bool compact: width<760*win.zoom
    readonly property var categories: ["Appearance","Memory","Instructions","Advanced"]
    property int page: 0
    readonly property bool dirty: instructions.text!==win.s.cfg.prompt || advanced.dirty
    // A tab stop below the fold must scroll into view on small displays.
    function revealFocus() {
        const item=win.activeFocusItem
        if (!panel.opened || !item) return
        let ancestor=item
        while (ancestor && ancestor!==form) ancestor=ancestor.parent
        if (!ancestor) return
        const view=scroll.contentItem
        const y=item.mapToItem(form,0,0).y
        if (y<view.contentY) view.contentY=y
        else if (y+item.height>view.contentY+view.height)
            view.contentY=Math.min(Math.max(0,view.contentHeight-view.height),y+item.height-view.height)
    }
    Connections {
        target: win
        function onActiveFocusItemChanged() { panel.revealFocus() }
    }
    onPageChanged: scroll.contentItem.contentY=0
    onAboutToShow: {
        page=0
        scroll.contentItem.contentY=0
        instructions.text=win.s.cfg.prompt
        advanced.reset()
    }
    component LabelText: Caption {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        color: win.t.muted
    }
    component Speed: RowLayout {
        required property string label
        required property string key
        Layout.fillWidth: true
        Caption {
            Layout.fillWidth: true
            Layout.maximumWidth: 212*win.zoom
            text: parent.label
            wrapMode: Text.Wrap
        }
        Slider {
            id: slider
            objectName: parent.key+"Speed"
            Accessible.name: parent.label
            Layout.fillWidth: true
            Layout.minimumWidth: 70*win.zoom
            from: 25; to: 300; stepSize: 5; snapMode: Slider.SnapAlways
            value: win.scrollSettings[parent.key]
            onMoved: win.scrollSettings[parent.key]=Math.round(value)
        }
        Caption { text: Math.round(slider.value)+"%"; Layout.preferredWidth: 52*win.zoom }
    }
    contentItem: ColumnLayout {
        spacing: win.t.padding
        RowLayout {
            Caption {
                visible: !panel.compact
                text: "Settings"
                Layout.preferredWidth: 208*win.zoom
                font.pixelSize: win.t.size+8*win.zoom
                font.weight: Font.Medium
            }
            Caption {
                visible: !panel.compact
                Layout.fillWidth: true
                Layout.leftMargin: 32*win.zoom
                text: panel.categories[panel.page]
                font.pixelSize: win.t.size+6*win.zoom
                font.weight: Font.Medium
            }
            ComboBox {
                objectName: "categoryPicker"
                visible: panel.compact
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Accessible.name: "Settings category"
                model: panel.categories
                currentIndex: panel.page
                onActivated: index => panel.page=index
                font: win.font
                indicator: Caption {
                    text: "⌄"; color: win.t.text
                    x: parent.width-width-win.t.padding
                    anchors.verticalCenter: parent.verticalCenter
                }
                background: Rectangle { radius: win.t.radius; color: win.t.selected; border.color: parent.visualFocus ? win.t.accent : win.t.border }
            }
            Btn { text: "×"; hint: "Close"; onClicked: panel.close() }
        }
        RowLayout {
            Layout.fillHeight: true
            spacing: 0
            ScrollView {
                visible: !panel.compact
                Layout.preferredWidth: 208*win.zoom
                Layout.fillHeight: true
                Layout.minimumHeight: 0
                clip: true
                contentWidth: availableWidth
                Column {
                    width: parent.width
                    spacing: win.t.gap
                    Repeater {
                        model: panel.categories
                        Btn {
                            required property int index
                            required property string modelData
                            objectName: modelData.toLowerCase()+"Btn"
                            width: parent.width-16*win.zoom
                            implicitHeight: 44*win.zoom
                            text: modelData
                            selected: panel.page===index
                            Accessible.selected: selected
                            alignLeft: true
                            ink: selected ? win.t.accent : win.t.text
                            onClicked: panel.page=index
                        }
                    }
                }
            }
            Rectangle { visible: !panel.compact; Layout.fillHeight: true; implicitWidth: win.t.line; color: win.t.border }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                Layout.minimumHeight: 0
                Layout.leftMargin: panel.compact ? 0 : 28*win.zoom
                spacing: win.t.gap
                GridLayout {
                    id: navigation
                    visible: panel.page===3 && !mini.visible
                    Layout.fillWidth: true
                    columns: width>=750*win.zoom ? 8 : 4
                    columnSpacing: 2*win.zoom
                    rowSpacing: 2*win.zoom
                    Repeater {
                        model: advanced.tabs
                        Btn {
                            required property int index
                            required property var modelData
                            objectName: modelData[0]
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            Layout.preferredWidth: navigation.columns===4 ? 1 : implicitWidth
                            implicitHeight: 32*win.zoom
                            typeSize: win.t.size-win.zoom
                            padding: 6*win.zoom
                            text: modelData[1]
                            selected: advanced.tab===modelData[0]
                            Accessible.selected: selected
                            ink: advanced.badTab(modelData[0]) ? win.t.danger : selected ? win.t.accent : win.t.text
                            onClicked: advanced.tab=modelData[0]
                        }
                    }
                }
                OptionPicker {
                    id: mini
                    objectName: "advancedPicker"
                    visible: panel.page===3 && parent.width<440*win.zoom
                    Accessible.name: "Advanced section"
                    model: advanced.tabs.map(t=>t[1])
                    value: advanced.tabs.find(t=>t[0]===advanced.tab)[1]
                    onChosen: choice=>advanced.tab=advanced.tabs.find(t=>t[1]===choice)[0]
                }
                Rectangle { visible: panel.page===3; Layout.fillWidth: true; height: win.t.line; color: win.t.border }
                ScrollView {
                    id: scroll
                    objectName: "categoryContent"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 0
                    Layout.minimumWidth: 0
                    clip: true
                    contentWidth: availableWidth
                    contentHeight: form.implicitHeight
                    onHeightChanged: Qt.callLater(panel.revealFocus)
                    onContentHeightChanged: Qt.callLater(panel.revealFocus)
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ColumnLayout {
                        id: form
                        width: scroll.availableWidth-12
                        spacing: win.t.padding
                        ColumnLayout {
                            visible: panel.page===0
                            Layout.fillWidth: true
                            spacing: win.t.padding
                            LabelText { text: "Choose a theme. Changes apply immediately." }
                            Flow {
                                Layout.fillWidth: true
                                spacing: win.t.gap
                                Repeater {
                                    model: win.s.themes
                                    Btn {
                                        required property string modelData
                                        id: theme
                                        readonly property var sample: win.s.themeSamples[modelData] || []
                                        objectName: "theme"+modelData
                                        text: modelData
                                        width: Math.min(parent.width,Math.max(implicitWidth,126*win.zoom))
                                        implicitHeight: 106*win.zoom
                                        contentItem: Column {
                                            spacing: win.t.gap
                                            Rectangle {
                                                width: parent.width; height: 56*win.zoom
                                                radius: win.t.radius
                                                color: theme.sample[0] || win.t.surface
                                                border.color: theme.selected ? win.t.accent : win.t.border
                                                Caption {
                                                    anchors.centerIn: parent
                                                    text: "Aa"; font.pixelSize: 24*win.zoom
                                                    color: theme.sample[1] || win.t.text
                                                }
                                                Rectangle {
                                                    anchors { right: parent.right; bottom: parent.bottom; margins: win.t.gap }
                                                    width: win.t.padding; height: width; radius: width/2
                                                    color: theme.sample[2] || win.t.accent
                                                }
                                            }
                                            Caption {
                                                width: parent.width; horizontalAlignment: Text.AlignHCenter
                                                text: theme.text; color: theme.ink
                                            }
                                        }
                                        selected: win.s.cfg.theme===text
                                        ink: selected ? win.t.accent : win.t.text
                                        Accessible.selected: selected
                                        onClicked: api.act("theme",{value:text})
                                    }
                                }
                            }
                            LabelText {
                                visible: win.s.cfg.theme==="LiquidGlass" && !win.s.glassAvailable
                                text: "LiquidGlass is unavailable. Using Dark until the Kvantum theme is available."
                            }
                            Rectangle { Layout.fillWidth: true; height: win.t.line; color: win.t.border }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 0
                                RowLayout {
                                    Caption { text: "Scrolling"; font.weight: Font.Medium; Layout.fillWidth: true }
                                    Btn {
                                        objectName: "resetScrolling"; text: "Reset"
                                        hint: "Reset both conversation speeds to 100%"
                                        onClicked: {
                                            win.scrollSettings.wheel=100
                                            win.scrollSettings.sensitivity=100
                                        }
                                    }
                                }
                                Speed { label: "Mouse wheel"; key: "wheel" }
                                Speed { label: "Middle-button hold sensitivity"; key: "sensitivity" }
                            }
                            Rectangle { Layout.fillWidth: true; height: win.t.line; color: win.t.border }
                            Caption { text: "Custom themes" }
                            TextEdit {
                                Layout.fillWidth: true
                                readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
                                color: win.t.muted; font.pixelSize: win.t.size-win.zoom
                                text: "Add JSON files to "+win.s.directory+(win.s.themeErrors ? "\n"+win.s.themeErrors : "")
                            }
                            Btn { text: "Reload themes"; selected: true; onClicked: api.act("theme",{value:win.s.cfg.theme}) }
                        }
                        ColumnLayout {
                            visible: panel.page===1
                            Layout.fillWidth: true
                            spacing: win.t.padding
                            Caption { text: win.s.cfg.memory==="on" ? "Automatic memory is on" : "Automatic memory is off"; Layout.fillWidth: true; wrapMode: Text.Wrap }
                            LabelText { text: "Read your memory summary or ask Optime to make a correction. Open Advanced for individual records and history." }
                            Btn { objectName: "memory"; text: "View memory summary"; primary: true; onClicked: win.memories.open() }
                        }
                        ColumnLayout {
                            visible: panel.page===2
                            Layout.fillWidth: true
                            spacing: win.t.padding
                            LabelText { text: "Default instructions apply only to chats outside projects." }
                            Area {
                                id: instructions
                                objectName: "defaultInstructions"
                                Layout.fillWidth: true
                                Layout.preferredHeight: Math.max(70*win.zoom,scroll.availableHeight-100*win.zoom)
                                placeholder: "How should the assistant respond?"
                            }
                        }
                        Advanced {
                            id: advanced
                            objectName: "advancedPage"
                            onTabChanged: scroll.contentItem.contentY=0
                            visible: panel.page===3
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                        }
                    }
                }
            }
        }
        RowLayout {
            visible: panel.dirty || panel.page>=2
            Caption {
                Layout.fillWidth: true
                color: advanced.problem ? win.t.danger : win.t.muted
                Layout.minimumWidth: 0
                text: panel.page===3 ? advanced.problem || advanced.message : ""
                wrapMode: Text.Wrap
                maximumLineCount: 2
            }
            Btn {
                visible: advanced.launchDirty && (panel.page!==3 || advanced.tab!=="profiles")
                enabled: advanced.valid
                text: "Save profile"
                selected: true
                onClicked: advanced.preset("save","")
            }
            Btn { visible: !advanced.launchDirty || !panel.compact; text: "Cancel"; onClicked: panel.close() }
            Btn {
                objectName: "saveSettings"; text: "Save"; primary: true
                enabled: !advanced.launchDirty && !advanced.appInvalid
                hint: enabled ? "Save application settings and request overrides" : advanced.problem || "Save the profile first or close to discard changes"
                onClicked: if (api.act("settings",advanced.settings(instructions.text))) panel.close()
            }
        }
    }
}
