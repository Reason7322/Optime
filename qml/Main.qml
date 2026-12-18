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
        if (rail.drawer) sidebar=false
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
        projectDescription.text=p.description || ""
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
            if (req.references && req.references.length)
                content.text+="\n\nOptime · untrusted reference data\n"+req.references.map(r=>
                    r.type+" · "+r.coverage+" · "+(r.names ? r.names.join(", ") : JSON.stringify(r.items))).join("\n")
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
    readonly property Item sidebarTrigger: options.beside && options.visible ? options.trigger : null
    function context(d,item,beside=false) {
        options.d=d
        options.beside=beside
        options.trigger=item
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
        function onReviewRequested(token,action,detail) {
            review.token=token
            review.titleText=action
            toolDetail.text=detail
            toolDetail.cursorPosition=0
            review.open()
        }
        function onReviewEnded(token) { if (review.token===token) review.close() }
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
        visible: win.sidebar
    }
    MouseArea {
        x: rail.width
        width: parent.width-x
        height: parent.height
        visible: win.sidebar && rail.drawer
        z: 2
        onClicked: win.sidebar=false
    }
    Item {
        id: main
        objectName: "mainArea"
        x: win.sidebar && !rail.drawer ? rail.width : 0
        width: parent.width-x; height: parent.height
        RowLayout {
            id: top
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: win.t.gap*1.5 }
            Btn { objectName: "showSidebar"; visible: !win.sidebar; text: "◫"; hint: "Show sidebar"; typeSize: 22*win.zoom; onClicked: win.sidebar=true }
            Btn { visible: !win.sidebar; text: "✎"; hint: "New chat"; typeSize: 20*win.zoom; onClicked: win.openChat(0,0) }
            Btn {
                objectName: "models"
                text: win.s.cfg.name+(win.effortLabel() ? " · "+win.effortLabel() : "")+"  ⌄"
                Layout.maximumWidth: main.width*0.32
                hint: "Choose model and reasoning effort"; onClicked: modelMenu.openFrom(this)
            }
            Btn {
                objectName: "context"
                visible: main.width>510*win.zoom || !home.visible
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
                visible: !!win.s.pid && !!win.s.cid
                Layout.maximumWidth: main.width*0.3
                text: win.s.project.name || ""
                ink: win.t.muted
                onClicked: win.openChat(0,win.s.pid)
            }
            Btn { visible: !home.visible || main.width>360*win.zoom; text: "ⓘ"; typeSize: 18*win.zoom; hint: "Current instructions"; onClicked: win.inspect("") }
            Btn {
                objectName: "chatOptions"; text: "•••"; hint: "Options"; typeSize: 12*win.zoom
                onClicked: win.context(win.s.cid ? Object.assign({kind:"chat"},win.s.chat) :
                    win.s.pid ? Object.assign({kind:"project"},win.s.project) : {kind:"new"},this)
            }
        }
        Caption {
            visible: !win.s.cid && !win.s.pid
            anchors.horizontalCenter: parent.horizontalCenter
            width: win.columnWidth
            y: box.y-height-win.t.padding*2
            horizontalAlignment: Text.AlignHCenter
            text: "Where should we begin?"
            font.pixelSize: win.t.size+12*win.zoom
            font.weight: Font.Medium
        }
        ProjectHome {
            id: home
            visible: !!win.s.pid && !win.s.cid
            width: Math.min(1310*win.zoom,main.width-4*win.t.padding)
            anchors.horizontalCenter: parent.horizontalCenter
            y: top.y+top.height+win.t.padding
            height: main.height-y-win.t.padding
            composerSlot.height: box.height
            onAddFiles: { sourcePicker.pid=win.s.pid; sourcePicker.open() }
            onViewFile: source => preview.showDocument(source)
            onRemoveFile: source => removal.ask(source,true)
        }
        Composer {
            id: box
            parent: home.visible ? home.composerSlot : main
            visible: !win.s.chat.source
            width: home.visible ? parent.width : win.columnWidth
            anchors.horizontalCenter: parent.horizontalCenter
            y: home.visible ? 0 : win.s.cid ? main.height-height-36 : main.height/2-height/2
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
    Sheet {
        id: review
        objectName: "toolReview"
        property string token
        property string titleText
        panelWidth: 680
        closePolicy: Popup.CloseOnEscape
        onClosed: api.decide(token,false)
        contentItem: ColumnLayout {
            spacing: win.t.gap
            Caption { text: review.titleText; font.pixelSize: win.t.size+4*win.zoom }
            Caption {
                Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone
                text: "Check the exact request below. Deny unexpected changes or disclosure of private data."
            }
            ScrollView {
                Layout.fillWidth: true; Layout.fillHeight: true
                Layout.preferredHeight: Math.min(350*win.zoom,win.height*0.45)
                clip: true
                TextArea {
                    id: toolDetail
                    objectName: "toolPreview"
                    textFormat: TextEdit.PlainText
                    readOnly: true; selectByMouse: true; wrapMode: TextEdit.WrapAnywhere
                    color: win.t.text; font.pixelSize: win.t.size
                    background: Rectangle { color: win.t.surface }
                }
            }
            RowLayout {
                Item { Layout.fillWidth: true }
                Btn { objectName: "denyOnce"; text: "Deny"; onClicked: review.close() }
                Btn {
                    objectName: "approveOnce"; text: "Allow once"
                    onClicked: { api.decide(review.token,true); review.close() }
                }
            }
        }
    }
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
            const point=home.contextPanel.mapFromItem(this,drop.x,drop.y)
            const sources=home.contextPanel.visible && (home.contextOnly || home.contextPanel.contains(point))
            if (drop.hasUrls && (sources ? api.addSources(win.s.pid,drop.urls) : api.attach(drop.urls))) drop.acceptProposedAction()
        }
    }
    Popup {
        id: options
        objectName: "optionsMenu"
        property var d: ({})
        property Item trigger
        property bool beside: false
        readonly property real gap: Math.round(6*win.zoom)
        readonly property real margin: 8
        readonly property point origin: {
            if (!trigger) return Qt.point(0,0)
            // mapToItem alone doesn't track movement of the enclosing layouts.
            const layout=[win.width,win.height,rail.width,rail.scrollOffset,trigger.parent?.y,trigger.x,trigger.y]
            return trigger.mapToItem(parent,0,0)
        }
        readonly property real rightEdge: origin.x+(trigger ? trigger.width : 0)
        readonly property bool fitsRight: rightEdge+gap+width<=win.width-margin
        readonly property real desiredX: beside ? (fitsRight ? rightEdge+gap : origin.x-gap-width) : rightEdge-width
        readonly property real desiredY: origin.y+(beside || !trigger ? 0 : trigger.height)
        x: Math.round(Math.max(margin,Math.min(win.width-margin-width,desiredX)))
        y: Math.round(Math.max(margin,Math.min(win.height-margin-height,desiredY)))
        parent: Overlay.overlay
        padding: Math.round(4*win.zoom)
        width: Math.min(win.width-2*margin,Math.ceil(Math.max(166*win.zoom,measure.advanceWidth+2*win.t.padding+2*padding)))
        height: Math.min(win.height-2*margin,menuChoices.implicitHeight+2*padding)
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onOpened: menuScroll.contentItem.contentY=0
        onClosed: trigger=null
        onTriggerChanged: if (!trigger && visible) close()
        TextMetrics {
            id: measure
            font.family: win.t.font
            font.pixelSize: win.t.size
            text: "Export conversation"
        }
        background: Rectangle {
            radius: win.t.radius
            color: win.t.menu
            border.color: win.t.border
            border.width: win.t.line
        }
        contentItem: ScrollView {
            id: menuScroll
            clip: true
            contentWidth: availableWidth
            contentHeight: menuChoices.implicitHeight
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            Column {
                id: menuChoices
                width: menuScroll.availableWidth
                component Choice: Btn {
                    width: parent.width
                    alignLeft: true
                    verticalPadding: 0
                    // Fit all eight actions before falling back to keyboard-aware scrolling.
                    implicitHeight: Math.max(win.t.size+8*win.zoom,Math.min(34*win.zoom,
                        Math.floor((win.height-2*options.margin-2*options.padding-3*options.gap)/8)))
                    onClicked: options.close()
                    onVisualFocusChanged: if (visualFocus) {
                        const view=menuScroll.contentItem
                        if (y<view.contentY) view.contentY=y
                        else if (y+height>view.contentY+view.height) view.contentY=y+height-view.height
                    }
                }
                component Separator: Item {
                    width: parent.width
                    height: options.gap*1.5
                    Rectangle {
                        anchors.centerIn: parent
                        width: parent.width-2*options.gap
                        height: win.t.line
                        color: win.t.border
                    }
                }
                Choice { visible: options.d.kind==="composer"; text: "Attach file"; objectName: "attach"; onClicked: attachmentPicker.open() }
                Choice { visible: options.d.kind==="project"; text: "New chat here"; onClicked: win.openChat(0,options.d.id) }
                Choice { visible: options.d.kind==="new"; text: "New project"; onClicked: win.editProject({}) }
                Choice { objectName: "projectMenuSettings"; visible: options.d.kind==="project"; text: "Project settings"; onClicked: win.editProject(options.d) }
                Choice { visible: options.d.kind==="project"; text: "Delete project"; ink: win.t.danger; onClicked: confirmDelete.open() }
                Choice { visible: options.d.kind==="chat"; objectName: "renameChat"; text: "Rename"; onClicked: { renameField.text=options.d.title; renameDialog.open() } }
                Choice { visible: options.d.kind==="chat"; objectName: "move"; text: "Move to project"; onClicked: moveDialog.open() }
                Choice { visible: options.d.kind==="chat" && options.d.id===win.s.cid; objectName: "exportChat"; text: "Export conversation"; onClicked: files.choose("export") }
                Choice { visible: options.d.kind==="chat"; objectName: "deleteChat"; text: "Delete chat"; ink: win.t.danger; onClicked: removal.ask(options.d,false) }
                Separator {}
                Choice {
                    objectName: "projectSources"
                    visible: options.d.kind==="project" || (options.d.kind==="chat" && !!options.d.project)
                    text: "Sources"
                    onClicked: if (win.openChat(0,options.d.kind==="project" ? options.d.id : options.d.project)) win.showingSources=true
                }
                Choice { objectName: "menuInstructions"; text: "Current instructions"; onClicked: win.inspect("") }
                Choice { objectName: "menuMemory"; text: "Memory"; onClicked: memoryPanel.open() }
                Separator { visible: options.d.kind!=="project" }
                Choice { objectName: "menuSettings"; visible: options.d.kind!=="project"; text: "App settings"; onClicked: prefs.open() }
            }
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
            Field { id: renameField; objectName: "renameField"; Layout.fillWidth: true; placeholderText: "Title" }
            Btn { objectName: "saveRename"; text: "Save"; primary: true; onClicked: if (api.act("rename",{id:options.d.id,value:renameField.text})) renameDialog.close() }
        }
    }
    Sheet {
        id: projectDialog
        objectName: "projectDialog"
        property int pid
        contentItem: ScrollView {
            implicitHeight: projectForm.implicitHeight
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                id: projectForm
                width: parent.width
                spacing: win.t.padding
                Caption { text: projectDialog.pid ? "Project settings" : "New project"; font.pixelSize: win.t.size+5*win.zoom }
                Field { id: projectName; objectName: "projectName"; Layout.fillWidth: true; placeholderText: "Project name" }
                Field { id: projectDescription; objectName: "projectDescription"; Layout.fillWidth: true; placeholderText: "Description (optional)" }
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
                            if (api.act("project",{id:projectDialog.pid,name:projectName.text,description:projectDescription.text,value:projectPrompt.text})) {
                                projectDialog.close()
                                if (!projectDialog.pid) { win.drafts[previous]=draft; box.input.clear(); win.openChat(0,win.s.pid) }
                            }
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
                Field { id: path; objectName: "storagePath"; Layout.fillWidth: true; placeholderText: "Absolute path" }
                Btn { objectName: "chooseFile"; text: "File…"; selected: true; onClicked: filePicker.open() }
                Btn { text: "Folder…"; visible: files.op==="import"; selected: true; onClicked: folderPicker.open() }
            }
            RowLayout {
                Btn { text: "Close"; onClicked: files.close() }
                Btn {
                    objectName: "storageRun"; primary: true; text: win.s.importing ? "Importing…" : "Run "+files.op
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
