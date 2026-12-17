import QtQuick
import QtQuick.Layouts
Sheet {
    id: page
    property bool compacting: false
    onOpened: { compacting=false; summary.text="" }
    ColumnLayout {
        width: parent.width
        spacing: win.t.padding
        Caption { text: "Context window"; font.pixelSize: win.t.size+5*win.zoom }
        Caption {
            Layout.fillWidth: true
            wrapMode: Text.Wrap; elide: Text.ElideNone
            text: win.usage.details
        }
        Caption {
            visible: page.compacting
            text: "Replace completed turns through the latest complete reply with this summary in future requests. Saved messages and files remain intact."
            Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone; color: win.t.muted
        }
        Area {
            visible: page.compacting; id: summary
            Layout.fillWidth: true; Layout.preferredHeight: Math.min(175,win.height*0.24)
            placeholder: "Enter the summary to send instead of earlier turns"
        }
        RowLayout {
            Btn { text: "Close"; onClicked: page.close() }
            Item { Layout.fillWidth: true }
            Btn {
                enabled: !!win.s.cid && !win.s.chat.source && !win.s.busy
                primary: true; text: page.compacting ? "Use summary" : "Compact history…"
                onClicked: {
                    if (!page.compacting) page.compacting=true
                    else if (api.act("compact",{value:summary.text})) page.close()
                }
            }
        }
    }
}
