import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Templates as T

// Mouse-only overlay. The underlying text items still own selection and editing.
MouseArea {
    id: area
    objectName: "conversationScroll"
    required property ListView view
    required property real wheelSpeed
    required property real sensitivity
    width: parent.width
    y: view.y
    height: view.height
    visible: view.visible
    acceptedButtons: Qt.MiddleButton
    property bool scrolling: false
    property point origin
    readonly property int chat: win.s.cid
    readonly property real distance: scrolling ? pointer.point.scenePosition.y-mapToItem(null,0,origin.y).y : 0
    readonly property real speed: Math.sign(distance)*Math.min(3600,
        Math.pow(Math.max(0,Math.abs(distance)-9*win.zoom),1.35)*1.8*sensitivity/100)
    function stop() { scrolling=false }
    onChatChanged: stop()
    onVisibleChanged: if (!visible) stop()
    Connections {
        target: win
        function onActiveChanged() { if (!win.active) area.stop() }
        function onClosing() { area.stop() }
    }
    function interactive(x,y) {
        let node=view.contentItem
        while (node) {
            const p=mapToItem(node,x,y)
            if (node instanceof T.AbstractButton || node instanceof TextInput ||
                node instanceof T.ScrollBar || (node instanceof TextEdit &&
                (!node.readOnly || node.linkAt(p.x,p.y)))) return true
            const child=node.childAt(p.x,p.y)
            node=node instanceof Flickable && !(child instanceof T.ScrollBar && child.size<1)
                ? node.contentItem : child
        }
        return false
    }
    onPressed: mouse => {
        if (scrolling) { stop(); return }
        if (interactive(mouse.x,mouse.y)) { mouse.accepted=false; return }
        view.cancelFlick()
        origin=Qt.point(mouse.x,mouse.y)
        scrolling=true
    }
    onWheel: wheel => {
        stop()
        const pixels=wheel.pixelDelta.y
        wheel.accepted=!!pixels || !!wheel.angleDelta.y
        if (!wheel.accepted) return
        view.cancelFlick()
        // Pixel deltas already express precise displacement, including momentum.
        const step=3*win.t.size*1.3
        view.scrollBy(-(pixels || wheel.angleDelta.y/120*step*wheelSpeed/100))
    }
    HoverHandler {
        id: pointer
        parent: win.contentItem
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
    }
    MouseArea {
        parent: win.contentItem
        anchors.fill: parent
        z: 1000
        enabled: area.scrolling
        acceptedButtons: Qt.LeftButton | Qt.MiddleButton
        onPressed: mouse => {
            const local=mapToItem(area,mouse.x,mouse.y)
            area.stop()
            // Let presses outside the timeline reach inputs and navigation.
            if (!area.contains(local)) mouse.accepted=false
        }
    }
    Shortcut { sequence: "Escape"; enabled: area.scrolling; onActivated: area.stop() }
    FrameAnimation {
        running: area.scrolling && pointer.hovered &&
                 (area.speed<0 ? !area.view.atYBeginning : area.speed>0 && !area.view.atYEnd)
        onTriggered: area.view.scrollBy(area.speed*Math.min(0.05,frameTime))
    }
    Rectangle {
        objectName: "scrollAnchor"
        visible: area.scrolling
        width: Math.round(34*win.zoom); height: width; radius: width/2
        x: area.origin.x-radius; y: area.origin.y-radius
        color: win.t.dialog; border.color: win.t.accent
        Rectangle { anchors.centerIn: parent; width: 4*win.zoom; height: width; radius: width/2; color: win.t.text }
        Repeater {
            model: [-1,1]
            Caption {
                required property int modelData
                anchors.centerIn: parent
                anchors.verticalCenterOffset: modelData*9*win.zoom
                text: modelData<0 ? "▴" : "▾"
                color: area.speed*modelData>0 ? win.t.accent : win.t.muted
                font.pixelSize: 12*win.zoom
            }
        }
    }
}
