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
    function formattedSize(size) { return size<1024 ? size+" B" : (size/1024).toFixed(1)+" KiB" }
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
    property var historyRows: api.history()
    property int columnWidth: Math.min(780*zoom,main.width-2*t.padding*2)
    color: t.bg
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
        if (!api.act("open",{id:cid,pid:pid})) return
        box.input.text=drafts[key()] || ""
        if (width<800) sidebar=false
        follow=true
        Qt.callLater(bottom)
        box.input.forceActiveFocus()
    }
    function bottom() { timeline.positionViewAtEnd() }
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
            if (!refreshHistory) return
            win.historyRows=api.history()
            if (win.follow) Qt.callLater(win.bottom)
            else Qt.callLater(function(){timeline.contentY=timeline.originY+y;timeline.returnToBounds()})
        }
        function onFilesChanged(files) { win.attachedFiles=files; if (files.length) box.input.forceActiveFocus() }
        function onContextChanged(data) { win.usage=data }
        function onProgress(body,reason) { win.answer=body; win.thought=reason }
        function onNotice(message) { win.notify(message) }
        function onToolActivity(activity) { if (workspaceSheet.opened) workspaceSheet.refresh() }
    }
    Shortcut { sequence: "Ctrl+N"; onActivated: win.openChat(0,0) }
    Shortcut { sequence: "Ctrl+K"; onActivated: {win.sidebar=true; rail.find()} }
    Shortcut { sequence: "Ctrl+B"; onActivated: win.sidebar=!win.sidebar }
    Shortcut { sequence: "Ctrl+,"; onActivated: prefs.open() }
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
            visible: !win.s.cid
            anchors.horizontalCenter: parent.horizontalCenter
            width: win.columnWidth
            y: box.y-height-win.t.padding*2
            horizontalAlignment: win.s.pid ? Text.AlignLeft : Text.AlignHCenter
            text: win.s.pid ? "▱  "+win.s.project.name : "Where should we begin?"
            font.pixelSize: win.t.size+12*win.zoom
            font.weight: Font.Medium
        }
        Composer {
            id: box
            visible: !win.s.chat.source
            width: win.columnWidth
            anchors.horizontalCenter: parent.horizontalCenter
            y: win.s.cid ? main.height-height-36 : win.s.pid ? Math.min(main.height/3,150) : main.height/2-height/2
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
            y: box.y+box.height+win.t.padding
            width: win.columnWidth
            height: parent.height-y-win.t.padding
            anchors.horizontalCenter: parent.horizontalCenter
            RowLayout {
                Btn { text: "Chats"; selected: true; rounding: height/2 }
                Btn { text: "Project settings"; ink: win.t.muted; onClicked: win.editProject(win.s.project) }
            }
            ListView {
                id: overview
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
            ScrollBar.vertical: ScrollBar { onPressedChanged: if (pressed) win.follow=false }
            header: Btn {
                x: (timeline.width-width)/2
                visible: win.s.older
                height: visible ? implicitHeight : win.t.padding
                text: "Load earlier messages"
                onClicked: {
                    win.follow=false
                    const count=timeline.count
                    api.act("older",{})
                    Qt.callLater(function(){timeline.positionViewAtIndex(timeline.count-count,ListView.Beginning)})
                }
            }
            delegate: Message { x: (timeline.width-width)/2; width: win.columnWidth }
            onMovementStarted: win.follow=false
            onMovementEnded: win.follow=atYEnd
            onContentHeightChanged: if (win.follow && visible) Qt.callLater(win.bottom)
        }
        Btn {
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
        id: attachmentPicker
        fileMode: FileDialog.OpenFiles
        onAccepted: api.attach(selectedFiles)
    }
    DropArea {
        anchors.fill: parent
        onDropped: drop => {
            if (drop.hasUrls && api.attach(drop.urls)) drop.acceptProposedAction()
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
            Choice { visible: options.d.kind==="project"; text: "Project settings"; onClicked: win.editProject(options.d) }
            Choice { visible: options.d.kind==="chat"; text: "Rename"; onClicked: { renameField.text=options.d.title; renameDialog.open() } }
            Choice { visible: options.d.kind==="chat"; objectName: "move"; text: "Move to project"; onClicked: moveDialog.open() }
            Choice { visible: options.d.kind==="chat" && options.d.id===win.s.cid; text: "Export conversation"; onClicked: files.choose("export") }
            Choice { visible: options.d.kind==="new"; text: "New project"; onClicked: win.editProject({}) }
            Choice { text: "Current instructions"; onClicked: win.inspect("") }
            Choice { text: "Memory"; onClicked: memoryPanel.open() }
            Choice { text: "Settings"; onClicked: prefs.open() }
            Choice { visible: options.d.kind==="project"; text: "Delete project"; ink: win.t.danger; onClicked: confirmDelete.open() }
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
        property int pid
        ColumnLayout {
            width: parent.width
            spacing: win.t.padding
            Caption { text: projectDialog.pid ? "Project settings" : "New project"; font.pixelSize: win.t.size+5*win.zoom }
            Field { id: projectName; objectName: "projectName"; Layout.fillWidth: true; placeholderText: "Project name" }
            Caption { text: "Instructions" }
            Area {
                id: projectPrompt; objectName: "projectPrompt"
            Layout.fillWidth: true; Layout.preferredHeight: Math.min(210*zoom,win.height*0.28)
                placeholder: "Applies to future requests here. Leave empty for no system prompt."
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
            Caption { text: "Chats will move outside projects and use the default prompt."; wrapMode: Text.Wrap; Layout.fillWidth: true }
            RowLayout {
                Btn { text: "Cancel"; onClicked: confirmDelete.close() }
                Btn { text: "Delete project"; ink: win.t.danger; onClicked: if (api.act("delete",{id:options.d.id})) confirmDelete.close() }
            }
        }
    }
    Sheet {
        id: editor
        property int mid
        property string mode
        ColumnLayout {
            width: parent.width
            Caption { text: editor.mode; font.pixelSize: win.t.size+4*win.zoom }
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
