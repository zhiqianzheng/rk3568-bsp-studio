import QtQuick 2.15

Item {
    id: panel
    property var controller
    property string typeface
    property bool reveal: false
    property bool lanSelected: false
    readonly property bool localCodeVisible: visible && lanSelected && reveal
    readonly property string accessUrl: lanSelected ? controller.lan.url : controller.url
    readonly property string accessQr: lanSelected ? controller.lan.qr : controller.accessQr
    readonly property string accessCode: lanSelected ? controller.lanPassword : controller.password
    onVisibleChanged: reveal = false
    onLanSelectedChanged: reveal = false

    component Label: Text {
        color: "#edf5fb"
        font.family: panel.typeface
        font.pixelSize: 19
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
    }

    Row {
        id: tabs
        anchors { top: parent.top; left: parent.left; topMargin: 22; leftMargin: 28 }
        spacing: 10
        Repeater {
            model: ["公网访问", "局域网访问"]
            Rectangle {
                width: 148
                height: 44
                radius: 8
                color: panel.lanSelected === (index === 1) ? "#31566f" : "#1e303f"
                Label { anchors.centerIn: parent; text: modelData }
                RemoteHit { remoteLabel: modelData; anchors.fill: parent; onClicked: panel.lanSelected = index === 1 }
            }
        }
    }

    Rectangle {
        anchors { top: tabs.bottom; left: parent.left; right: parent.right; margins: 28; topMargin: 15 }
        height: Math.max(contents.implicitHeight, qr.visible ? qr.height : 0) + 48
        color: "#182733"
        radius: 12
        Column {
            id: contents
            anchors { left: parent.left; verticalCenter: parent.verticalCenter; leftMargin: 24 }
            width: parent.width - 48 - (qr.visible ? qr.width + 24 : 0)
            spacing: 17
            Label {
                width: parent.width
                text: panel.accessUrl || (panel.lanSelected ? "等待局域网 IP 地址" : "尚未配置公网访问地址")
                font.pixelSize: 23
                wrapMode: Text.WrapAnywhere
            }
            Label {
                visible: !!panel.accessUrl
                width: parent.width
                text: panel.lanSelected ? panel.controller.lan.network + "，再扫码打开（HTTP）。"
                                        : "可从外网扫码打开（HTTPS）。"
            }
            Rectangle {
                visible: !!panel.accessUrl && !!panel.accessCode
                height: 45
                width: 145
                radius: 8
                color: tap.pressed ? "#416481" : "#29465e"
                Label { anchors.centerIn: parent; text: panel.reveal ? "隐藏访问码" : "显示访问码" }
                RemoteHit {
                    remoteLabel: panel.lanSelected ? "" : panel.reveal ? "隐藏访问码" : "显示访问码"
                    id: tap
                    anchors.fill: parent
                    onClicked: {
                        if (!panel.lanSelected || !panel.controller.webPointer)
                            panel.reveal = !panel.reveal
                    }
                }
            }
            Label {
                visible: panel.lanSelected && !!panel.accessUrl && !panel.reveal
                width: parent.width
                text: "局域网访问码可在板子屏幕上查看。"
                font.pixelSize: 15
            }
            Label {
                visible: panel.reveal
                text: panel.reveal ? panel.accessCode : ""
                color: "#8ee0c1"
                font.pixelSize: 26
            }
        }
        Image {
            id: qr
            anchors { right: parent.right; rightMargin: 24; verticalCenter: parent.verticalCenter }
            width: 240
            height: width
            visible: status === Image.Ready
            source: panel.accessQr
            fillMode: Image.PreserveAspectFit
            smooth: false
            Accessible.name: "远程访问地址二维码"
        }
    }
}
