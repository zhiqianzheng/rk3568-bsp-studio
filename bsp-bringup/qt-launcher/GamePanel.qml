import QtQuick 2.15
import Board 1.0

Item {
    id: panel
    readonly property QtObject emulatorItem: emulator
    property string typeface

    onVisibleChanged: {
        if (visible) {
            emulator.scan()
            library.forceActiveFocus()
        } else {
            emulator.stop()
            arcade.title = ""
            starGame.active = false
        }
    }

    Rectangle {
        id: controls
        width: 235
        anchors { right: parent.right; rightMargin: 24; top: parent.top; topMargin: 24; bottom: parent.bottom; bottomMargin: 24 }
        color: "#1b2c3b"
        radius: 10

        Column {
            anchors { fill: parent; margins: 16 }
            spacing: 6
            Text {
                width: parent.width
                text: "触屏小游戏"
                color: "#e8b975"
                font.family: panel.typeface
                font.pixelSize: 24
                font.bold: true
            }
            Repeater {
                model: ["星际突围","翻牌配对","熄灯谜阵","井字棋"]
                GameButton { width: parent.width; label: modelData; onTapped: { emulator.stop(); if (modelData === "星际突围") starGame.active = true; else arcade.title = modelData } }
            }
            Text {
                width: parent.width
                text: "FC 支持 USB 手柄和键盘\n↑ ↓ ← →　方向\nZ　A　　 X　B\nEnter　开始\nShift　选择\nEsc　退出游戏"
                color: "#d5e3ee"
                font.family: panel.typeface
                font.pixelSize: 18
                lineHeight: 1.05
            }
            GameButton {
                visible: !emulator.running
                label: "从 U 盘导入"
                width: parent.width
                onTapped: emulator.import_usb()
            }
            GameButton {
                visible: emulator.running
                label: "退出游戏"
                width: parent.width
                onTapped: emulator.stop()
            }
            Text {
                visible: !emulator.running
                width: parent.width
                wrapMode: Text.Wrap
                text: "双人游戏可接两个手柄。U 盘游戏放根目录或 FC 文件夹。"
                color: "#aac0d0"
                font.family: panel.typeface
                font.pixelSize: 15
            }
        }
    }

    Item {
        anchors { left: parent.left; leftMargin: 24; right: controls.left; rightMargin: 24; top: controls.top; bottom: controls.bottom }
        Rectangle {
            anchors.fill: parent
            color: emulator.running ? "#080e14" : "#182532"
            radius: 10
        }
        GameView {
            id: emulator
            anchors { fill: parent; margins: 6 }
            visible: running
            readonly property string remoteLabel: "游戏画面"
            property bool remotePlaying: false
            readonly property bool remoteModal: remotePlaying
            function remoteBegin() { remotePlaying = true; remote_button("开始") }
            function remoteEnd(cancelled) { remote_button("") }
            function remoteKey(key) { remote_button(key); return true }
            function remoteBack() { remotePlaying = false; stop() }
            onChanged: { if (!running) { remotePlaying = false; if (panel.visible) library.forceActiveFocus() } }
        }
        Column {
            anchors { fill: parent; margins: 18 }
            spacing: 12
            visible: !emulator.running

            Text {
                id: heading
                text: "FC 游戏库"
                color: "#f0f6fb"
                font.family: panel.typeface
                font.pixelSize: 26
                font.bold: true
            }
            ListView {
                id: library
                width: parent.width
                height: Math.max(0, parent.height - heading.height - message.height - 24)
                model: emulator.titles
                clip: true
                spacing: 6
                Keys.onReturnPressed: emulator.play(currentIndex)
                delegate: GameButton {
                    label: modelData
                    width: ListView.view.width
                    selected: ListView.isCurrentItem
                    onTapped: {
                        library.currentIndex = index
                        emulator.play(index)
                    }
                }
            }
            Text {
                id: message
                width: parent.width
                text: emulator.status
                wrapMode: Text.Wrap
                color: "#aac0d0"
                font.family: panel.typeface
                font.pixelSize: 16
            }
        }
    }

    TouchArcade {
        id: arcade
        readonly property bool remoteModal: true
        function remoteBack() { closeGame() }
        anchors.fill: parent
        visible: title !== ""
        typeface: panel.typeface
        onCloseGame: title = ""
    }

    Loader {
        id: starGame
        anchors.fill: parent
        active: false
        sourceComponent: Component { StarRun { onLeave: starGame.active = false } }
    }

    component GameButton: Rectangle {
        id: button
        property string label
        property string remoteLabel: label
        property bool selected: false
        signal tapped()
        height: 41
        radius: 7
        color: touch.pressed || selected ? "#39576a" : "#293e51"
        Text {
            anchors { left: parent.left; right: parent.right; margins: 14; verticalCenter: parent.verticalCenter }
            text: button.label
            elide: Text.ElideMiddle
            color: "#f0f6fb"
            font.family: panel.typeface
            font.pixelSize: 18
        }
        MouseArea { id: touch; anchors.fill: parent; onClicked: button.tapped() }
    }
}
