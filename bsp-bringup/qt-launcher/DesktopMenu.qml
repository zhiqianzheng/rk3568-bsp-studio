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
    property string selectedTask: ""
    readonly property string tasksTitle: "任务管理器"
    readonly property string closeLabel: "关闭"
    property bool showSelection: false
    property color selectionColor
    signal closePage(int index)
    visible: mode !== ""

    function refresh() {
        var list = desktopControls.running()
        if (currentPage >= 0 && !list.some(function(r) { return r.page === currentPage }))
            list.unshift({page: currentPage, pid: 0})
        if (JSON.stringify(rows) !== JSON.stringify(list)) {
            rows = list
            if (taskIndex() < 0) selectedTask = ""
            if (selectedTask) Qt.callLater(revealTask)
        }
    }
    function show(which) {
        action = ""; notice = ""
        selectedTask = ""
        mode = mode === which ? "" : which
        if (mode === "tasks") refresh()
    }
    function taskId(row) { return [row.page, row.pid, row.birth || ""].join("/") }
    function taskIndex() {
        return rows.findIndex(function(row) { return taskId(row) === selectedTask })
    }
    function taskTitle(row) {
        if (row.page === -2) return row.name
        if (row.page === -3) return "语音播报"
        return apps[row.page].title
    }
    function focusedTitle() {
        var index = taskIndex()
        return index < 0 ? closeLabel : taskTitle(rows[index])
    }
    function revealTask() {
        var index = taskIndex()
        if (index >= 0) taskList.positionViewAtIndex(index, ListView.Contain)
    }
    function endTask(row) {
        desktopControls.stop(row.page, row.pid, row.birth || "")
        closePage(row.page)
        refresh()
    }
    function navigate(key) {
        if (key === "#") {
            if (mode === "power" && action) action = ""
            else mode = ""
        } else if (mode === "tasks") {
            var previous = selectedTask
            refresh()
            var index = taskIndex()
            if (key === "↓" && index + 1 < rows.length) {
                selectedTask = taskId(rows[index + 1])
                revealTask()
            } else if (key === "↑" && index >= 0) {
                selectedTask = index > 0 ? taskId(rows[index - 1]) : ""
                revealTask()
            } else if (key === "OK" && previous === selectedTask) {
                if (index >= 0) endTask(rows[index])
                else mode = ""
            }
        }
    }
    function nameOf(key) { return key === "off" ? "关机" : key === "reboot" ? "重启" : "休眠" }
    Timer { interval: 700; repeat: true; running: menu.mode === "tasks"; onTriggered: menu.refresh() }
    MouseArea { anchors.fill: parent; onClicked: menu.mode = "" }
    component Key: Rectangle {
        property string label
        property string remoteLabel: label
        property bool selected: false
        signal tapped()
        width: 98; height: 46; radius: 8; color: touch.pressed ? "#416074" : "#2d4859"
        border.width: selected && menu.showSelection ? 3 : 0; border.color: menu.selectionColor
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
            Item {
                width: parent.width; height: menu.mode === "tasks" ? 46 : 30
                Text { anchors.verticalCenter: parent.verticalCenter; text: menu.mode === "tasks" ? menu.tasksTitle : "电源"; font.family: menu.typeface; color: "white"; font.pixelSize: 23 }
                Key {
                    anchors.right: parent.right; visible: menu.mode === "tasks"
                    label: menu.closeLabel; selected: !menu.selectedTask; onTapped: menu.mode = ""
                }
            }
            Text { visible: menu.mode === "tasks" && !menu.rows.length; text: "当前没有运行的应用"; color: "#c5d9e3"; font.family: menu.typeface; font.pixelSize: 18 }
            ListView {
                id: taskList
                width: parent.width; visible: menu.mode === "tasks"; height: visible ? Math.min(count*58, 330) : 0
                clip: true; model: menu.rows
                delegate: Item {
                    width: ListView.view.width; height: 58
                    Text { anchors.verticalCenter: parent.verticalCenter; color: "white"; font.family: menu.typeface; font.pixelSize: 18
                        text: menu.taskTitle(modelData) + (modelData.pid > 0 ? "  ·  PID " + modelData.pid : "") }
                    Key { anchors {right: parent.right; verticalCenter: parent.verticalCenter} label: "结束"
                        selected: menu.selectedTask === menu.taskId(modelData)
                        onTapped: menu.endTask(modelData) }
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
