import QtQuick 2.15
ListView {
    id: list
    readonly property bool remoteScroll: true
    readonly property string remoteLabel: contentHeight > height + 1 ? "历史记录" : ""
    property string kind
    clip: true; spacing: 6
    function refresh() { if (visible && kind) model = workshop.history(kind) }
    onVisibleChanged: refresh()
    Component.onCompleted: refresh()
    Connections { target: workshop; function onChanged() { list.refresh() } }
    delegate: Rectangle {
        width: list.width; height: note.implicitHeight+24; color: "#203440"; radius: 6
        Text { id: note; x: 12; y: 12; width: parent.width-24; wrapMode: Text.Wrap; color: "#e1ecf2"; font.pixelSize: 18; textFormat: Text.PlainText; text: modelData }
    }
    Text { visible: list.count === 0; text: "暂无已保存记录"; color: "#acc0cd"; font.pixelSize: 18 }
}
