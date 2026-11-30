import QtQuick 2.15

Rectangle {
    id: panel
    color: "#111f29"
    readonly property var ir: infraredRemote.state
    readonly property var keypad: ["1","2","3", "4","5","6", "7","8","9", "*","0","#",
                                   "","↑","", "←","OK","→", "","↓",""]

    Rectangle {
        id: remote
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom; margins: 18 }
        width: Math.min(320, parent.width * 0.34)
        color: "#1b303e"; radius: 14
        Text {
            id: keyTitle
            anchors { top: parent.top; left: parent.left; margins: 17 }
            text: "按键  " + panel.ir.learned.length + " / 17"
            color: "#dcebf1"; font.pixelSize: 21
        }
        Grid {
            anchors { top: keyTitle.bottom; bottom: parent.bottom; left: parent.left; right: parent.right; margins: 15 }
            columns: 3; spacing: 5
            Repeater {
                model: panel.keypad
                delegate: Item {
                    width: (parent.width - 10) / 3
                    height: (parent.height - 30) / 7
                    Rectangle {
                        anchors.fill: parent; radius: 8; visible: modelData !== ""
                        property bool selected: modelData === panel.ir.selected
                        property bool pressed: panel.ir.held && modelData === panel.ir.lastKey
                        color: pressed ? "#527e70" : selected ? "#674d42" : "#2b4351"
                        border.width: selected ? 2 : 0; border.color: "#ffb58c"
                        Text { anchors.centerIn: parent; text: modelData; color: "#ffffff"; font.pixelSize: 22 }
                        Rectangle {
                            anchors { right: parent.right; top: parent.top; margins: 7 }
                            width: 6; height: 6; radius: 3; color: "#82d7bd"
                            visible: panel.ir.learned.indexOf(modelData) >= 0
                        }
                        RemoteHit { remoteLabel: "学习键 " + (({"↑":"向上", "↓":"向下", "←":"向左", "→":"向右", "*":"星号", "#":"井号"})[modelData] || modelData); anchors.fill: parent; onClicked: infraredRemote.select_key(modelData) }
                    }
                }
            }
        }
    }
    Column {
        id: details
        anchors { top: parent.top; left: remote.right; right: parent.right; margins: 18 }
        spacing: 9
        Text {
            width: parent.width; elide: Text.ElideRight; font.pixelSize: 17; color: "#a1c5c7"
            text: "31 脚  " + panel.ir.rx + "     /     23 脚  " + panel.ir.tx
        }
        Rectangle {
            width: parent.width; height: 105; radius: 11; color: "#1b303e"
            Column {
                anchors { left: parent.left; verticalCenter: parent.verticalCenter; leftMargin: 15 }
                spacing: 5
                Text {
                    text: panel.ir.last ? (panel.ir.lastKey || "未绑定") + "   " + panel.ir.last : "等待遥控器按键"
                    color: "#ffffff"; font.pixelSize: 26; font.bold: true
                }
                Text {
                    text: (panel.ir.last ? (panel.ir.held ? "按住" : "已松开") + "     " : "") +
                          "按下 " + panel.ir.presses + " 次     长按重复 " + panel.ir.repeats + " 帧"
                    color: "#a9c6cf"; font.pixelSize: 17
                }
            }
        }
        Text {
            width: parent.width; color: "#f0d2bf"; font.pixelSize: 22
            text: "选中「" + panel.ir.selected + "」   " + (panel.ir.bound || "待学习")
        }
        Row {
            spacing: 8
            WorkButton {
                objectName: "infraredKeySpeech"
                label: panel.ir.speechEnabled ? "图标播报 · 开" : "图标播报 · 关"
                onTapped: infraredRemote.set_speech_enabled(!panel.ir.speechEnabled)
            }
            WorkButton {
                label: panel.ir.learning ? "取消学习" : "学习此键"
                enabled: panel.ir.canReceive && !panel.ir.sending; onTapped: infraredRemote.learn()
            }
            WorkButton {
                label: "发射此键"; enabled: !!panel.ir.bound && panel.ir.canSend && !panel.ir.learning
                onTapped: infraredRemote.send(false)
            }
            WorkButton {
                label: "解除绑定"; enabled: !!panel.ir.bound && !panel.ir.learning
                onTapped: infraredRemote.forget()
            }
        }
        Text {
            width: parent.width; height: 29; elide: Text.ElideRight; font.pixelSize: 18
            color: panel.ir.learning ? "#ffd1a7" : "#a6dacb"
            text: panel.ir.note || "选左侧的键，点「学习此键」，再短按手中的同名键。"
        }
        Rectangle { width: parent.width; height: 1; color: "#37515f" }
        Text {
            width: parent.width; color: "#b6cbd3"; font.pixelSize: 17; wrapMode: Text.Wrap
            text: "发射管对准接收板。短按测试后，接收处出现 0x34A5 即完成光路测试。"
        }
        Row {
            spacing: 8
            WorkButton {
                label: "发射测试码"; enabled: panel.ir.canSend && !panel.ir.learning
                onTapped: infraredRemote.send(true)
            }
            WorkButton {
                label: "重新检测"; enabled: !panel.ir.sending
                onTapped: infraredRemote.set_active(true)
            }
        }
        Rectangle { width: parent.width; height: 1; color: "#37515f" }
        WorkButton {
            objectName: "infraredDesktopNavigation"
            label: panel.ir.navigationEnabled ? "桌面遥控 · 开" : "桌面遥控 · 关"
            onTapped: infraredRemote.set_navigation_enabled(!panel.ir.navigationEnabled)
        }
        Text {
            width: parent.width; color: "#cbdfe6"; font.pixelSize: 17; wrapMode: Text.Wrap
            text: "方向键选图标或页面按钮，移动即换读　 OK 操作　 # 返回\n0 回主菜单　 * 打开任务管理器"
        }
    }
}
