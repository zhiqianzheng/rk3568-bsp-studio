import QtQuick 2.15
Item {
    id: page
    property string kind
    property string primary
    property string secondary
    property int tab: 0
    readonly property bool remoteModal: tab !== 0
    function remoteBack() { Qt.inputMethod.hide(); tab = 0 }
    property string exportStatus: ""
    onTabChanged: exportStatus=""
    default property alias pages: stack.data
    Row { x: 28; y: 12; spacing: 8
        Repeater { model: [page.primary, page.secondary, "历史记录"]
            WorkButton { label: modelData; color: index===page.tab ? "#32685f" : "#253b49"; onTapped: { Qt.inputMethod.hide(); page.tab=index } }
        }
    }
    WorkButton { x: 415; y: 12; visible: page.tab===2; label:"导出 CSV"; onTapped: page.exportStatus=workshop.exportCsv(page.kind) }
    Text { x: 544; y: 24; visible: page.tab===2; text: page.exportStatus; color:"#a2cfbf"; font.pixelSize:15 }
    Item { id: stack; anchors { fill: parent; topMargin: 66; leftMargin: 28; rightMargin: 28; bottomMargin: 14 } }
    WorkHistory { anchors.fill: stack; visible: page.tab===2; kind: page.kind }
}
