import QtQuick 2.15

Item {
    id: panel
    property var controller
    property string typeface
    readonly property var state: controller.state
    property bool showUnnamed: false
    property bool editing: false
    readonly property string promptMode: state.prompt.mode || ""
    readonly property bool enteringPin: promptMode === "pin" || promptMode === "passkey"
    readonly property int unnamedCount: state.devices.filter(function(device) {
        return !device.name && !device.paired
    }).length

    onVisibleChanged: {
        controller.set_active(visible)
        if (!visible)
            editing = false
    }
    onPromptModeChanged: {
        if (enteringPin)
            openEditor("")
    }

    function openEditor(value) {
        entry.text = value
        entry.cursorPosition = value.length
        entry.forceActiveFocus()
        Qt.inputMethod.show()
    }

    component Label: Text {
        font.family: panel.typeface
        font.pixelSize: 16
        color: "#edf5fb"
        textFormat: Text.PlainText
    }

    component Button: Rectangle {
        id: button
        property string label
        property string remoteLabel: label
        signal tapped
        width: 132
        height: 44
        radius: 8
        opacity: enabled ? 1 : 0.48
        color: press.pressed ? "#416481" : "#29465e"
        Label { anchors.centerIn: parent; text: button.label }
        MouseArea { id: press; anchors.fill: parent; onClicked: button.tapped() }
    }

    Rectangle {
        anchors { fill: parent; margins: 24 }
        color: "#182733"
        radius: 12
        visible: !panel.editing && !panel.promptMode

        Column {
            id: controls
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 18 }
            spacing: 8

            Row {
                spacing: 10
                Label {
                    objectName: "bluetoothLocalName"
                    width: Math.min(290, parent.parent.width * 0.36)
                    anchors.verticalCenter: parent.verticalCenter
                    font.pixelSize: 20
                    elide: Text.ElideRight
                    text: panel.state.name || "蓝牙控制器"
                }
                Button {
                    objectName: "bluetoothRename"
                    width: 106
                    label: "修改名称"
                    enabled: !!panel.state.adapter && !panel.state.busy && !panel.state.pairing
                    onTapped: {
                        panel.editing = true
                        panel.openEditor(panel.state.name)
                    }
                }
                Button {
                    objectName: "bluetoothPower"
                    width: 106
                    label: panel.state.powered ? "关闭蓝牙" : "开启蓝牙"
                    enabled: !!panel.state.adapter && !panel.state.busy && !panel.state.pairing
                    onTapped: panel.controller.set_power(!panel.state.powered)
                }
                Button {
                    objectName: "bluetoothDiscoverable"
                    width: 120
                    label: panel.state.discoverable ? "停止被发现" : "允许被发现"
                    enabled: panel.state.powered && !panel.state.busy && !panel.state.pairing
                    onTapped: panel.controller.set_discoverable(!panel.state.discoverable)
                }
            }

            Row {
                spacing: 10
                Button {
                    objectName: "bluetoothScan"
                    label: panel.state.scanning ? "停止扫描" : "扫描附近设备"
                    enabled: panel.state.powered && !panel.state.busy && !panel.state.pairing
                    onTapped: panel.state.scanning ? panel.controller.stop_scan() : panel.controller.scan()
                }
                Button {
                    objectName: "bluetoothShowUnnamed"
                    width: 167
                    label: panel.showUnnamed ? "隐藏无广播名称" : "显示无广播名称"
                    onTapped: panel.showUnnamed = !panel.showUnnamed
                }
                Button {
                    visible: panel.state.pairing
                    label: "取消配对"
                    onTapped: panel.controller.cancel_pairing()
                }
                Label {
                    anchors.verticalCenter: parent.verticalCenter
                    color: "#a9c5d8"
                    text: panel.unnamedCount ? "无广播名称 " + panel.unnamedCount + " 个" : ""
                }
            }

            Label {
                color: "#a9c5d8"
                text: panel.state.message || (panel.state.discoverable ? "两分钟内可被发现，请留在此页确认配对" :
                      panel.state.powered ? "把对方设备切到配对模式，然后扫描" : "开启蓝牙后可扫描和配对")
            }
        }

        ListView {
            id: devices
            objectName: "bluetoothDevices"
            anchors { top: controls.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; margins: 18 }
            clip: true
            spacing: 6
            model: panel.state.devices.filter(function(device) {
                return panel.showUnnamed || device.name || device.paired
            })
            delegate: Rectangle {
                width: ListView.view.width
                height: 55
                radius: 6
                color: "#203646"
                Column {
                    anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
                    width: parent.width - 205
                    Label { width: parent.width; elide: Text.ElideRight; text: modelData.name || "无广播名称" }
                    Label {
                        font.pixelSize: 13
                        color: "#a9c5d8"
                        text: modelData.address + (modelData.rssi == null ? "" : "  ·  " + modelData.rssi + " dBm")
                    }
                }
                Button {
                    objectName: "bluetoothPair-" + modelData.address
                    anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                    width: 105
                    height: 40
                    label: modelData.connected ? "已连接" : modelData.paired ? "已配对" : "配对"
                    enabled: panel.state.powered && !modelData.paired && !panel.state.busy && !panel.state.pairing
                    onTapped: panel.controller.pair(modelData.path)
                }
            }
        }
    }

    Rectangle {
        anchors { fill: parent; margins: 24 }
        radius: 12
        color: "#182733"
        readonly property bool remoteModal: true
        function remoteBack() { cancelEdit.tapped() }
        visible: panel.editing || !!panel.promptMode
        onVisibleChanged: { if (!visible) Qt.inputMethod.hide() }

        Column {
            anchors { fill: parent; margins: 18 }
            spacing: 8
            Label {
                font.pixelSize: 22
                text: panel.promptMode ? panel.state.prompt.device : "修改本机蓝牙名称"
            }
            Label { visible: !!panel.promptMode; text: panel.state.prompt.instruction || "" }
            Rectangle {
                visible: panel.editing || panel.enteringPin
                width: parent.width
                height: 43
                radius: 6
                color: "#0e1b26"
                border.color: "#3b5b74"
                TextInput {
                    id: entry
                    property string remoteLabel: panel.editing ? "设备名称" : "配对码"
                    objectName: "bluetoothText"
                    anchors { fill: parent; leftMargin: 12; rightMargin: 12 }
                    verticalAlignment: TextInput.AlignVCenter
                    color: "#edf5fb"
                    font.pixelSize: 20
                    inputMethodHints: panel.promptMode === "passkey" ? Qt.ImhDigitsOnly :
                                      panel.promptMode === "pin" ? Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase :
                                      Qt.ImhNone
                    maximumLength: panel.promptMode === "passkey" ? 6 : panel.promptMode === "pin" ? 16 : 248
                    clip: true
                }
            }

            Row {
                spacing: 7
                Button {
                    objectName: "bluetoothCancelDialog"
                    width: 90
                    id: cancelEdit
                    label: "取消"
                    onTapped: {
                        if (panel.promptMode === "display")
                            panel.controller.cancel_pairing()
                        else if (panel.promptMode)
                            panel.controller.answer_prompt(false, "")
                        else
                            panel.editing = false
                    }
                }
                Button {
                    objectName: "bluetoothSaveOrConfirm"
                    visible: panel.promptMode !== "display"
                    width: 90
                    label: panel.promptMode ? "确认" : "保存"
                    enabled: panel.promptMode === "pin" ? /^[A-Za-z0-9]{1,16}$/.test(entry.text) :
                             panel.promptMode === "passkey" ? /^[0-9]{1,6}$/.test(entry.text) :
                             !!panel.promptMode || entry.text.trim().length > 0
                    onTapped: {
                        if (panel.promptMode)
                            panel.controller.answer_prompt(true, entry.text)
                        else {
                            panel.controller.rename(entry.text)
                            panel.editing = false
                        }
                    }
                }
            }
        }
    }
}
