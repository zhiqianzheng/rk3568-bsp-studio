import QtQuick 2.15

Item {
    id: panel
    property var controller
    property var hotspot
    property string typeface
    readonly property var status: controller.state
    readonly property var accessPoint: hotspot.state
    readonly property bool stationVisible: visible && accessPoint.mode !== "ap" &&
        accessPoint.mode !== "starting-ap" && accessPoint.mode !== "returning-sta" && !accessPoint.busy
    property var selected: null

    onVisibleChanged: {
        hotspot.set_active(visible)
        if (!visible) {
            clearSelection()
            keyboard.visible = false
        }
    }
    onStationVisibleChanged: controller.set_active(stationVisible)

    function clearSelection() {
        selected = null
        password.text = ""
    }

    component Label: Text {
        font.family: panel.typeface
        font.pixelSize: 16
        color: "#edf5fb"
    }

    component Button: Rectangle {
        id: button
        property string text
        property string remoteLabel: text
        signal tapped
        width: 104
        height: 42
        radius: 7
        opacity: enabled ? 1 : 0.48
        color: press.pressed ? "#416481" : "#29465e"
        Label { anchors.centerIn: parent; text: button.text }
        MouseArea { id: press; anchors.fill: parent; onClicked: button.tapped() }
    }

    Row {
        id: modeBar
        anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 24; rightMargin: 24; topMargin: 15 }
        spacing: 12
        Button {
            objectName: "wifiStationMode"
            width: 145
            text: "客户端模式"
            enabled: panel.accessPoint.mode === "ap" && !panel.accessPoint.busy
            onTapped: panel.hotspot.set_hotspot(false)
        }
        Button {
            objectName: "wifiApMode"
            width: 145
            text: panel.accessPoint.mode === "ap" ? "热点已开启" : "开启热点（AP）"
            enabled: panel.accessPoint.ready && panel.accessPoint.mode !== "ap" &&
                     !panel.accessPoint.busy && !panel.status.busy && !panel.status.testing
            onTapped: {
                panel.clearSelection()
                keyboard.visible = false
                panel.hotspot.set_hotspot(true)
            }
        }
        Button {
            objectName: "internetCheck"
            text: panel.status.probing ? "检测中…" : "测试互联网"
            enabled: !panel.status.probing && !panel.accessPoint.busy
            onTapped: panel.controller.test_internet()
        }
        Label {
            anchors.verticalCenter: parent.verticalCenter
            color: "#a9c5d8"
            width: Math.max(80, modeBar.width - x)
            wrapMode: Text.Wrap
            text: panel.status.internet && !panel.accessPoint.busy ? panel.status.internet : panel.accessPoint.busy ? "正在切换 Wi-Fi 模式…" : panel.accessPoint.message
        }
    }

    Rectangle {
        id: networks
        anchors { left: parent.left; top: modeBar.bottom; bottom: parent.bottom; margins: 24; topMargin: 12 }
        width: 372
        radius: 12
        color: "#182733"
        visible: panel.stationVisible && !keyboard.visible

        Label { x: 16; y: 21; text: "附近网络"; font.pixelSize: 22 }
        Button {
            objectName: "wifiScan"
            x: parent.width - width - 14
            y: 12
            text: "重新扫描"
            enabled: !panel.status.busy && !panel.status.testing
            onTapped: { panel.clearSelection(); panel.controller.scan() }
        }

        ListView {
            anchors { fill: parent; topMargin: 63; bottomMargin: 14; leftMargin: 14; rightMargin: 14 }
            clip: true
            spacing: 6
            model: panel.status.networks
            delegate: Button {
                objectName: "wifiNetwork" + index
                width: ListView.view.width
                height: 46
                enabled: !panel.status.busy && !panel.status.testing
                color: panel.selected && panel.selected.ssid === modelData.ssid
                       && panel.selected.auth === modelData.auth ? "#355670" : "#203646"
                Label {
                    anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
                    width: parent.width - 150
                    elide: Text.ElideRight
                    text: modelData.name
                }
                Label {
                    anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                    font.pixelSize: 13
                    color: "#a9c5d8"
                    text: (modelData.auth === "open" ? "开放" : modelData.auth === "unsupported" ? "不支持" : modelData.auth)
                          + " · " + modelData.signal + " dBm"
                }
                onTapped: {
                    panel.clearSelection()
                    panel.selected = modelData
                }
            }
        }
    }

    Rectangle {
        id: details
        anchors { left: networks.right; right: parent.right; top: modeBar.bottom; bottom: parent.bottom; margins: 24; topMargin: 12 }
        radius: 12
        color: "#182733"
        visible: panel.stationVisible && !keyboard.visible

        Column {
            anchors { fill: parent; margins: 18 }
            spacing: 10

            Label { text: "当前连接"; font.pixelSize: 22 }
            Label {
                width: parent.width
                elide: Text.ElideRight
                text: panel.status.connected ? panel.status.ssid + "   " + (panel.status.ip || "获取 IP 中…")
                                             : "未连接"
            }
            Label { color: "#9ebbd0"; text: panel.status.message }
            Rectangle { width: parent.width; height: 1; color: "#334858" }
            Label {
                width: parent.width
                elide: Text.ElideRight
                text: panel.selected ? panel.selected.name : "从左侧选择网络"
                font.pixelSize: 20
            }
            Label {
                visible: panel.selected !== null && panel.selected.auth === "unsupported"
                text: "此网络的加密方式暂不支持"
                color: "#f6c375"
            }
            Row {
                spacing: 10
                visible: panel.selected !== null && panel.selected.auth !== "unsupported"
                Button {
                    objectName: "wifiConnectSaved"
                    width: 132
                    visible: panel.selected !== null && (panel.selected.saved || panel.selected.auth === "open")
                    enabled: !panel.status.busy && !panel.status.testing
                    text: "连接并保存"
                    onTapped: panel.controller.connect_wifi(panel.selected.ssid, panel.selected.auth, "")
                }
                Button {
                    objectName: "wifiEnterPassword"
                    width: 132
                    visible: panel.selected !== null && panel.selected.auth !== "open"
                    enabled: !panel.status.busy && !panel.status.testing
                    text: panel.selected && panel.selected.saved ? "更改密码" : "输入密码"
                    onTapped: { keyboard.visible = true; password.forceActiveFocus(); Qt.inputMethod.show() }
                }
            }
            Rectangle { width: parent.width; height: 1; color: "#334858" }
            Row {
                spacing: 16
                Button {
                    objectName: "wifiSpeed"
                    width: 132
                    enabled: !!panel.status.ip && !panel.status.busy && !panel.status.testing
                    text: panel.status.testing ? "测速中…" : "开始测速"
                    onTapped: panel.controller.start_speed()
                }
                Label {
                    anchors.verticalCenter: parent.verticalCenter
                    color: "#9ebbd0"
                    text: "Cloudflare 公网 · 约 16 MB"
                }
            }
            Row {
                spacing: 16
                visible: panel.status.result.down !== undefined
                Label { text: "延迟 " + panel.status.result.latency + " ms" }
                Label { text: "下载 " + panel.status.result.down + " Mbps" }
                Label { text: "上传 " + panel.status.result.up + " Mbps" }
            }
        }
    }

    Rectangle {
        anchors { left: parent.left; right: parent.right; top: modeBar.bottom; bottom: parent.bottom; margins: 24; topMargin: 12 }
        visible: panel.accessPoint.mode === "ap"
        color: "#182733"
        radius: 12

        Column {
            id: apDetails
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 18 }
            spacing: 9
            Row {
                spacing: 24
                Label {
                    objectName: "wifiApSsid"
                    text: panel.accessPoint.ssid
                    font.pixelSize: 23
                }
                Label {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "密码  " + panel.accessPoint.password
                }
            }
            Label {
                color: "#a9c5d8"
                text: "手机连上热点后，用 Safari 打开 " + panel.accessPoint.url
            }
            Label {
                objectName: "wifiApClientsCount"
                font.pixelSize: 18
                text: "已连接设备  " + panel.accessPoint.clients.length
            }
        }

        ListView {
            objectName: "wifiApClients"
            anchors { top: apDetails.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; margins: 18; topMargin: 10 }
            clip: true
            spacing: 6
            model: panel.accessPoint.clients
            delegate: Rectangle {
                width: ListView.view.width
                height: 58
                radius: 7
                color: "#203646"
                Column {
                    anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
                    spacing: 4
                    Label {
                        textFormat: Text.PlainText
                        text: modelData.name || modelData.mac
                    }
                    Label {
                        color: "#a9c5d8"
                        font.pixelSize: 13
                        text: (modelData.ip || "等待 IP") + (modelData.name ? "   " + modelData.mac : "")
                    }
                }
                Label {
                    objectName: "wifiApClientState" + index
                    anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                    color: modelData.http || modelData.arp ? "#54d3b2" : "#f6c375"
                    text: modelData.http ? "网页通信正常" : modelData.arp ? "局域网可达" :
                          modelData.ip ? "暂未收到通信响应" : "已连接，等待 IP"
                }
            }
        }
    }

    Rectangle {
        id: keyboard
        readonly property bool remoteModal: true
        function remoteBack() { visible = false }
        anchors { fill: parent; margins: 24 }
        visible: false
        onVisibleChanged: {
            if (!visible) {
                password.text = ""
                Qt.inputMethod.hide()
            }
        }
        radius: 12
        color: "#182733"

        Column {
            anchors { fill: parent; margins: 18 }
            spacing: 8
            Label {
                width: parent.width
                elide: Text.ElideRight
                text: panel.selected ? "输入 Wi-Fi 密码  ·  " + panel.selected.name : ""
                font.pixelSize: 22
            }
            Rectangle {
                width: parent.width
                height: 46
                radius: 6
                color: "#0e1b26"
                border.color: "#3b5b74"
                TextInput {
                    id: password
                    property string remoteLabel: "Wi-Fi 密码"
                    objectName: "wifiPassword"
                    anchors { fill: parent; leftMargin: 12; rightMargin: 12 }
                    verticalAlignment: TextInput.AlignVCenter
                    echoMode: TextInput.Password
                    inputMethodHints: Qt.ImhHiddenText | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                    color: "#edf5fb"
                    font.pixelSize: 20
                    maximumLength: 63
                    clip: true
                }
            }
            Row {
                spacing: 8
                Button { text: "取消"; onTapped: keyboard.visible = false }
                Button {
                    objectName: "wifiApplyPassword"
                    width: 136
                    text: "连接并保存"
                    enabled: panel.selected !== null && password.text.length >= (panel.selected.auth === "WPA2" ? 8 : 1)
                    onTapped: {
                        panel.controller.connect_wifi(panel.selected.ssid, panel.selected.auth, password.text)
                        keyboard.visible = false
                    }
                }
            }
        }
    }

}
