import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtCore

Rectangle {
    id: rail
    objectName: "sidebar"
    color: win.t.sidebar
    readonly property bool compact: height<380*win.zoom
    readonly property int inset: Math.round((compact ? 6 : 10)*win.zoom)
    readonly property int sectionGap: compact ? 2 : win.t.gap
    readonly property int slotWidth: Math.round(32*win.zoom)
    readonly property int rowHeight: Math.max(Math.round((compact ? 28 : 36)*win.zoom),win.t.size+2*win.t.gap)
    readonly property int rowGap: compact ? 1 : Math.round(2*win.zoom)
    readonly property bool drawer: win.width<Math.max(800,720*win.zoom)
    readonly property int maximum: Math.min(540*win.zoom,win.width-(drawer ? 36 : 460*win.zoom))
    readonly property int minimum: Math.min(224*win.zoom,maximum)
    property real preferred: 300
    width: Math.round(Math.max(minimum,Math.min(maximum,preferred*win.zoom)))
    readonly property real scrollOffset: tree.contentY
    property alias searchBox: search
    property bool searching: false
    Settings {
        id: geometry
        location: api.geometryFile()
    }
    Component.onCompleted: {
        const saved=Number(geometry.value("sidebarWidth",300))
        if (saved>=224 && saved<=540) preferred=saved
    }

    function find() {
        searching=true
        search.forceActiveFocus()
    }
    function clearSearch() {
        searching=false
        debounce.stop()
        search.clear()
        api.act("search",{value:""})
    }

    // Blank drawer space must not forward presses to the conversation behind it.
    MouseArea { anchors.fill: parent; enabled: rail.drawer; acceptedButtons: Qt.AllButtons }

    // Only the seam accepts drag input. Scene coordinates stay stable as it moves.
    MouseArea {
        id: divider
        objectName: "sidebarDivider"
        z: 1
        width: 10
        x: rail.width-width/2
        height: parent.height
        enabled: rail.maximum>rail.minimum
        hoverEnabled: true
        preventStealing: true
        cursorShape: Qt.SplitHCursor
        property real offset
        property real before
        onPressed: mouse => {
            before=rail.preferred
            offset=mapToItem(rail,mouse.x,0).x-rail.width
        }
        onPositionChanged: mouse => {
            if (!pressed) return
            const proposed=mapToItem(rail,mouse.x,0).x-offset
            rail.preferred=Math.min(rail.maximum,Math.max(rail.minimum,proposed))/win.zoom
        }
        onCanceled: rail.preferred=before
        onReleased: {
            if (rail.preferred!==before) {
                geometry.setValue("sidebarWidth",rail.preferred)
                geometry.sync()
            }
        }
        Rectangle {
            anchors.centerIn: parent
            width: divider.pressed ? 3 : 2
            height: divider.containsMouse || divider.pressed ? parent.height : 36*win.zoom
            radius: 1
            color: divider.pressed ? win.t.accent : divider.containsMouse ? win.t.muted : win.t.border
        }
    }

    component RailButton: Btn {
        property string symbol
        Layout.fillWidth: true
        Layout.preferredHeight: rail.rowHeight
        verticalPadding: 0
        alignLeft: true
        leftPadding: rail.slotWidth
        Caption {
            width: rail.slotWidth
            height: parent.height
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: win.t.size+2*win.zoom
            text: parent.symbol
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: rail.inset
        spacing: rail.rowGap
        RowLayout {
            spacing: 0
            Layout.fillHeight: false
            Layout.preferredHeight: rail.compact ? rail.rowHeight : implicitHeight
            Layout.bottomMargin: rail.sectionGap
            Caption {
                Layout.fillWidth: true
                Layout.leftMargin: rail.inset
                text: "Optime"
                font.pixelSize: win.t.size+5*win.zoom
                font.weight: Font.DemiBold
            }
            Btn { padding: rail.compact ? 0 : win.t.padding*0.75; text: "⌕"; typeSize: 24*win.zoom; hint: "Search chats  Ctrl+K"; onClicked: rail.searching ? rail.clearSearch() : rail.find() }
            Btn { padding: rail.compact ? 0 : win.t.padding*0.75; objectName: "hideSidebar"; text: "◫"; typeSize: 20*win.zoom; hint: "Hide sidebar  Ctrl+B"; onClicked: win.sidebar=false }
        }
        Field {
            id: search
            objectName: "sidebarSearch"
            visible: rail.searching
            Layout.fillWidth: true
            placeholderText: "Search all chats"
            onTextChanged: if (rail.searching) debounce.restart()
            Keys.onEscapePressed: rail.clearSearch()
            Timer { id: debounce; interval: 180; onTriggered: api.act("search",{value:search.text}) }
        }
        RailButton { visible: !rail.compact || !rail.searching; symbol: "✎"; text: "New chat"; objectName: "newChat"; onClicked: win.openChat(0,0) }
        RailButton { visible: !rail.compact || !rail.searching; symbol: "＋"; text: "New project"; objectName: "newProject"; onClicked: win.editProject({}) }
        ListView {
            id: tree
            objectName: "sidebarTree"
            property real previousOffset: 0
            onMovementEnded: previousOffset=contentY-originY
            onModelChanged: Qt.callLater(function() { tree.contentY=tree.originY+tree.previousOffset; tree.returnToBounds() })
            Layout.topMargin: rail.sectionGap
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            clip: true
            // Keep the popup anchored to a live delegate during title refreshes.
            // Apply the latest navigation snapshot as soon as the menu closes.
            Binding {
                target: tree
                property: "model"
                value: win.s.nav
                when: !win.sidebarTrigger
                restoreMode: Binding.RestoreNone
            }
            readonly property int gutter: Math.round(8*win.zoom)
            ScrollBar.vertical: ScrollBar {
                objectName: "sidebarScroll"
                width: tree.gutter
                padding: 0
                horizontalPadding: Math.round(2*win.zoom)
                contentItem: Rectangle {
                    implicitWidth: 4*win.zoom
                    radius: width/2
                    color: parent.pressed ? win.t.accent : win.t.muted
                    opacity: parent.size<1 && (parent.active || parent.hovered) ? 0.75 : 0
                }
            }
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
                id: row
                required property var modelData
                required property int index
                readonly property var d: modelData
                readonly property bool project: d.kind==="project"
                readonly property bool chat: d.kind==="chat"
                readonly property bool nested: chat ? !!d.project && !rail.searching : !project && d.id>0
                readonly property bool actionable: project || chat
                readonly property bool menuOpen: win.sidebarTrigger===dots
                width: tree.width-tree.gutter
                height: rail.rowHeight+rail.rowGap
                function showMenu() {
                    if (actionable) win.context(d,dots,true)
                }
                HoverHandler { id: over }
                Btn {
                    id: action
                    rowHovered: over.hovered || row.menuOpen
                    objectName: row.d.kind+row.d.id
                    width: parent.width
                    height: rail.rowHeight
                    alignLeft: true
                    verticalPadding: 0
                    leftPadding: row.nested ? rail.slotWidth+rail.inset*1.6 : row.project ? rail.slotWidth : rail.inset
                    rightPadding: row.actionable ? rail.slotWidth+2*win.zoom : rail.inset
                    selected: row.project ? win.s.pid===row.d.id && !win.s.cid : row.chat && win.s.cid===row.d.id
                    enabled: row.d.kind!=="label"
                    typeSize: row.project ? win.t.size : win.t.size-win.zoom
                    text: row.project ? row.d.name :
                          row.chat ? (row.d.source ? "◷  " : "")+row.d.title :
                          row.d.kind==="label" ? "Chats" : row.d.kind==="more" ? "Show more" : "Show less"
                    ink: row.actionable ? win.t.text : win.t.muted
                    onVisualFocusChanged: if (visualFocus) tree.positionViewAtIndex(row.index,ListView.Contain)
                    onClicked: {
                        if (row.project) {
                            if (win.s.pid!==row.d.id || win.s.cid || !row.d.expanded) {
                                if (!row.d.expanded) api.act("expand",{id:row.d.id,value:true})
                                win.openChat(0,row.d.id)
                            } else api.act("expand",{id:row.d.id,value:false})
                        } else if (row.chat) win.openChat(row.d.id,0)
                        else api.act(row.d.kind,{id:row.d.id})
                    }
                    Keys.onMenuPressed: row.showMenu()
                }
                Btn {
                    visible: row.project
                    objectName: row.project ? "toggle"+row.d.id : ""
                    width: rail.slotWidth
                    height: rail.rowHeight
                    padding: 0
                    text: row.d.expanded ? "▾" : "▸"
                    hint: row.d.expanded ? "Collapse" : "Expand"
                    onClicked: api.act("expand",{id:row.d.id,value:!row.d.expanded})
                }
                Btn {
                    id: dots
                    objectName: "options-"+row.d.kind+row.d.id
                    anchors.right: parent.right
                    width: rail.slotWidth
                    height: rail.rowHeight
                    padding: 0
                    ink: action.selected ? win.t.accent : win.t.text
                    rowHovered: false
                    visible: row.actionable && (action.rowHovered || action.visualFocus || visualFocus || action.selected)
                    text: "•••"; typeSize: 11*win.zoom
                    hint: "Options for "+action.text
                    onClicked: row.showMenu()
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: row.actionable
                    acceptedButtons: Qt.RightButton
                    onClicked: row.showMenu()
                }
            }
            Caption { visible: tree.count===0; text: "No matches"; anchors.centerIn: parent; color: win.t.muted }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.bottomMargin: rail.sectionGap
            height: win.t.line
            color: win.t.border
        }
        RailButton { objectName: "settings"; symbol: "⚙"; text: "Settings"; onClicked: win.preferences.open() }
        RailButton { objectName: "files"; symbol: "▤"; text: "Library & backups"; onClicked: win.storage.open() }
    }
}
