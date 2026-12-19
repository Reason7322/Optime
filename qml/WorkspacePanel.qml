import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs
Sheet {
    id: page
    objectName: "filesystemPanel"
    panelWidth: 1160
    readonly property bool compact: availableWidth < 640*win.zoom
    readonly property bool narrow: availableWidth < 310*win.zoom

    component AccessRow: GridLayout {
        Layout.fillWidth: true
        columns: page.narrow ? 1 : page.compact ? 3 : 4
        columnSpacing: win.t.gap
        rowSpacing: win.t.gap
    }
    component PathLabel: Caption {
        Layout.columnSpan: page.narrow ? 1 : page.compact ? 3 : 2
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        wrapMode: Text.Wrap
        elide: Text.ElideNone
    }
    component PathField: TextArea {
        Layout.columnSpan: page.compact && !page.narrow ? 3 : 1
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        readOnly: true
        textFormat: TextEdit.PlainText
        wrapMode: TextEdit.Wrap
        selectByMouse: true
        font.family: win.t.font
        font.pixelSize: win.t.size
        color: win.t.text
        placeholderTextColor: win.t.muted
        selectionColor: win.t.accent
        selectedTextColor: win.t.onAccent
        padding: win.t.padding
        Accessible.name: placeholderText
        background: Rectangle {
            radius: win.t.radius
            color: win.t.surface
            border.width: parent.activeFocus ? 2 : win.t.line
            border.color: parent.activeFocus ? win.t.accent : win.t.border
        }
    }
    component PickerButton: Btn {
        selected: true
        Layout.fillWidth: page.narrow
        Layout.preferredWidth: Math.max(implicitWidth, 84*win.zoom)
    }
    component Permission: Btn {
        typeSize: win.t.size-2*win.zoom
        Layout.preferredWidth: Math.max(implicitWidth, 144*win.zoom)
        Layout.fillWidth: page.compact
    }
    component RowAction: Btn {
        Layout.preferredWidth: Math.max(implicitWidth, 56*win.zoom)
        Layout.fillWidth: page.narrow
    }

    property var state: api.workspace_state()
    property var roots: state.roots
    property var instructions: state.instructions
    property string rootPath: ""
    property bool rootWrite: false
    property string instructionPath: ""
    property bool instructionIdentity: true
    property bool webEnabled: false
    function refresh() {
        state=api.workspace_state()
        roots=state.roots
        instructions=state.instructions
        webEnabled=state.web.enabled
        provider.text=state.web.provider
    }
    onOpened: {
        refresh()
        rootPath=""; rootWrite=false; instructionPath=""; instructionIdentity=true
    }
    FolderDialog {
        id: rootFolder
        objectName: "workspaceFolderPicker"
        onAccepted: { page.rootPath=api.localPath(selectedFolder); page.rootWrite=false }
    }
    FileDialog {
        id: instructionFile
        objectName: "workspaceInstructionPicker"
        nameFilters: ["Documents (*.md *.markdown *.txt)"]
        onAccepted: page.instructionPath=api.localPath(selectedFile)
    }
    contentItem: ScrollView {
        implicitHeight: form.implicitHeight
        ScrollBar.vertical.opacity: 0
        clip: true; contentWidth: availableWidth
        ColumnLayout {
            id: form
            width: parent.width
            spacing: win.t.gap
            RowLayout {
                spacing: win.t.gap
                Caption { text: "Filesystem and web access"; font.pixelSize: win.t.size+5*win.zoom; Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone }
                Btn { text: "×"; hint: "Close"; onClicked: page.close() }
            }
            Caption {
                visible: !!page.state.error
                Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone; color: win.t.danger
                text: page.state.error
            }
            Caption {
                Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone; color: win.t.muted
                text: "Optime includes the files under About you in every request. The nearest folder grant applies. Hidden folders need their own grant. Configuration changes require review. Sensitive files stay protected."
            }
            GridLayout {
                Layout.fillWidth: true
                Layout.topMargin: win.t.gap
                columns: page.compact ? 1 : 3
                columnSpacing: win.t.padding
                rowSpacing: win.t.gap
                Caption { text: "Public web"; Layout.fillWidth: !page.webEnabled }
                Field {
                    id: provider; objectName: "webProvider"; Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    visible: page.webEnabled
                    placeholderText: "https://your-public-searxng-host/search"
                }
                Btn {
                    objectName: "enableWeb"; selected: page.webEnabled
                    text: page.webEnabled ? "Ask each time" : "Off"
                    onClicked: page.webEnabled=!page.webEnabled
                }
            }
            Caption {
                visible: page.webEnabled
                Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone; color: win.t.muted
                text: "Leave blank for page retrieval only. Search needs a SearXNG JSON endpoint: public HTTPS, or a local http://127.0.0.1:PORT/search instance. Never enter credentials."
            }
            Caption {
                text: "About you"; Layout.fillWidth: true; Layout.topMargin: win.t.padding
                wrapMode: Text.Wrap; elide: Text.ElideNone
            }
            Caption { visible: !page.instructions.length; text: "No profile files added"; color: win.t.muted }
            Repeater {
                model: page.instructions
                delegate: AccessRow {
                    required property var modelData
                    required property int index
                    PathLabel { text: modelData.path }
                    Permission {
                        Layout.columnSpan: page.compact && !page.narrow ? 2 : 1
                        text: modelData.identity ? "Personal profile" : "Whole file"
                        hint: "Identity files contribute only the identity and communication headings"
                        onClicked: {
                            const rows=page.instructions.slice()
                            rows[index]=Object.assign({},rows[index],{identity:!rows[index].identity})
                            page.instructions=rows
                        }
                    }
                    RowAction {
                        text: "×"; hint: "Remove"; typeSize: win.t.size-2*win.zoom; ink: win.t.danger
                        onClicked: {
                            const rows=page.instructions.slice()
                            rows.splice(index,1)
                            page.instructions=rows
                        }
                    }
                }
            }
            AccessRow {
                PathField { text: page.instructionPath; placeholderText: "Profile file" }
                PickerButton { objectName: "addInstructionFile"; text: "File…"; onClicked: instructionFile.open() }
                Permission {
                    text: page.instructionIdentity ? "Personal profile" : "Whole file"
                    selected: true
                    onClicked: page.instructionIdentity=!page.instructionIdentity
                }
                RowAction {
                    text: "Add"; enabled: !!page.instructionPath
                    onClicked: {
                        page.instructions=page.instructions.concat([{path:page.instructionPath,identity:page.instructionIdentity}])
                        page.instructionPath=""
                    }
                }
            }
            Caption {
                text: "Folders the assistant can access"; Layout.fillWidth: true; Layout.topMargin: win.t.padding
                wrapMode: Text.Wrap; elide: Text.ElideNone
            }
            Caption { visible: !page.roots.length; text: "No folders added"; color: win.t.muted }
            Repeater {
                model: page.roots
                delegate: AccessRow {
                    required property var modelData
                    required property int index
                    PathLabel { text: modelData.path }
                    Permission {
                        Layout.columnSpan: page.compact && !page.narrow ? 2 : 1
                        text: modelData.write ? "Can view and edit" : "Can view"
                        selected: true
                        onClicked: {
                            const rows=page.roots.slice()
                            rows[index]=Object.assign({},rows[index],{write:!rows[index].write})
                            page.roots=rows
                        }
                    }
                    RowAction {
                        text: "×"; hint: "Remove"; typeSize: win.t.size-2*win.zoom; ink: win.t.danger
                        onClicked: {
                            const rows=page.roots.slice()
                            rows.splice(index,1)
                            page.roots=rows
                        }
                    }
                }
            }
            AccessRow {
                PathField { text: page.rootPath; placeholderText: "Folder" }
                PickerButton { objectName: "addRootFolder"; text: "Folder…"; onClicked: rootFolder.open() }
                Permission {
                    text: page.rootWrite ? "Can view and edit" : "Can view"
                    selected: true
                    onClicked: page.rootWrite=!page.rootWrite
                }
                RowAction {
                    text: "Add"; enabled: !!page.rootPath
                    onClicked: {
                        page.roots=page.roots.concat([{path:page.rootPath,write:page.rootWrite}])
                        page.rootPath=""; page.rootWrite=false
                    }
                }
            }
            GridLayout {
                Layout.alignment: Qt.AlignRight
                Layout.topMargin: win.t.gap
                columns: page.narrow ? 1 : 2
                columnSpacing: win.t.gap
                rowSpacing: win.t.gap
                Btn { objectName: "startupView"; text: "Preview profile"; selected: true; onClicked: win.readText("About you",api.startup_text()) }
                Btn {
                    objectName: "saveWorkspace"; text: "Save"; primary: true
                    onClicked: if (api.save_workspace({web:{enabled:page.webEnabled,provider:provider.text.trim()},roots:page.roots,instructions:page.instructions})) page.refresh()
                }
            }
            Rectangle { Layout.fillWidth: true; height: win.t.line; color: win.t.border }
            Caption { text: "Recent tool activity"; color: win.t.muted; Layout.fillWidth: true }
            Caption {
                visible: !page.state.activity.length
                text: "No recent tool activity"; color: win.t.muted; font.pixelSize: win.t.size-2*win.zoom
                Layout.fillWidth: true; wrapMode: Text.Wrap
            }
            Repeater {
                model: page.state.activity
                Caption {
                    required property string modelData
                    Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone
                    font.pixelSize: win.t.size-2*win.zoom; color: win.t.muted
                    text: modelData
                }
            }
        }
    }
}
