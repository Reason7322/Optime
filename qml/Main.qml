import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs
ApplicationWindow {
    id: win
    width: 1180; height: 800
    minimumWidth: 480; minimumHeight: 470
    visible: true
    title: s.cid ? s.chat.title+" · Optime" : "Optime"
    property var s: api.state()
    property real zoom: 1
    property var t: zoomed(s.palette)
    function zoomed(p) {
        // Scale every numeric theme token so the whole UI follows the zoom.
        const out = {}
        for (const k in p) out[k] = (typeof p[k] === 'number' && k !== 'line') ? p[k] * zoom : p[k]
        return out
    }
    function adjustZoom(v) {
        zoom = Math.max(0.75, Math.min(2, v))
        zoomTimer.restart()
    }
    Timer { id: zoomTimer; interval: 500; onTriggered: api.act('zoom', {value: zoom.toFixed(3)}) }
    property var runtimeState: control.info()
    property var usage: ({label:"Context",details:"Send a message to measure the effective request.",stats:{},warning:0})
    property string documentStatus: ""
    property string activityPhase: ""
    property string activityText: ""
    property var attachedFiles: api.attached()
    property alias memories: memoryPanel
    property alias modelsPage: modelsPanel
    property alias workspacePage: workspaceSheet
    Connections {
        target: control
        function onChanged() { win.runtimeState=control.info() }
    }
    function readText(title,text) {
        editor.mid=0; editor.mode=title; content.text=text; editor.open()
    }
    function formattedSize(size) {
        if (size>=1048576) return (size/1048576).toFixed(1)+" MiB"
        return size<1024 ? size+" B" : (size/1024).toFixed(1)+" KiB"
    }
    function effortLabel() {
        const e=s.cfg.reasoning
        return e==="off" ? "Off" : ({low:"Low",high:"High",xhigh:"Max"})[e] || ""
    }
    function speed(m) {
        return m.generationRate ? m.generationRate.toFixed(1)+" tok/s" :
            m.wallRate ? "≈"+m.wallRate.toFixed(1)+" tok/s overall" : m.output ? m.output+" tokens" : "Timing unavailable"
    }
    function statistics(m) {
        const sec=ms=>ms ? (ms/1000).toFixed(2)+" s" : "unavailable"
        const rate=n=>n ? n.toFixed(2)+" tok/s" : "unavailable"
        readText("Response statistics",
            "Output · "+(m.output || "unknown")+" tokens\nGeneration · "+sec(m.generationMs)+" · "+rate(m.generationRate)+
            "\nEnd to end · "+sec(m.elapsedMs)+(m.wallRate ? " · estimated overall "+rate(m.wallRate) : "")+
            "\n\nPrompt · "+(m.exact ? "" : "≈")+(m.input || "unknown")+" tokens"+
            "\nPrompt processing · "+(m.promptCount || "unknown")+" evaluated · "+sec(m.promptMs)+" · "+rate(m.promptRate)+
            "\nCapacity · "+(m.capacity || "unknown")+" ("+m.source+")")
    }
    property alias preferences: prefs
    property alias storage: files
    property bool sidebar: width>=800
    property string answer: ""
    property string thought: ""
    property var drafts: ({})
    property bool follow: true
    property bool showingSources: false
    property var offsets: ({})
    property var historyRows: api.history()
    property int columnWidth: Math.min(780*zoom,main.width-2*t.padding*2)
    color: t.bg
    background: Image {
        source: win.s.glass ? "image://kvantum/window" : ""
        sourceSize: Qt.size(Math.max(1,width),Math.max(1,height))
        cache: false
    }
    font.family: t.font
    font.pixelSize: t.size
    palette.window: t.dialog
    palette.light: t.dialog
    palette.dark: t.border
    palette.mid: t.disabled
    palette.placeholderText: t.muted
    palette.toolTipBase: t.menu
    palette.toolTipText: t.text
    palette.windowText: t.text
    palette.base: t.surface
    palette.text: t.text
    palette.button: t.menu
    palette.buttonText: t.text
    palette.highlight: t.accent
    palette.highlightedText: t.onAccent
    onClosing: event => {
        if (s.importing || s.retry) {
            event.accepted=false
            notify(s.retry ? "Retry saving the response first" : "Please wait for import to finish")
        } else if (s.busy) event.accepted=api.act("close",{})
    }
    function key() { return s.cid+"-"+s.pid }
    function openChat(cid,pid) {
        drafts[key()]=box.input.text
        if (s.cid) offsets[s.cid]=follow ? undefined : timeline.bookmark()
        if (!api.act("open",{id:cid,pid:pid})) return
        box.input.text=drafts[key()] || ""
        if (width<800) sidebar=false
        showingSources=false
        const saved=offsets[cid]
        follow=saved===undefined
        Qt.callLater(function(){
            if (win.s.cid!==cid) return
            if (win.follow) win.bottom()
            else timeline.restoreBookmark(saved)
        })
        box.input.forceActiveFocus()
        return true
    }
    function bottom() { timeline.forceLayout(); timeline.positionViewAtEnd() }
    function send(body,id) {
        let old=key()
        if (!api.act("send",{id:id,value:body})) return false
        if (id) drafts[old]=box.input.text
        else delete drafts[old]
        box.input.clear()
        follow=true
        Qt.callLater(bottom)
        return true
    }
    function editProject(p) {
        projectDialog.pid=p.id || 0
        projectName.text=p.name || ""
        projectPrompt.text=p.prompt || ""
        projectDialog.open()
        projectName.forceActiveFocus()
    }
    function editMessage(m) {
        editor.mid=m.id; editor.mode="Edit in a new branch"
        content.text=m.body; editor.open()
    }
    function inspect(text) {
        editor.mid=0; editor.mode="Instructions used"
        if (text) {
            const req=JSON.parse(text)
            content.text=req.model+" · "+req.endpoint+"\n\n"+(req.prompt || "(No system prompt)")+(req.summary ? "\n\nSummary through message "+req.summary.through+"\n"+req.summary.summary : "")
            if (req.document)
                content.text+="\n\nEntire document requested · "+req.document.name+"\n"+req.document.size+" bytes\nSHA-256 "+req.document.sha
            if (req.sources && req.sources.length)
                content.text+="\n\nProject references\n"+req.sources.map(r=>r.name+"\n"+r.text).join("\n\n")
        } else {
            editor.mode="Current instructions"
            content.text=(s.pid ? s.project.name : "Default")+"\n\n"+(s.prompt || "(No system prompt)")
        }
        editor.open()
    }
    function context(d,item) {
        options.d=d
        const point=item.mapToItem(win.contentItem,item.width,item.height)
        options.x=Math.max(6,Math.min(width-options.width-8,point.x-options.width))
        options.y=Math.max(6,Math.min(height-options.implicitHeight-8,point.y))
        options.open()
    }
    function notify(str) { toastLabel.text=str; toast.open(); timeout.restart() }
    Connections {
        target: api
        function onZoomRequested(dir) { win.adjustZoom(dir > 0 ? win.zoom * 1.1 : win.zoom / 1.1) }
        function onChanged(refreshHistory) {
            const y=timeline.contentY-timeline.originY
            win.s=api.state()
            if (!win.s.pid || win.s.cid) win.showingSources=false
            if (!refreshHistory) return
            win.historyRows=api.history()
            if (win.follow) Qt.callLater(win.bottom)
            else Qt.callLater(function(){timeline.contentY=timeline.originY+y;timeline.returnToBounds()})
        }
        function onFilesChanged(files) { win.attachedFiles=files; if (files.length) box.input.forceActiveFocus() }
        function onDocumentProgress(text) { win.documentStatus=text }
        function onContextChanged(data) { win.usage=data }
        function onProgress(body,reason) { win.answer=body; win.thought=reason }
        function onActivity(phase,detail) { win.activityPhase=phase; win.activityText=detail }
        function onNotice(message) { win.notify(message) }
        function onToolActivity(activity) { if (workspaceSheet.opened) workspaceSheet.refresh() }
    }
    Shortcut { sequence: "Ctrl+N"; onActivated: win.openChat(0,0) }
    Shortcut { sequence: "Ctrl+K"; onActivated: {win.sidebar=true; rail.find()} }
    Shortcut { sequence: "Ctrl+B"; onActivated: win.sidebar=!win.sidebar }
    Shortcut { sequence: "Ctrl+,"; onActivated: prefs.open() }
    Shortcut { sequence: "PgUp"; enabled: timeline.visible && !timeline.activeFocus && box.input.activeFocus; onActivated: timeline.page(-1) }
    Shortcut { sequence: "PgDown"; enabled: timeline.visible && !timeline.activeFocus && box.input.activeFocus; onActivated: timeline.page(1) }
    Shortcut { sequence: "Ctrl+End"; onActivated: {win.follow=true;win.bottom()} }
    Shortcut { sequence: "Ctrl+."; onActivated: api.act("stop",{}) }
    Shortcut { sequence: "Ctrl++"; onActivated: win.adjustZoom(win.zoom*1.1) }
    Shortcut { sequence: "Ctrl+="; onActivated: win.adjustZoom(win.zoom*1.1) }
    Shortcut { sequence: "Ctrl+Shift+="; onActivated: win.adjustZoom(win.zoom*1.1) }
    Shortcut { sequence: "Ctrl+-"; onActivated: win.adjustZoom(win.zoom/1.1) }
    Shortcut { sequence: "Ctrl+0"; onActivated: win.adjustZoom(1) }
    Sidebar {
        id: rail
        z: 3
        height: parent.height
        width: Math.min(312,Math.max(260,win.width*0.245))
        visible: win.sidebar
    }
    MouseArea {
        anchors.fill: parent; visible: win.sidebar && win.width<800; z: 2
        onClicked: win.sidebar=false
    }
    Item {
        id: main
        x: win.sidebar && win.width>=800 ? rail.width : 0
        width: parent.width-x; height: parent.height
        RowLayout {
            id: top
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: win.t.gap*1.5 }
            Btn { visible: !win.sidebar; text: "◫"; hint: "Show sidebar"; typeSize: 22*win.zoom; onClicked: win.sidebar=true }
            Btn { visible: !win.sidebar; text: "✎"; hint: "New chat"; typeSize: 20*win.zoom; onClicked: win.openChat(0,0) }
            Btn {
                objectName: "models"
                text: win.s.cfg.name+(win.effortLabel() ? " · "+win.effortLabel() : "")+"  ⌄"
                Layout.maximumWidth: main.width*0.32
                hint: "Choose model and reasoning effort"; onClicked: modelMenu.openFrom(this)
            }
            Btn {
                objectName: "context"
                text: win.usage.label
                Layout.maximumWidth: main.width*0.43
                typeSize: win.t.size-2*win.zoom
                ink: win.usage.warning>=2 ? win.t.danger : win.usage.warning ? win.t.accent : win.t.muted
                selected: !!win.usage.warning
                hint: win.usage.label+" · Context window"
                onClicked: contextPanel.open()
            }
            Item { Layout.fillWidth: true }
            Btn {
                visible: !!win.s.pid
                Layout.maximumWidth: main.width*0.3
                text: win.s.project.name || ""
                ink: win.t.muted
                onClicked: win.openChat(0,win.s.pid)
            }
            Btn { text: "ⓘ"; typeSize: 18*win.zoom; hint: "Current instructions"; onClicked: win.inspect("") }
            Btn {
                objectName: "chatOptions"; text: "•••"; hint: "Options"; typeSize: 12*win.zoom
                onClicked: win.context(win.s.cid ? Object.assign({kind:"chat"},win.s.chat) :
                    win.s.pid ? Object.assign({kind:"project"},win.s.project) : {kind:"new"},this)
            }
        }
        Caption {
            id: heading
            visible: !win.s.cid
            anchors.horizontalCenter: parent.horizontalCenter
            width: win.columnWidth
            y: win.s.pid ? top.y+top.height+win.t.padding : box.y-height-win.t.padding*2
            horizontalAlignment: win.s.pid ? Text.AlignLeft : Text.AlignHCenter
            text: win.s.pid ? "▱  "+win.s.project.name : "Where should we begin?"
            font.pixelSize: win.t.size+12*win.zoom
            font.weight: Font.Medium
        }
        RowLayout {
            id: projectTabs
            visible: !!win.s.pid && !win.s.cid
            width: win.columnWidth
            anchors.horizontalCenter: parent.horizontalCenter
            y: heading.y+heading.height+win.t.gap
            Btn { objectName: "chatsTab"; text: "Chats"; selected: !win.showingSources; onClicked: win.showingSources=false }
            Btn { objectName: "sourcesTab"; text: "Sources"; selected: win.showingSources; onClicked: win.showingSources=true }
            Item { Layout.fillWidth: true }
            Btn {
                objectName: "projectSettings"
                text: win.columnWidth>400*win.zoom ? "⚙ Project settings" : "⚙"
                hint: "Project settings"
                onClicked: win.editProject(win.s.project)
            }
        }
        Composer {
            id: box
            visible: !win.s.chat.source && !win.showingSources
            width: win.columnWidth
            anchors.horizontalCenter: parent.horizontalCenter
            y: win.s.cid ? main.height-height-36 : win.s.pid ? projectTabs.y+projectTabs.height+win.t.padding : main.height/2-height/2
        }
        Caption {
            visible: !!win.s.cid
            width: main.width-20
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: win.t.gap
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: win.t.size-3*win.zoom
            color: win.t.muted
            text: win.s.chat.source ? "Read-only import  ·  "+win.s.chat.source : "Local models can make mistakes. Check important information."
        }
        ColumnLayout {
            visible: !!win.s.pid && !win.s.cid
            y: box.y+(box.visible ? box.height+win.t.padding : 0)
            width: win.columnWidth
            height: parent.height-y-win.t.padding
            anchors.horizontalCenter: parent.horizontalCenter
            RowLayout {
                visible: win.showingSources
                Layout.fillWidth: true
                Caption {
                    text: win.s.adding ? win.documentStatus : win.s.sources.length ? "Reference files for this project" : "Add text or Markdown to use in chats."
                    color: win.t.muted; Layout.fillWidth: true; wrapMode: Text.Wrap
                }
                Btn {
                    objectName: "addSources"; text: win.s.adding ? "Cancel" : "Add sources"; primary: true
                    onClicked: {
                        if (win.s.adding) api.act("stop",{})
                        else { sourcePicker.pid=win.s.pid; sourcePicker.open() }
                    }
                }
            }
            ListView {
                id: documents
                visible: win.showingSources
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                model: win.s.sources
                ScrollBar.vertical: ScrollBar {}
                delegate: RowLayout {
                    required property var modelData
                    width: documents.width
                    Btn {
                        objectName: "source"+modelData.id
                        text: modelData.name; alignLeft: true; Layout.fillWidth: true
                        onClicked: preview.showDocument(modelData)
                    }
                    Caption { text: win.formattedSize(modelData.size); color: win.t.muted }
                    Btn {
                        objectName: "removeSource"+modelData.id
                        text: "Remove"; ink: win.t.muted
                        onClicked: removal.ask(modelData,true)
                    }
                }
            }
            ListView {
                id: overview
                visible: !win.showingSources
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                model: win.s.overview
                ScrollBar.vertical: ScrollBar {}
                delegate: Column {
                    required property var modelData
                    width: overview.width
                    RowLayout {
                        width: parent.width
                        Btn {
                            Layout.fillWidth: true
                            implicitHeight: win.t.size*2+win.t.padding*2+win.t.gap
                            Accessible.name: modelData.title
                            onClicked: win.openChat(modelData.id,0)
                            contentItem: Column {
                                spacing: win.t.gap
                                Caption { width: parent.width; text: modelData.title; font.weight: Font.Medium }
                                Caption {
                                    width: parent.width
                                    text: (modelData.snippet || "").replace(/\s+/g," ")
                                    font.pixelSize: win.t.size-1*win.zoom
                                    color: win.t.muted
                                }
                            }
                        }
                        Caption { text: modelData.date.slice(0,10); color: win.t.muted; font.pixelSize: win.t.size-2*win.zoom }
                        Btn { text: "•••"; typeSize: 11*win.zoom; onClicked: win.context(Object.assign({kind:"chat"},modelData),this) }
                    }
                    Rectangle { width: parent.width; height: win.t.line; color: win.t.border }
                }
                footer: Btn { visible: win.s.more; text: "Show more"; onClicked: api.act("more",{id:win.s.pid}) }
            }
        }
        ListView {
            id: timeline
            objectName: "history"
            visible: !!win.s.cid
            width: win.columnWidth
            anchors.horizontalCenter: parent.horizontalCenter
            y: top.y+top.height+win.t.gap
            height: (box.visible ? box.y : main.height-36)-y-win.t.gap
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: win.historyRows
            spacing: win.t.padding*1.8
            cacheBuffer: 450
            reuseItems: false
            function bookmark() {
                let i=indexAt(1,contentY+1)
                if (i<0) i=indexAt(1,contentY+spacing+1)
                const row=i>=0 ? itemAtIndex(i) : null
                return {index:Math.max(0,i),delta:row ? contentY-row.y : 0}
            }
            function restoreBookmark(mark) {
                forceLayout()
                positionViewAtIndex(mark.index,ListView.Beginning)
                const row=itemAtIndex(mark.index)
                if (row) contentY=row.y+mark.delta
                returnToBounds()
            }
            function scrollBy(distance) {
                win.follow=false
                contentY=Math.min(originY+Math.max(0,contentHeight-height),Math.max(originY,contentY+distance))
                win.follow=atYEnd
            }
            function page(direction) {
                scrollBy(direction*height*0.9)
            }
            Keys.onPressed: event => {
                if (event.key===Qt.Key_Home) {
                    win.follow=false
                    positionViewAtBeginning()
                    event.accepted=true
                }
                if (event.key===Qt.Key_PageUp || event.key===Qt.Key_PageDown) {
                    page(event.key===Qt.Key_PageUp ? -1 : 1)
                    event.accepted=true
                }
            }
            header: Btn {
                x: (timeline.width-width)/2
                visible: win.s.older
                height: visible ? implicitHeight : win.t.padding
                objectName: "earlier"
                text: "Load earlier messages"
                onClicked: {
                    win.follow=false
                    const count=timeline.count
                    const mark=timeline.bookmark()
                    api.act("older",{})
                    Qt.callLater(function(){
                        mark.index+=timeline.count-count
                        timeline.restoreBookmark(mark)
                    })
                }
            }
            delegate: Message { x: (timeline.width-width)/2; width: win.columnWidth }
            onMovementStarted: win.follow=false
            onMovementEnded: win.follow=atYEnd
            onContentHeightChanged: if (win.follow && visible) Qt.callLater(win.bottom)
        }
        MouseArea {
            anchors.fill: timeline
            visible: timeline.visible
            acceptedButtons: Qt.NoButton
            onWheel: wheel => {
                // Some touchpads supply pixel deltas without wheel ticks.
                wheel.accepted=wheel.pixelDelta.y!==0 && wheel.angleDelta.y===0
                if (wheel.accepted) timeline.scrollBy(-wheel.pixelDelta.y)
            }
        }
        Btn {
            objectName: "latest"
            visible: timeline.visible && !timeline.atYEnd
            anchors.horizontalCenter: parent.horizontalCenter
            y: timeline.y+timeline.height-height-6
            selected: true; text: "↓"; hint: "Latest"; rounding: height/2
            onClicked: { win.follow=true; win.bottom() }
        }
    }
    Preferences { id: prefs }
    ModelMenu { id: modelMenu }
    MemoryPanel { id: memoryPanel }
    ModelsPanel { id: modelsPanel }
    ContextPanel { id: contextPanel }
    WorkspacePanel { id: workspaceSheet }
    property alias modelMenu: modelMenu
    FileDialog {
        id: sourcePicker
        objectName: "sourcePicker"
        property int pid
        title: "Add sources"
        fileMode: FileDialog.OpenFiles
        onAccepted: api.addSources(pid,selectedFiles)
    }
    FileDialog {
        id: attachmentPicker
        fileMode: FileDialog.OpenFiles
        onAccepted: api.attach(selectedFiles)
    }
    DropArea {
        anchors.fill: parent
        onDropped: drop => {
            if (drop.hasUrls && (win.showingSources ? api.addSources(win.s.pid,drop.urls) : api.attach(drop.urls))) drop.acceptProposedAction()
        }
    }
    Popup {
        id: options
        property var d: ({})
        parent: Overlay.overlay
        padding: win.t.gap
        width: Math.round(245*win.zoom)
        focus: true
        background: Rectangle { radius: win.t.radius; color: win.t.menu; border.color: win.t.border; border.width: win.t.line }
        Column {
            width: parent.width
            component Choice: Btn { width: parent.width; alignLeft: true; onClicked: options.close() }
            Choice { visible: options.d.kind==="composer"; text: "Attach file"; objectName: "attach"; onClicked: attachmentPicker.open() }
            Choice { visible: options.d.kind==="project"; text: "New chat here"; onClicked: win.openChat(0,options.d.id) }
            Choice {
                objectName: "projectSources"
                visible: options.d.kind==="project" || (options.d.kind==="chat" && !!options.d.project)
                text: "Sources"
                onClicked: if (win.openChat(0,options.d.kind==="project" ? options.d.id : options.d.project)) win.showingSources=true
            }
            Choice { objectName: "projectMenuSettings"; visible: options.d.kind==="project"; text: "Project settings"; onClicked: win.editProject(options.d) }
            Choice { visible: options.d.kind==="chat"; text: "Rename"; onClicked: { renameField.text=options.d.title; renameDialog.open() } }
            Choice { visible: options.d.kind==="chat"; objectName: "move"; text: "Move to project"; onClicked: moveDialog.open() }
            Choice { visible: options.d.kind==="chat" && options.d.id===win.s.cid; text: "Export conversation"; onClicked: files.choose("export") }
            Choice { visible: options.d.kind==="chat"; objectName: "deleteChat"; text: "Delete chat"; ink: win.t.danger; onClicked: removal.ask(options.d,false) }
            Choice { visible: options.d.kind==="new"; text: "New project"; onClicked: win.editProject({}) }
            Choice { text: "Current instructions"; onClicked: win.inspect("") }
            Choice { text: "Memory"; onClicked: memoryPanel.open() }
            Choice { visible: options.d.kind!=="project"; text: "App settings"; onClicked: prefs.open() }
            Choice { visible: options.d.kind==="project"; text: "Delete project"; ink: win.t.danger; onClicked: confirmDelete.open() }
        }
    }
    Sheet {
        id: removal
        property var target: ({})
        property bool source
        function ask(data,isSource) {
            target=data
            source=isSource
            open()
        }
        ColumnLayout {
            width: parent.width
            spacing: win.t.padding
            Caption { text: removal.source ? "Remove source?" : "Delete chat?"; font.bold: true }
            Caption {
                Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 4
                text: removal.target.name || removal.target.title || ""
            }
            Caption {
                Layout.fillWidth: true; wrapMode: Text.Wrap; color: win.t.muted
                text: removal.source ? "Past requests and the original file will stay intact." :
                    removal.target.source ? "Only the imported copy will be deleted. The original archive will stay intact." :
                    "This permanently deletes the conversation and its attachments."
            }
            RowLayout {
                Item { Layout.fillWidth: true }
                Btn { objectName: "cancelRemoval"; text: "Cancel"; onClicked: removal.close() }
                Btn {
                    objectName: "confirmRemoval"; text: removal.source ? "Remove" : "Delete chat"; ink: win.t.danger
                    onClicked: {
                        const id=removal.target.id
                        const current=!removal.source && id===win.s.cid
                        if (!api.act(removal.source ? "removeSource" : "deleteChat",{id:id})) return
                        if (!removal.source) {
                            delete win.offsets[id]
                            for (const k in win.drafts) if (k.startsWith(id+"-")) delete win.drafts[k]
                            if (current) box.input.text=win.drafts[win.key()] || ""
                        }
                        removal.close()
                    }
                }
            }
        }
    }
    Sheet {
        id: moveDialog
        panelWidth: 350
        contentItem: ListView {
            implicitHeight: contentHeight
            clip: true
            model: [{id:0,name:"Outside projects"}].concat(win.s.projects)
            ScrollBar.vertical: ScrollBar {}
            delegate: Btn {
                required property var modelData
                objectName: "dest"+modelData.id; text: modelData.name; alignLeft: true; width: ListView.view.width
                onClicked: if (api.act("move",{id:options.d.id,value:modelData.id})) moveDialog.close()
            }
        }
    }
    Sheet {
        id: renameDialog
        ColumnLayout {
            width: parent.width
            Caption { text: "Rename chat" }
            Field { id: renameField; Layout.fillWidth: true; placeholderText: "Title" }
            Btn { text: "Save"; primary: true; onClicked: if (api.act("rename",{id:options.d.id,value:renameField.text})) renameDialog.close() }
        }
    }
    Sheet {
        id: projectDialog
        objectName: "projectDialog"
        property int pid
        ColumnLayout {
            width: parent.width
            spacing: win.t.padding
            Caption { text: projectDialog.pid ? "Project settings" : "New project"; font.pixelSize: win.t.size+5*win.zoom }
            Field { id: projectName; objectName: "projectName"; Layout.fillWidth: true; placeholderText: "Project name" }
            Caption { text: "Project instructions" }
            Area {
                id: projectPrompt; objectName: "projectPrompt"
            Layout.fillWidth: true; Layout.preferredHeight: Math.min(210*zoom,win.height*0.28)
                placeholder: "How should the assistant respond in this project?"
            }
            RowLayout {
                Btn {
                    visible: !!projectDialog.pid; text: "Delete"; ink: win.t.danger
                    onClicked: {options.d={id:projectDialog.pid};projectDialog.close();confirmDelete.open()}
                }
                Item { Layout.fillWidth: true }
                Btn { text: "Cancel"; onClicked: projectDialog.close() }
                Btn {
                    objectName: "saveProject"
                    text: projectDialog.pid ? "Save" : "Create"; primary: true
                    onClicked: {
                        const previous=win.key()
                        const draft=box.input.text
                        if (api.act("project",{id:projectDialog.pid,name:projectName.text,value:projectPrompt.text})) {
                            projectDialog.close()
                            if (!projectDialog.pid) { win.drafts[previous]=draft; box.input.clear(); win.openChat(0,win.s.pid) }
                        }
                    }
                }
            }
        }
    }
    Sheet {
        id: confirmDelete
        ColumnLayout {
            width: parent.width
            Caption { text: "Delete project and instructions?"; font.pixelSize: win.t.size+3*win.zoom; Layout.fillWidth: true }
            Caption { text: "Project sources will be removed. Chats will move outside projects and use the default prompt."; wrapMode: Text.Wrap; Layout.fillWidth: true }
            RowLayout {
                Btn { text: "Cancel"; onClicked: confirmDelete.close() }
                Btn { text: "Delete project"; ink: win.t.danger; onClicked: if (api.act("delete",{id:options.d.id})) confirmDelete.close() }
            }
        }
    }
    Sheet {
        id: preview
        panelWidth: 680
        property var document: ({})
        property int page: 0
        property int pages: 0
        function showDocument(data) {
            document=data
            question.clear()
            if (loadPage(0)) open()
        }
        function loadPage(n) {
            const result=api.sourcePage(document.id,n)
            if (!result.pages) return false
            page=n
            pages=result.pages
            pageText.text=result.text
            pageText.editor.cursorPosition=0
            pageText.contentItem.contentY=0
            return true
        }
        ColumnLayout {
            width: parent.width
            spacing: win.t.gap
            RowLayout {
                Caption { text: preview.document.name || ""; Layout.fillWidth: true; font.bold: true }
                Btn { text: "×"; hint: "Close"; onClicked: preview.close() }
            }
            Area {
                id: pageText; objectName: "sourceContent"
                Layout.fillWidth: true; Layout.preferredHeight: Math.min(380*win.zoom,win.height*0.42)
                readOnly: true
            }
            RowLayout {
                visible: preview.pages>1
                Btn { text: "Previous"; enabled: preview.page>0; onClicked: preview.loadPage(preview.page-1) }
                Caption { text: (preview.page+1)+" / "+preview.pages; Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter }
                Btn { objectName: "nextPage"; text: "Next"; enabled: preview.page+1<preview.pages; onClicked: preview.loadPage(preview.page+1) }
            }
            Field {
                id: question; objectName: "analysisQuestion"; Layout.fillWidth: true
                placeholderText: "What should I look for? (optional)"
            }
            Btn {
                text: "Analyze entire document"; objectName: "analyzeDocument"; primary: true
                Layout.alignment: Qt.AlignRight
                onClicked: {
                    const prompt="Analyze the entire document “"+preview.document.name+"”. "+question.text.trim()
                    const key=win.key()
                    if (!api.act("send",{source:preview.document.id,value:prompt})) return
                    win.drafts[key]=box.input.text
                    box.input.clear()
                    preview.close()
                    win.follow=true
                    Qt.callLater(win.bottom)
                }
            }
        }
    }
    Sheet {
        id: editor
        property int mid
        property string mode
        ColumnLayout {
            width: parent.width
            Caption { Layout.fillWidth: true; text: editor.mode; font.pixelSize: win.t.size+4*win.zoom }
            Area { id: content; objectName: "editContent"; Layout.fillWidth: true; Layout.preferredHeight: Math.min(300*zoom,win.height*0.45); readOnly: !editor.mid }
            RowLayout {
                Btn { text: "Close"; onClicked: editor.close() }
                Btn { visible: !!editor.mid; objectName: "sendBranch"; text: "Send branch"; primary: true; onClicked: if (win.send(content.text,editor.mid)) editor.close() }
            }
        }
    }
    Sheet {
        id: files
        FileDialog {
            id: filePicker
            objectName: "picker"
            options: FileDialog.DontConfirmOverwrite
            fileMode: files.op==="backup" || files.op==="export" ? FileDialog.SaveFile : FileDialog.OpenFile
            onAccepted: path.text=api.localPath(selectedFile)
        }
        FolderDialog {
            id: folderPicker
            objectName: "folderPicker"
            onAccepted: path.text=api.localPath(selectedFolder)
        }
        property string op: "backup"
        function choose(name) { op=name; path.text=""; open() }
        ColumnLayout {
            width: parent.width
            spacing: win.t.padding
            Caption { text: "Library & backups"; font.pixelSize: win.t.size+4*win.zoom }
            TextEdit { text: win.s.library; color: win.t.muted; readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap; Layout.fillWidth: true }
            Flow {
                Layout.fillWidth: true
                Repeater {
                    model: ["backup","restore","import","export"]
                    Btn {
                        required property string modelData
                        enabled: modelData!=="export" || !!win.s.cid
                        text: modelData.charAt(0).toUpperCase()+modelData.slice(1)
                        selected: files.op===modelData
                        onClicked: {files.op=modelData;path.clear()}
                    }
                }
            }
            Caption {
                Layout.fillWidth: true
                wrapMode: Text.Wrap; elide: Text.ElideNone
                text: ({backup:"Save a new SQLite backup including settings and prompts.",
                    restore:"Restore a trusted LlmUi backup into an empty library. This replaces preferences.",
                    import:"Read Codex JSONL, gzip, zstd, a threads index or an archive folder. Imported chats are read-only.",
                    export:"Save this conversation as JSON including historical prompts."})[files.op]
            }
            RowLayout {
                Field { id: path; Layout.fillWidth: true; placeholderText: "Absolute path" }
                Btn { objectName: "chooseFile"; text: "File…"; selected: true; onClicked: filePicker.open() }
                Btn { text: "Folder…"; visible: files.op==="import"; selected: true; onClicked: folderPicker.open() }
            }
            RowLayout {
                Btn { text: "Close"; onClicked: files.close() }
                Btn {
                    primary: true; text: win.s.importing ? "Importing…" : "Run "+files.op
                    enabled: !!path.text && !win.s.importing
                    onClicked: if (api.act(files.op,{value:path.text})) files.close()
                }
            }
        }
    }
    Popup {
        id: toast
        parent: Overlay.overlay
        z: 100
        x: (parent.width-width)/2
        y: parent.height-height-20
        width: Math.min(parent.width-24,580)
        background: Rectangle { radius: win.t.radius; color: win.t.menu; border.color: win.t.accent }
        contentItem: Caption { id: toastLabel; wrapMode: Text.Wrap; elide: Text.ElideNone }
        Timer { id: timeout; interval: 6000; onTriggered: toast.close() }
    }
    Component.onCompleted: { zoom=Number(s.cfg.zoom)||1; box.input.forceActiveFocus() }
}
