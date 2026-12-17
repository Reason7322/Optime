import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs
Sheet {
    id: page
    objectName: "filesystemPanel"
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
                Caption { text: "Filesystem access"; font.pixelSize: win.t.size+5*win.zoom; Layout.fillWidth: true }
                Btn { text: "×"; hint: "Close"; onClicked: page.close() }
            }
            Caption {
                visible: !!page.state.error
                Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone; color: win.t.danger
                text: page.state.error
            }
            Caption {
                Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone; color: win.t.muted
                text: "Optime includes the files under About you in every request. Choose which folders the assistant can view and where it can edit text and Markdown files."
            }
            Caption { text: "About you" }
            ListView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(Math.round(40*win.zoom),Math.min(Math.round(160*win.zoom),page.instructions.length*40*win.zoom))
                clip: true; model: page.instructions
                ScrollBar.vertical: ScrollBar {}
                Caption { visible: !page.instructions.length; text: "No profile files added"; color: win.t.muted }
                delegate: RowLayout {
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    Caption { text: modelData.path; Layout.fillWidth: true }
                    Btn {
                        text: modelData.identity ? "Personal profile" : "Whole file"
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
                Field { Layout.fillWidth: true; readOnly: true; text: page.instructionPath; placeholderText: "Profile file" }
                Btn { objectName: "addInstructionFile"; text: "File…"; selected: true; onClicked: instructionFile.open() }
                Btn {
                    text: "Add"; enabled: !!page.instructionPath
                    onClicked: {
                        page.instructions=page.instructions.concat([{path:page.instructionPath,identity:page.instructionIdentity}])
                        page.instructionPath=""
                    }
                }
                Btn {
                    text: page.instructionIdentity ? "Personal profile" : "Whole file"
                    selected: true; typeSize: win.t.size-2*win.zoom
                    onClicked: page.instructionIdentity=!page.instructionIdentity
                }
            }
            Caption { text: "Folders the assistant can access"; Layout.fillWidth: true }
            ListView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(Math.round(40*win.zoom),Math.min(Math.round(160*win.zoom),page.roots.length*40*win.zoom))
                clip: true; model: page.roots
                ScrollBar.vertical: ScrollBar {}
                Caption { visible: !page.roots.length; text: "No folders added"; color: win.t.muted }
                delegate: RowLayout {
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    Caption { text: modelData.path; Layout.fillWidth: true }
                    Btn {
                        text: modelData.write ? "Can view and edit" : "Can view"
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
                Field { Layout.fillWidth: true; readOnly: true; text: page.rootPath; placeholderText: "Folder" }
                Btn { objectName: "addRootFolder"; text: "Folder…"; selected: true; onClicked: rootFolder.open() }
                Btn {
                    text: "Add"; enabled: !!page.rootPath
                    onClicked: {
                        page.roots=page.roots.concat([{path:page.rootPath,write:page.rootWrite}])
                        page.rootPath=""; page.rootWrite=false
                    }
                }
                Btn {
                    text: page.rootWrite ? "Can view and edit" : "Can view"
                    selected: true; typeSize: win.t.size-2*win.zoom
                    onClicked: page.rootWrite=!page.rootWrite
                }
            }
            RowLayout {
                Item { Layout.fillWidth: true }
                Btn { objectName: "startupView"; text: "Preview profile"; selected: true; onClicked: win.readText("About you",api.startup_text()) }
                Btn {
                    objectName: "saveWorkspace"; text: "Save"; primary: true
                    onClicked: if (api.save_workspace({roots:page.roots,instructions:page.instructions})) page.refresh()
                }
            }
            Rectangle { Layout.fillWidth: true; height: win.t.line; color: win.t.border }
            Caption { text: "Recent file activity"; color: win.t.muted; Layout.fillWidth: true }
            Caption {
                visible: !page.state.activity.length
                text: "No recent file activity"; color: win.t.muted; font.pixelSize: win.t.size-2*win.zoom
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
