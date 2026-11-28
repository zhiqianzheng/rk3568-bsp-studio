import QtQuick 2.15

Item {
    id: menu
    property string mode: ""
    property string action: ""
    property string notice: ""
    property int topInset
    property int currentPage
    property var apps
    property var rows: []
    property string typeface
    signal closePage(int index)
    visible: mode !== ""

    function refresh() {
        var list = desktopControls.running()
        if (currentPage >= 0 && !list.some(function(r) { return r.page === currentPage }))
            list.unshift({page: currentPage, pid: 0})
        rows = list
    }
    function show(which) {
        action = ""; notice = ""
        mode = mode === which ? "" : which
        if (mode === "tasks") refresh()
    }
    function nameOf(key) { return key === "off" ? "关机" : key === "reboot" ? "重启" : "休眠" }
    Timer { interval: 700; repeat: true; running: menu.mode === "tasks"; onTriggered: menu.refresh() }
    MouseArea { anchors.fill: parent; onClicked: menu.mode = "" }
    component Key: Rectangle {
        property string label
        signal tapped()
        width: 98; height: 46; radius: 8; color: touch.pressed ? "#416074" : "#2d4859"
        Text { anchors.centerIn: parent; text: parent.label; color: "white"; font.family: menu.typeface; font.pixelSize: 18 }
        MouseArea { id: touch; anchors.fill: parent; onClicked: parent.tapped() }
    }
    Rectangle {
        anchors { top: parent.top; right: parent.right; rightMargin: 12; topMargin: menu.topInset + 6 }
        width: 422
        height: column.height + 32; radius: 12; color: "#203442"; border.color: "#3c5766"
        MouseArea { anchors.fill: parent }
        Column {
            id: column
            x: 16; y: 16; width: parent.width - 32; spacing: 10
            Text { text: menu.mode === "tasks" ? "任务管理器" : "电源"; font.family: menu.typeface; color: "white"; font.pixelSize: 23 }
            Text { visible: menu.mode === "tasks" && !menu.rows.length; text: "当前没有运行的应用"; color: "#c5d9e3"; font.family: menu.typeface; font.pixelSize: 18 }
            ListView {
                width: parent.width; visible: menu.mode === "tasks"; height: visible ? Math.min(count*58, 330) : 0
                clip: true; model: menu.rows
                delegate: Item {
                    width: ListView.view.width; height: 58
                    Text { anchors.verticalCenter: parent.verticalCenter; color: "white"; font.family: menu.typeface; font.pixelSize: 18
                        text: (modelData.page === -2 ? modelData.name : modelData.page === 31 ? "语音播报" : menu.apps[modelData.page].title)
                              + (modelData.pid > 0 ? "  ·  PID " + modelData.pid : "") }
                    Key { anchors {right: parent.right; verticalCenter: parent.verticalCenter} label: "结束"; onTapped: {
                        var page = modelData.page, pid = modelData.pid
                        desktopControls.stop(page, pid, modelData.birth || "")
                        menu.closePage(page)
                        menu.refresh()
                    } }
                }
            }
            Row {
                visible: menu.mode === "power" && !menu.action; spacing: 12
                Repeater { model: ["sleep","reboot","off"]; Key { label: menu.nameOf(modelData); onTapped: menu.action = modelData } }
            }
            Text { visible: menu.mode === "power" && menu.action !== ""; color: "white"; font.family: menu.typeface; font.pixelSize: 19
                text: "确认" + menu.nameOf(menu.action) + "开发板？" }
            Row { visible: menu.mode === "power" && menu.action !== ""; spacing: 12
                Key { label: "取消"; onTapped: menu.action = "" }
                Key { label: "确认"; onTapped: {
                    var key = menu.action; menu.action = ""
                    menu.notice = desktopControls.power(key)
                    if (!menu.notice) menu.mode = ""
                } }
            }
            Text { visible: menu.notice !== ""; text: menu.notice; color: "#ffd196"; width: parent.width; wrapMode: Text.Wrap }
        }
    }
}
