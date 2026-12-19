import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Column {
    id: message
    required property var modelData
    property var m: modelData
    property bool user: m.role==="user"
    property bool live: m.status==="streaming"
    property string body: live ? win.answer : m.body
    property string thought: live ? win.thought : m.reasoning
    spacing: win.t.gap
    Btn {
        id: thinking
        visible: !!message.thought
        text: (checked ? "▾  " : "▸  ")+(message.live && !message.body ? "Thinking…" : "Reasoning")
        checkable: true
        ink: win.t.muted
        typeSize: win.t.size-1*win.zoom
    }
    TextEdit {
        visible: thinking.checked
        width: parent.width
        text: message.thought
        textFormat: TextEdit.PlainText
        readOnly: true
        selectByMouse: true
        wrapMode: TextEdit.Wrap
        color: win.t.muted
        font.family: win.t.font
        font.pixelSize: win.t.size-1*win.zoom
    }
    Repeater {
        model: message.m.files || []
        Btn {
            required property var modelData
            anchors.right: parent.right
            width: Math.min(implicitWidth,message.width)
            objectName: "reference"+message.m.id
            text: "▤  "+modelData.name+" · "+win.formattedSize(modelData.size)
            selected: true
            onClicked: win.readText(modelData.name,modelData.text)
        }
    }
    Activity {
        visible: message.live && !message.body
        statusText: win.activityText || "Working…"
        pulsing: win.activityPhase!=="generating"
    }
    Rectangle {
        visible: (message.user && !!message.body) || (message.live && !!message.body)
        anchors.right: parent.right
        width: message.user ? Math.min(parent.width*0.84,plain.implicitWidth+win.t.padding*2.6) : parent.width
        height: plain.contentHeight+win.t.padding*1.7
        radius: win.t.radius*1.8
        color: message.user ? win.t.bubble : "transparent"
        TextEdit {
            id: plain
            anchors.centerIn: parent
            width: parent.width-(message.user ? win.t.padding*2.6 : 0)
            text: parent.visible ? message.body : ""
            textFormat: TextEdit.PlainText
            selectByMouse: true
            readOnly: true
            wrapMode: TextEdit.Wrap
            color: win.t.text
            font.family: win.t.font
            font.pixelSize: win.t.size
        }
    }
    Repeater {
        model: message.user || message.live ? [] : api.render(message.body,win.t)
        delegate: Rectangle {
            id: block
            required property var modelData
            property bool code: !!modelData.language
            width: message.width
            height: formatted.contentHeight+(code ? header.height+win.t.padding*2 : 2)
            radius: win.t.radius
            color: code ? win.t.code : "transparent"
            clip: true
            RowLayout {
                id: header
                width: parent.width
                visible: block.code
                Caption {
                    text: block.modelData.language
                    Layout.leftMargin: win.t.padding
                    Layout.fillWidth: true
                    color: win.t.muted
                    font.pixelSize: win.t.size-2*win.zoom
                }
                Btn { text: "⧉  Copy code"; typeSize: win.t.size-2*win.zoom; onClicked: api.act("copy",{value:block.modelData.raw}) }
            }
            Flickable {
                x: block.code ? win.t.padding : 0
                y: block.code ? header.height+win.t.gap : 0
                width: parent.width-2*x
                height: formatted.contentHeight+1
                contentWidth: Math.max(width,formatted.contentWidth)
                contentHeight: height
                interactive: contentWidth>width+1
                flickableDirection: Flickable.HorizontalFlick
                clip: true
                ScrollBar.horizontal: ScrollBar {}
                TextEdit {
                    id: formatted
                    width: parent.width
                    text: block.modelData.markup
                    textFormat: TextEdit.RichText
                    readOnly: true
                    selectByMouse: true
                    wrapMode: block.code ? TextEdit.NoWrap : TextEdit.Wrap
                    color: win.t.text
                    font.family: block.code ? win.t.mono : win.t.font
                    font.pixelSize: win.t.size-(block.code ? 1 : 0)
                }
            }
        }
    }
    Caption {
        visible: ["failed","stopped","interrupted"].includes(message.m.status)
        width: parent.width
        wrapMode: Text.Wrap
        elide: Text.ElideNone
        color: win.t.danger
        text: "Incomplete · "+message.m.status+"  "+(message.m.error || "")
    }
    Caption {
        visible: !!message.m.metrics.coverage && !message.live && message.m.status==="complete"
        width: parent.width
        text: visible ? "Entire document processed · "+message.m.metrics.coverage.bytes+" bytes · "+message.m.metrics.coverage.sections+(message.m.metrics.coverage.sections===1 ? " section" : " sections") : ""
        wrapMode: Text.Wrap
        color: win.t.muted
    }
    RowLayout {
        width: parent.width
        visible: !!message.m.resume && !win.s.busy
        Caption {
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: message.m.resume ? message.m.resume.covered+" of "+message.m.resume.size+" bytes processed" : ""
        }
        Btn { text: "Resume analysis"; objectName: "resumeAnalysis"; onClicked: api.act("resume",{id:message.m.id}) }
    }
    Btn {
        property var stats: message.live ? win.usage.stats : message.m.metrics
        visible: !message.user && !!stats && !!stats.input && (!stats.documentPass || !!stats.coverage)
        objectName: "stats"+message.m.id
        text: stats ? win.speed(stats) : ""
        typeSize: win.t.size-2*win.zoom
        ink: win.t.muted
        hint: "Generation and prompt performance"
        onClicked: win.statistics(stats)
    }
    component ActionButton: Btn {
        id: action
        typeSize: 18*win.zoom
        ink: win.t.muted
        padding: 0
        width: height
        // Fallback symbol fonts place the glyphs differently within the same line.
        TextMetrics { id: metrics; font: action.contentItem.font; text: action.text }
        readonly property rect bounds: metrics.tightBoundingRect
        topPadding: height/2-contentItem.baselineOffset-bounds.y-bounds.height/2
        bottomPadding: -topPadding
    }
    Row {
        spacing: win.t.gap
        x: message.user ? parent.width-width : 0
        visible: !message.live
        ActionButton { text: "⧉"; hint: "Copy message"; onClicked: api.act("copy",{value:message.body}) }
        ActionButton {
            visible: !win.s.chat.source
            objectName: (message.user ? "edit" : "regen")+message.m.id
            text: message.user ? "✎" : "↻"
            hint: message.user ? "Edit in a new branch" : "Regenerate in a new branch"
            enabled: !win.s.busy
            onClicked: message.user ? win.editMessage(message.m) : win.send("",message.m.id)
        }
        ActionButton {
            objectName: "inspect"+message.m.id
            visible: !!message.m.request
            text: "ⓘ"; hint: "Instructions used"
            onClicked: win.inspect(message.m.request)
        }
        Caption {
            height: parent.height
            font.pixelSize: win.t.size-3*win.zoom
            color: win.t.muted
            // Keep the displayed clock for both SQLite and imported ISO stamps.
            text: {
                const stamp = message.m.stamp || ""
                const parts = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})/.exec(stamp)
                return parts ? parts[4]+" "+parts[3]+"/"+parts[2]+"/"+parts[1] : stamp.slice(0,16)
            }
        }
    }
}
