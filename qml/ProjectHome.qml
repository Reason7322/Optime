import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: home
    objectName: "projectHome"
    readonly property bool wide: width >= 820*win.zoom
    readonly property bool shortView: height<335*win.zoom && !wide
    readonly property bool contextOnly: !wide && win.showingSources
    property alias composerSlot: slot
    property alias contextPanel: context
    property int lastChat: 0
    readonly property int pid: win.s.pid
    onPidChanged: {
        lastChat=0
        notes.contentY=0
        chats.contentY=0
    }
    onVisibleChanged: if (visible) chats.contentY=0
    onContextOnlyChanged: if (contextOnly) notes.contentY=0
    signal addFiles()
    signal viewFile(var source)
    signal removeFile(var source)

    Item {
        id: heading
        parent: home.shortView ? inlineHeading : home
        width: parent.width
        height: description.y+(description.visible ? description.height : 0)+win.t.gap
        RowLayout {
            id: titleRow
            width: parent.width
            Caption {
                Layout.fillWidth: true
                text: win.s.project.name || ""
                font.pixelSize: win.t.size+15*win.zoom
                font.weight: Font.Medium
            }
            Btn {
                objectName: "projectSettings"
                text: home.wide ? "Edit project" : "Edit"
                hint: "Project settings"
                ink: win.t.muted
                onClicked: win.editProject(win.s.project)
            }
        }
        Caption {
            id: description
            width: parent.width
            y: titleRow.height+win.t.gap
            text: win.s.project.description || ""
            color: win.t.muted
            maximumLineCount: 2
            wrapMode: Text.Wrap
            visible: !!text
        }
    }
    Row {
        id: tabs
        visible: !home.wide
        y: home.shortView ? 0 : heading.height
        spacing: win.t.gap
        Btn { objectName: "chatsTab"; text: "Chats"; selected: !home.contextOnly; onClicked: win.showingSources=false }
        Btn {
            objectName: "sourcesTab"
            text: home.width>320*win.zoom ? "Instructions & Sources" : "Context"
            selected: home.contextOnly
            onClicked: win.showingSources=true
        }
    }
    ScrollView {
        id: chatScroll
        y: tabs.y+(tabs.visible ? tabs.height+win.t.gap : win.t.padding)
        width: home.wide ? home.width-context.width-win.t.padding*2.5 : home.width
        height: Math.max(0,home.height-y)
        visible: !home.contextOnly
        contentWidth: availableWidth
        clip: true
        Flickable {
            id: chats
            objectName: "projectFeed"
            contentHeight: feed.height
            boundsBehavior: Flickable.StopAtBounds
            Column {
                id: feed
                width: chats.width-8
                Item {
                    id: inlineHeading
                    width: parent.width
                    height: home.shortView ? heading.height : 0
                }
                Item { id: slot; width: parent.width }
                Caption {
                    width: parent.width
                    topPadding: win.t.padding*2
                    bottomPadding: win.t.gap
                    color: win.t.muted
                    text: win.s.overview.length ? "Recent chats" : "Start your first chat above"
                }
                Repeater {
                    model: win.s.overview
                    delegate: Rectangle {
                        id: row
                        required property var modelData
                        required property int index
                        readonly property bool showDate: !index || win.s.overview[index-1]?.date.slice(0,10)!==modelData.date.slice(0,10)
                        width: feed.width
                        height: Math.max(76*win.zoom,title.height+snippet.height+labels.spacing+2*win.t.padding)
                        radius: win.t.radius
                        color: home.lastChat===modelData.id ? win.t.selected : hover.hovered ? win.t.hover : "transparent"
                        function reveal() {
                            if (y<chats.contentY) chats.contentY=y
                            else if (y+height>chats.contentY+chats.height) chats.contentY=y+height-chats.height
                        }
                        HoverHandler { id: hover }
                        RowLayout {
                            anchors.fill: parent
                            Btn {
                                objectName: "recent"+row.index
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                rowHovered: false
                                Accessible.name: row.modelData.title
                                onVisualFocusChanged: if (visualFocus) row.reveal()
                                Keys.onMenuPressed: menu.clicked()
                                onClicked: {
                                    home.lastChat=row.modelData.id
                                    win.openChat(row.modelData.id,0)
                                }
                                contentItem: Column {
                                    id: labels
                                    topPadding: Math.max(0,(height-title.height-snippet.height-spacing)/2)
                                    spacing: win.t.gap
                                    Caption { id: title; width: parent.width; text: row.modelData.title; font.weight: Font.Medium }
                                    Caption {
                                        id: snippet
                                        width: parent.width
                                        text: (row.modelData.snippet || "").replace(/\s+/g," ")
                                        font.pixelSize: win.t.size-win.zoom
                                        color: win.t.muted
                                    }
                                }
                            }
                            Caption {
                                visible: feed.width>310*win.zoom
                                Layout.preferredWidth: 88*win.zoom
                                horizontalAlignment: Text.AlignRight
                                color: win.t.muted
                                font.pixelSize: win.t.size-2*win.zoom
                                property date day: new Date(row.modelData.date.slice(0,10)+"T12:00:00")
                                text: !row.showDate ? "" : Qt.formatDate(day,day.getFullYear()===new Date().getFullYear() ? "MMM d" : "MMM d, yyyy")
                            }
                            Btn {
                                id: menu
                                onVisualFocusChanged: if (visualFocus) row.reveal()
                                objectName: "recentMenu"+row.index
                                hint: "Options for "+row.modelData.title
                                text: "•••"; typeSize: 11*win.zoom
                                onClicked: {
                                    home.lastChat=row.modelData.id
                                    win.context(Object.assign({kind:"chat"},row.modelData),this)
                                }
                            }
                        }
                        Rectangle { width: parent.width; height: win.t.line; color: win.t.border; anchors.bottom: parent.bottom }
                    }
                }
                Btn { visible: win.s.more; text: "Show more"; onClicked: api.act("more",{id:win.s.pid}) }
            }
        }
    }
    Rectangle {
        id: context
        objectName: "projectContext"
        visible: home.wide || home.contextOnly
        width: home.wide ? Math.max(296*win.zoom,home.width*0.32) : home.width
        anchors.right: parent.right
        y: chatScroll.y
        height: Math.min(chatScroll.height,body.height+2*win.t.padding)
        radius: win.t.radius*1.5
        color: win.s.glass ? "transparent" : win.t.dialog
        NativeSurface { element: "dialog" }
        border.color: win.t.border
        ScrollView {
            anchors.fill: parent
            anchors.margins: win.t.padding
            clip: true
            contentWidth: availableWidth
            Flickable {
                id: notes
                contentHeight: body.height
                boundsBehavior: Flickable.StopAtBounds
                Column {
                    id: body
                    width: notes.width-8
                    spacing: win.t.gap
                    RowLayout {
                        width: parent.width
                        Caption { text: "Instructions"; font.weight: Font.Medium; Layout.fillWidth: true }
                        Btn { text: "Edit"; hint: "Edit instructions"; ink: win.t.accent; onClicked: win.editProject(win.s.project) }
                    }
                    Caption {
                        width: parent.width
                        color: win.t.muted
                        text: win.s.project.prompt || "Set how Optime should respond in this project."
                        wrapMode: Text.Wrap
                        maximumLineCount: 5
                        bottomPadding: win.t.padding
                    }
                    Rectangle { width: parent.width; height: win.t.line; color: win.t.border }
                    RowLayout {
                        width: parent.width
                        Caption { text: "Sources"; font.weight: Font.Medium; Layout.fillWidth: true }
                        Btn {
                            objectName: "addSources"
                            text: win.s.adding ? "Cancel" : "+ Add"
                            hint: win.s.adding ? "Cancel import" : "Add sources"
                            ink: win.t.accent
                            onClicked: win.s.adding ? api.act("stop",{}) : home.addFiles()
                        }
                    }
                    Caption {
                        visible: win.s.adding || !win.s.sources.length
                        width: parent.width; wrapMode: Text.Wrap
                        color: win.t.muted
                        text: win.s.adding ? win.documentStatus : "Add text or Markdown files to reference in chats."
                    }
                    Repeater {
                        model: win.s.sources
                        delegate: RowLayout {
                            id: file
                            required property var modelData
                            width: body.width
                            Btn {
                                objectName: "source"+file.modelData.id
                                Layout.fillWidth: true
                                implicitHeight: 62*win.zoom
                                selected: true
                                hint: file.modelData.name
                                contentItem: Column {
                                    Caption { width: parent.width; text: file.modelData.name }
                                    Caption { width: parent.width; text: win.formattedSize(file.modelData.size); color: win.t.muted; font.pixelSize: win.t.size-2*win.zoom }
                                }
                                onClicked: home.viewFile(file.modelData)
                            }
                            Btn {
                                objectName: "removeSource"+file.modelData.id
                                text: "×"; hint: "Remove "+file.modelData.name; ink: win.t.muted
                                onClicked: home.removeFile(file.modelData)
                            }
                        }
                    }
                }
            }
        }
    }
}
