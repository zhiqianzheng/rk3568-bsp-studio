import QtQuick 2.15

Item {
    id: panel
    property string typeface
    readonly property var weatherState: weatherPanel.state
    readonly property var report: weatherState.report || ({})
    onVisibleChanged: {
        weatherPanel.set_active(visible)
        if (!visible && query)
            query.focus = false
    }

    component Action: Rectangle {
        id: action
        property string label
        property string remoteLabel: label
        signal tapped()
        height: 42
        radius: 7
        color: input.pressed ? "#42617a" : "#293e51"
        opacity: enabled ? 1 : 0.48
        Text {
            anchors.centerIn: parent
            text: action.label
            textFormat: Text.PlainText
            font.family: panel.typeface
            font.pixelSize: 17
            color: "#f0f6fb"
        }
        MouseArea { id: input; anchors.fill: parent; onClicked: action.tapped() }
    }

    component Label: Text {
        font.family: panel.typeface
        font.pixelSize: 17
        color: "#d3e4ef"
        textFormat: Text.PlainText
    }

    function searchCity() {
        Qt.inputMethod.commit()
        Qt.inputMethod.hide()
        query.focus = false
        weatherPanel.search(query.text)
    }

    Column {
        id: header
        anchors { top: parent.top; left: parent.left; right: parent.right; margins: 22 }
        spacing: 9
        Row {
            width: parent.width
            spacing: 9
            Rectangle {
                width: parent.width - 430
                height: 44
                radius: 7
                color: "#0e1b26"
                border.color: query.activeFocus ? "#80cbd4" : "#3b5b74"
                Label {
                    visible: !query.text.length && !query.inputMethodComposing
                    anchors { verticalCenter: parent.verticalCenter; left: parent.left; leftMargin: 10 }
                    color: "#9ab2c6"
                    text: "城市名或拼音，例如 Shenzhen"
                    elide: Text.ElideRight
                    width: parent.width - 18
                }
                TextInput {
                    id: query
                    property string remoteLabel: "城市名称"
                    objectName: "weatherCity"
                    anchors { fill: parent; leftMargin: 10; rightMargin: 10 }
                    verticalAlignment: TextInput.AlignVCenter
                    color: "#f0f6fb"
                    font.family: panel.typeface
                    font.pixelSize: 19
                    maximumLength: 60
                    clip: true
                    onAccepted: panel.searchCity()
                }
            }
            Action { width: 110; label: "搜索城市"; onTapped: panel.searchCity() }
            Action { width: 176; label: panel.weatherState.locating ? "停止定位" : "北斗定位"; onTapped: {
                    query.focus = false
                    Qt.inputMethod.hide()
                    weatherPanel.locate()
                } }
            Action { width: 110; label: "更新"; enabled: !!panel.weatherState.place.name && !panel.weatherState.busy; onTapped: weatherPanel.refresh() }
        }
        Label {
            width: parent.width
            text: panel.weatherState.status || (panel.report.updated ? "当地更新 " + panel.report.updated : "")
            color: "#aac0d0"
            elide: Text.ElideRight
        }
    }

    Flickable {
        readonly property bool remoteScroll: true
        readonly property string remoteLabel: contentHeight > height + 1 ? "天气预报" : ""
        anchors { top: header.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; margins: 22 }
        contentHeight: details.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        Column {
            id: details
            width: parent.width
            spacing: 9
            Repeater {
                model: panel.weatherState.matches || []
                delegate: Action {
                    width: details.width
                    label: modelData.name
                    onTapped: weatherPanel.select(index)
                }
            }
            Rectangle {
                width: details.width
                height: 123
                radius: 10
                color: "#1c2d3b"
                visible: !!panel.report.updated && !panel.weatherState.matches.length
                Column {
                    anchors { fill: parent; margins: 13 }
                    spacing: 8
                    Label {
                        text: panel.weatherState.place.name + "   " + panel.report.temperature + " °C · " + panel.report.condition
                        font.pixelSize: 26
                        font.bold: true
                        color: "#9fdfdf"
                    }
                    Label {
                        text: (panel.report.feels === null ? "" : "体感 " + panel.report.feels + "°C   ") + "湿度 " + panel.report.humidity +
                              "%   风速 " + panel.report.wind + " km/h   ·   " + (panel.weatherState.place.source || "")
                    }
                    Label { text: "未来 5 天   ·   降水概率" }
                }
                Action {
                    visible: !!panel.report.timezone
                    anchors { right: parent.right; bottom: parent.bottom; margins: 13 }
                    width: 205
                    label: "北京时间设置"
                    onTapped: window.openPage(37)
                }
            }
            Row {
                width: details.width
                spacing: 8
                visible: !panel.weatherState.matches.length
                Repeater {
                    model: panel.report.days || []
                    delegate: Rectangle {
                        width: (details.width - 32) / 5
                        height: 112
                        radius: 8
                        color: "#1c2d3b"
                        Column {
                            anchors { fill: parent; margins: 10 }
                            spacing: 4
                            Label { text: index === 0 ? "今天" : modelData.date.slice(5); color: "#9fdfdf" }
                            Label { text: modelData.condition }
                            Label { text: modelData.low + "° / " + modelData.high + "°" }
                            Label { text: "降水 " + (modelData.rain === null ? "—" : modelData.rain + "%") }
                        }
                    }
                }
            }
            Label {
                visible: !!panel.report.updated && !panel.weatherState.matches.length
                font.pixelSize: 13
                color: "#aac0d0"
                text: "天气数据  " + (panel.report.provider || "")
            }
        }
    }
}
