import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Rectangle {
    id: rail
    color: win.t.sidebar
    property alias searchBox: search
    property bool searching: false
    function find() {
        searching = true
        search.forceActiveFocus()
    }
    function clearSearch() {
        searching = false
        search.clear()
        api.act("search",{value:""})
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: win.t.gap*1.5
        spacing: win.t.gap
        RowLayout {
            Caption {
                Layout.fillWidth: true
                Layout.leftMargin: win.t.padding
                text: "Optime"
                font.pixelSize: win.t.size+5*win.zoom
                font.weight: Font.DemiBold
            }
            Btn { text: "⌕"; typeSize: 24*win.zoom; hint: "Search chats  Ctrl+K"; onClicked: rail.searching ? rail.clearSearch() : rail.find() }
            Btn { text: "◫"; typeSize: 20*win.zoom; hint: "Hide sidebar  Ctrl+B"; onClicked: win.sidebar=false }
        }
        Field {
            id: search
            visible: rail.searching
            Layout.fillWidth: true
            placeholderText: "Search all chats"
            onTextChanged: debounce.restart()
            Keys.onEscapePressed: rail.clearSearch()
            Timer { id: debounce; interval: 180; onTriggered: api.act("search",{value:search.text}) }
        }
        Btn { text: "✎   New chat"; objectName: "newChat"; alignLeft: true; Layout.fillWidth: true; onClicked: win.openChat(0,0) }
        Btn { text: "＋  New project"; objectName: "newProject"; alignLeft: true; Layout.fillWidth: true; onClicked: win.editProject({}) }
        ListView {
            id: tree
            property real previousOffset: 0
            onMovementEnded: previousOffset=contentY-originY
            onModelChanged: Qt.callLater(function() { tree.contentY=tree.originY+tree.previousOffset; tree.returnToBounds() })
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: win.s.nav
            ScrollBar.vertical: ScrollBar {}
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
                id: row
                required property var modelData
                property var d: modelData
                property bool project: d.kind==="project"
                property bool chat: d.kind==="chat"
                property int indent: chat && d.project && !search.text ? win.t.padding*1.8 : 0
                width: tree.width
                height: action.implicitHeight+2
                HoverHandler { id: over }
                Btn {
                    id: action
                    rowHovered: over.hovered
                    objectName: row.d.kind+row.d.id
                    width: parent.width
                    alignLeft: true
                    leftPadding: win.t.padding+row.indent
                    rightPadding: dots.width+4
                    selected: row.project ? win.s.pid===row.d.id && !win.s.cid : row.chat && win.s.cid===row.d.id
                    enabled: row.d.kind!=="label"
                    typeSize: win.t.size-1*win.zoom
                    text: row.project ? "     "+row.d.name :
                          row.chat ? (row.d.source ? "◷  " : "")+row.d.title :
                          row.d.kind==="label" ? "Chats" : row.d.kind==="more" ? "     Show more" : "     Show less"
                    ink: row.project || row.chat ? win.t.text : win.t.muted
                    onClicked: {
                        if (row.project) {
                            if (win.s.pid!==row.d.id || win.s.cid || !row.d.expanded) {
                                if (!row.d.expanded) api.act("expand",{id:row.d.id,value:true})
                                win.openChat(0,row.d.id)
                            } else api.act("expand",{id:row.d.id,value:false})
                        } else if (row.chat) win.openChat(row.d.id,0)
                        else api.act(row.d.kind,{id:row.d.id})
                    }
                    Keys.onMenuPressed: win.context(row.d,action)
                }
                Btn {
                    visible: row.project
                    objectName: "toggle"+row.d.id
                    width: win.t.padding+17
                    height: parent.height
                    text: row.d.expanded ? "▾" : "▸"
                    hint: row.d.expanded ? "Collapse" : "Expand"
                    onClicked: api.act("expand",{id:row.d.id,value:!row.d.expanded})
                }
                Btn {
                    id: dots
                    anchors.right: parent.right
                    visible: (row.project || row.chat) && (over.hovered || action.activeFocus || activeFocus || action.selected)
                    text: "•••"; typeSize: 11*win.zoom; hint: "Options"
                    onClicked: win.context(row.d,dots)
                }
                TapHandler {
                    acceptedButtons: Qt.RightButton
                    onTapped: win.context(row.d,action)
                }
            }
            Caption { visible: tree.count===0; text: "No matches"; anchors.centerIn: parent; color: win.t.muted }
        }
        Rectangle { Layout.fillWidth: true; height: win.t.line; color: win.t.border }
        Btn {
            objectName: "settings"
            text: "⚙   Settings"; alignLeft: true; Layout.fillWidth: true
            onClicked: win.preferences.open()
        }
        Btn { objectName: "files"; text: "▤   Library & backups"; alignLeft: true; Layout.fillWidth: true; onClicked: win.storage.open() }
    }
}
