import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs
Sheet {
    id: page
    panelWidth: 610
    property var state: api.workspace_state()
    property var roots: state.roots
    property var instructions: state.instructions
    property string rootPath: ""
    property bool rootWrite: false
    property string instructionPath: ""
    property bool instructionIdentity: true
    function refresh() { state=api.workspace_state() }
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
        clip: true; contentWidth: availableWidth
        ColumnLayout {
            id: form
            width: parent.width
            spacing: win.t.gap
            RowLayout {
                Caption { text: "Workspace"; font.pixelSize: win.t.size+5*win.zoom; Layout.fillWidth: true }
                Btn { text: "×"; hint: "Close"; onClicked: page.close() }
            }
            Caption {
                visible: !!page.state.error
                Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone; color: win.t.danger
                text: page.state.error
            }
            Caption {
                Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone; color: win.t.muted
                text: "Startup files are prepended to every request. Workspace roots decide which local files the model can list, read and — where writable — create or edit as Markdown or text. Paths outside these roots stay unreachable."
            }
            Caption { text: "Startup instructions" }
            ListView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(Math.round(40*win.zoom),Math.min(Math.round(160*win.zoom),page.instructions.length*40*win.zoom))
                clip: true; model: page.instructions
                ScrollBar.vertical: ScrollBar {}
                Caption { visible: !page.instructions.length; text: "No startup files configured"; color: win.t.muted }
                delegate: RowLayout {
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    Caption { text: modelData.path; Layout.fillWidth: true }
                    Btn {
                        text: modelData.identity ? "Identity sections" : "Whole file"
                        typeSize: win.t.size-2*win.zoom
                        hint: "Identity files contribute only the identity and communication headings"
                        onClicked: {
                            const rows=page.instructions.slice()
                            rows[index]=Object.assign({},rows[index],{identity:!rows[index].identity})
                            page.instructions=rows
                        }
                    }
                    Btn {
                        text: "×"; hint: "Remove"; typeSize: win.t.size-2*win.zoom; ink: win.t.danger
                        onClicked: {
                            const rows=page.instructions.slice()
                            rows.splice(index,1)
                            page.instructions=rows
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Field { Layout.fillWidth: true; readOnly: true; text: page.instructionPath; placeholderText: "Startup file" }
                Btn { objectName: "addInstructionFile"; text: "File…"; selected: true; onClicked: instructionFile.open() }
                Btn {
                    text: "Add"; enabled: !!page.instructionPath
                    onClicked: {
                        page.instructions=page.instructions.concat([{path:page.instructionPath,identity:page.instructionIdentity}])
                        page.instructionPath=""
                    }
                }
                Btn {
                    text: page.instructionIdentity ? "Identity ✓" : "Whole file"
                    selected: true; typeSize: win.t.size-2*win.zoom
                    onClicked: page.instructionIdentity=!page.instructionIdentity
                }
            }
            Caption { text: "Workspace roots"; Layout.fillWidth: true }
            ListView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(Math.round(40*win.zoom),Math.min(Math.round(160*win.zoom),page.roots.length*40*win.zoom))
                clip: true; model: page.roots
                ScrollBar.vertical: ScrollBar {}
                Caption { visible: !page.roots.length; text: "No workspace roots configured"; color: win.t.muted }
                delegate: RowLayout {
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    Caption { text: modelData.path; Layout.fillWidth: true }
                    Btn {
                        text: modelData.write ? "read + write" : "read only"
                        typeSize: win.t.size-2*win.zoom; selected: true
                        onClicked: {
                            const rows=page.roots.slice()
                            rows[index]=Object.assign({},rows[index],{write:!rows[index].write})
                            page.roots=rows
                        }
                    }
                    Btn {
                        text: "×"; hint: "Remove"; typeSize: win.t.size-2*win.zoom; ink: win.t.danger
                        onClicked: {
                            const rows=page.roots.slice()
                            rows.splice(index,1)
                            page.roots=rows
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Field { Layout.fillWidth: true; readOnly: true; text: page.rootPath; placeholderText: "Workspace folder" }
                Btn { objectName: "addRootFolder"; text: "Folder…"; selected: true; onClicked: rootFolder.open() }
                Btn {
                    text: "Add"; enabled: !!page.rootPath
                    onClicked: {
                        page.roots=page.roots.concat([{path:page.rootPath,write:page.rootWrite}])
                        page.rootPath=""; page.rootWrite=false
                    }
                }
                Btn {
                    text: page.rootWrite ? "writable ✓" : "read only"
                    selected: true; typeSize: win.t.size-2*win.zoom
                    onClicked: page.rootWrite=!page.rootWrite
                }
            }
            RowLayout {
                Item { Layout.fillWidth: true }
                Btn { objectName: "startupView"; text: "View startup"; selected: true; onClicked: win.readText("Startup instructions",api.startup_text()) }
                Btn {
                    objectName: "saveWorkspace"; text: "Save"; primary: true
                    onClicked: if (api.save_workspace({roots:page.roots,instructions:page.instructions})) page.refresh()
                }
            }
            Rectangle { Layout.fillWidth: true; height: win.t.line; color: win.t.border }
            Caption { text: "Tool activity · most recent requests"; color: win.t.muted; Layout.fillWidth: true }
            Caption {
                visible: !page.state.activity.length
                text: "No filesystem tool calls yet"; color: win.t.muted; font.pixelSize: win.t.size-2*win.zoom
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
