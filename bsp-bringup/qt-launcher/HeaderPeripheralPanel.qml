import QtQuick 2.15

Item {
    id: panel
    property bool voiceActive: false
    property int page
    property string typeface
    property var fingerprint
    property var gnss
    property var hall
    property var ultrasonic
    property var nfc
    property var rgb
    property var audio
    property var motion
    property var printer
    readonly property bool fingerprintOpen: visible && page === 11
    readonly property bool gnssOpen: voiceActive || page === 31 || (visible && page === 12)
    readonly property bool hallOpen: voiceActive || page === 31 || (visible && page === 13)
    readonly property bool ultrasonicOpen: voiceActive || page === 31 || (visible && page === 14)
    readonly property bool nfcOpen: visible && page === 15
    readonly property bool speakerOpen: visible && page === 16
    readonly property bool motionOpen: voiceActive || page === 34 || page === 31 || (visible && page === 21)
    readonly property bool printerOpen: visible && page === 22
    onFingerprintOpenChanged: { if (!fingerprintOpen) fingerprint.stop() }
    onGnssOpenChanged: gnss.set_active(gnssOpen)
    onHallOpenChanged: hall.set_active(hallOpen)
    onUltrasonicOpenChanged: ultrasonic.set_active(ultrasonicOpen)
    onNfcOpenChanged: { if (nfcOpen) nfc.load_history(); else { cardName.text = ""; cardName.focus = false } }
    onSpeakerOpenChanged: { if (!speakerOpen) audio.stop_speaker_test() }
    onMotionOpenChanged: motion.set_active(motionOpen)

    component Label: Text {
        font.family: panel.typeface
        font.pixelSize: 18
        color: "#edf5fb"
        textFormat: Text.PlainText
    }

    component Button: Rectangle {
        id: button
        property string label
        property string remoteLabel: label === "+" ? "增加" : label === "−" ? "减少" : label
        signal tapped
        radius: 8
        width: 125
        height: 45
        opacity: enabled ? 1 : 0.45
        color: touch.pressed ? "#416481" : "#29465e"
        Label { anchors.centerIn: parent; text: button.label }
        MouseArea { id: touch; anchors.fill: parent; onClicked: button.tapped() }
    }

    Rectangle {
        anchors { top: parent.top; left: parent.left; right: parent.right; margins: 24 }
        height: panel.nfcOpen || panel.printerOpen ? parent.height - 48 : 360
        color: "#182733"
        radius: 12

        Column {
            visible: panel.fingerprintOpen
            anchors { fill: parent; margins: 20 }
            spacing: 18
            Label { text: "AS608  ·  UART3  ·  57600 8N1"; font.pixelSize: 23 }
            Label {
                objectName: "fingerprintStatus"
                text: panel.fingerprint.state.message
            }
            Label {
                visible: panel.fingerprint.state.count >= 0
                color: "#a9c5d8"
                text: "已录入 " + panel.fingerprint.state.count + " 枚指纹，最多可存 " + panel.fingerprint.state.capacity + " 枚"
            }
            Row {
                spacing: 12
                Button {
                    objectName: "fingerprintCheck"
                    label: "检测模块"
                    enabled: !panel.fingerprint.state.busy
                    onTapped: panel.fingerprint.run("probe")
                }
                Button {
                    objectName: "fingerprintEnroll"
                    label: "录入指纹"
                    enabled: !panel.fingerprint.state.busy
                    onTapped: panel.fingerprint.run("enroll")
                }
                Button {
                    objectName: "fingerprintMatch"
                    label: "识别指纹"
                    enabled: !panel.fingerprint.state.busy
                    onTapped: panel.fingerprint.run("match")
                }
                Button {
                    label: "取消"
                    enabled: panel.fingerprint.state.busy
                    onTapped: panel.fingerprint.stop()
                }
            }
        }

        Column {
            visible: panel.gnssOpen
            anchors { fill: parent; margins: 20 }
            spacing: 12
            Label { text: "北斗 GNSS  ·  UART8  ·  自动波特率 / 8N1"; font.pixelSize: 23 }
            Label {
                objectName: "gnssStatus"
                text: panel.gnss.state.message
            }
            Grid {
                columns: 2
                columnSpacing: 36
                rowSpacing: 10
                Repeater {
                    model: [
                        {title: "纬度", key: "latitude", unit: "°"},
                        {title: "经度", key: "longitude", unit: "°"},
                        {title: "海拔", key: "altitude", unit: " m"},
                        {title: "地速", key: "speed", unit: " km/h"},
                        {title: "参与定位卫星", key: "satellites", unit: ""},
                        {title: "UTC", key: "utc", unit: ""}
                    ]
                    Label {
                        objectName: "gnss-" + modelData.key
                        width: 250
                        color: "#b5d9ee"
                        text: modelData.title + "   " + (panel.gnss.state[modelData.key] == null ? "—" :
                              panel.gnss.state[modelData.key] + modelData.unit)
                    }
                }
            }
        }

        Column {
            visible: panel.hallOpen
            anchors { fill: parent; margins: 20 }
            spacing: 15
            Label { text: "3144E  ·  J14 第 7 脚"; font.pixelSize: 23 }
            Label {
                objectName: "hallStatus"
                text: panel.hall.state.level < 0 ? panel.hall.state.message :
                      "D0  " + (panel.hall.state.level ? "高电平" : "低电平") + "   ·   " + panel.hall.state.message
            }
            Label { text: "累计 " + panel.hall.state.count + " 脉冲" }
            Label { text: panel.hall.state.hz + " Hz   ·   " + panel.hall.state.rpm + " RPM" }
            Row {
                spacing: 12
                Button { width: 62; label: "−"; onTapped: panel.hall.set_pulses(panel.hall.state.pulses - 1) }
                Label { anchors.verticalCenter: parent.verticalCenter; text: panel.hall.state.pulses + " 脉冲 / 圈" }
                Button { width: 62; label: "+"; onTapped: panel.hall.set_pulses(panel.hall.state.pulses + 1) }
                Button { label: "清零"; onTapped: panel.hall.reset() }
            }
        }

        Column {
            visible: panel.ultrasonicOpen
            anchors { fill: parent; margins: 20 }
            spacing: 17
            Label { text: "HC-SR04  ·  J14 第 12、32 脚"; font.pixelSize: 23 }
            Label {
                objectName: "ultrasonicDistance"
                font.pixelSize: 36
                text: panel.ultrasonic.state.distance == null ? "— cm" : panel.ultrasonic.state.distance + " cm"
            }
            Label { objectName: "ultrasonicStatus"; text: panel.ultrasonic.state.message }
        }

        Row {
            visible: panel.nfcOpen
            anchors { fill: parent; margins: 20 }
            spacing: 24
            Column {
                width: parent.width * 0.58
                spacing: 10
                Label { text: "刷卡签到"; font.pixelSize: 24 }
                Label { objectName: "nfcStatus"; width: parent.width; wrapMode: Text.Wrap; text: panel.nfc.state.message }
                Label { visible: !!panel.nfc.state.pending; text: "待登记卡：" + panel.nfc.state.pending }
                Row {
                    spacing: 8
                    Rectangle {
                        visible: !!panel.nfc.state.pending
                        width: 226; height: 42; color: "#223c4c"; radius: 6
                        Label { anchors.centerIn: parent; visible: !cardName.text && !cardName.activeFocus; text: "输入持卡人姓名" }
                        TextInput { id: cardName; property string remoteLabel: "持卡人姓名"; anchors.fill: parent; anchors.margins: 6; color: "white"
                            verticalAlignment: TextInput.AlignVCenter; clip: true; maximumLength: 32
                            font.family: panel.typeface; font.pixelSize: 19
                            onAccepted: saveName()
                            function saveName() {
                                var saved = panel.nfc.state.pending
                                panel.nfc.enroll(text)
                                if (saved !== panel.nfc.state.pending) { text=""; focus=false; Qt.inputMethod.hide() }
                            }
                        }
                    }
                    Button { visible: !!panel.nfc.state.pending; label: "登记并签到"
                        enabled: !!cardName.text.trim()
                        onTapped: cardName.saveName() }
                    Button { visible: !!panel.nfc.state.pending; width: 76; label: "跳过"
                        onTapped: { cardName.text=""; panel.nfc.skip(); cardName.focus=false; Qt.inputMethod.hide() } }
                }
                Label { text: "每张卡每天签到一次"; color: "#a9c5d8" }
                Label { objectName: "nfcUid"; visible: !!panel.nfc.state.uid; text: "UID  " + panel.nfc.state.uid }
                Label { visible: !!panel.nfc.state.firmware; text: "PN532 固件 " + panel.nfc.state.firmware; color: "#a9c5d8" }
            }
            Column {
                width: parent.width - parent.spacing - parent.width * 0.58; height: parent.height
                spacing: 8
                Label { text: "最近 50 条签到"; font.pixelSize: 22 }
                Label { visible: !panel.nfc.state.history.length; text: "暂无签到记录"; color: "#a9c5d8" }
                ListView { width: parent.width; height: parent.height - 40; clip: true
                    readonly property bool remoteScroll: true
                    readonly property string remoteLabel: contentHeight > height + 1 ? "签到记录" : ""
                    model: panel.nfc.state.history
                    delegate: Column {
                        width: ListView.view.width; height: 62
                        Label { width: parent.width; elide: Text.ElideRight; text: modelData.name }
                        Label { text: modelData.at; color: "#a9c5d8"; font.pixelSize: 16 }
                    }
                }
            }
        }

        Column {
            visible: panel.speakerOpen
            anchors { fill: parent; margins: 20 }
            spacing: 16
            Label { text: "扬声器  ·  J16 SPK"; font.pixelSize: 23 }
            Label { text: "音乐输出  ·  " + audioOutput.output }
            Label { objectName: "speakerStatus"; text: panel.audio.status }
            Row {
                spacing: 12
                Button {
                    objectName: "speakerTest"
                    label: "播放测试音"
                    onTapped: panel.audio.test_speaker()
                }
                Button { label: "停止"; onTapped: panel.audio.stop() }
            }
        }

        Column {
            visible: panel.motionOpen
            anchors { fill: parent; margins: 20 }
            spacing: 18
            Label { text: (panel.motion.state.model || "六轴模块") + "  ·  I²C5  ·  J14 第 27、28 脚"; font.pixelSize: 23 }
            Label {
                objectName: "motionStatus"
                text: panel.motion.state.message + (panel.motion.state.address ? "  ·  " + panel.motion.state.address : "")
            }
            Grid {
                columns: 3
                columnSpacing: 32
                rowSpacing: 14
                Repeater {
                    model: ["X", "Y", "Z"]
                    Label {
                        width: 210
                        color: "#b5d9ee"
                        text: "加速度 " + modelData + "  " + (panel.motion.state.accel ? panel.motion.state.accel[index] + " g" : "—")
                    }
                }
                Repeater {
                    model: ["X", "Y", "Z"]
                    Label {
                        width: 210
                        color: "#b5d9ee"
                        text: "角速度 " + modelData + "  " + (panel.motion.state.gyro ? panel.motion.state.gyro[index] + " °/s" : "—")
                    }
                }
            }
            Label {
                text: "芯片温度  " + (panel.motion.state.temperature == null ? "—" : panel.motion.state.temperature + " °C")
            }
            Button { label: "立即检测"; onTapped: panel.motion.poll() }
        }

        Column {
            visible: panel.printerOpen
            anchors { fill: parent; margins: 20 }
            spacing: 13
            Label { text: "DP-628  ·  TTL / USB  ·  58 mm 热敏小票"; font.pixelSize: 23 }
            Label {
                objectName: "printerStatus"
                width: parent.width
                wrapMode: Text.WrapAnywhere
                text: panel.printer.state.message
            }
            ListView {
                width: parent.width
                height: Math.min(count, 3) * 39
                visible: count > 0 && !panel.printer.state.loopback
                clip: true
                spacing: 4
                model: panel.printer.state.labels
                delegate: Rectangle {
                    width: ListView.view.width
                    height: 35
                    radius: 6
                    color: panel.printer.state.selected === index ? "#36596f" : "#223746"
                    Label {
                        anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
                        text: modelData
                    }
                    RemoteHit { remoteLabel: modelData; anchors.fill: parent; onClicked: panel.printer.select_device(index) }
                }
            }
            Label {
                visible: panel.printer.state.serial && !panel.printer.state.loopback
                text: panel.printer.state.board ? "TTL UART9：J14-21 → RX，J14-24 ← TX，共地。" : "USB 串口模式，波特率按打印机配置选择。"
            }
            Row {
                visible: !panel.printer.state.loopback
                spacing: 12
                Button {
                    objectName: "printerDetect"
                    label: "重新检测"
                    enabled: !panel.printer.state.busy
                    onTapped: panel.printer.detect()
                }
                Button {
                    width: 158
                    visible: panel.printer.state.serial
                    enabled: !panel.printer.state.busy
                    label: "波特率 " + panel.printer.state.baud
                    onTapped: panel.printer.next_baud()
                }
                Button {
                    objectName: "printSystemInfo"
                    label: "打印系统信息"
                    width: 162
                    enabled: !panel.printer.state.busy && panel.printer.state.selected >= 0
                    onTapped: panel.printer.print_system()
                }
                Button {
                    objectName: "printerTest"
                    label: "打印测试小票"
                    width: 162
                    enabled: !panel.printer.state.busy && panel.printer.state.selected >= 0
                    onTapped: panel.printer.print_test()
                }
            }
            Label {
                width: parent.width
                visible: panel.printer.state.loopback
                wrapMode: Text.WordWrap
                text: "先断开打印机电源，拔下打印机端的 TTL 插头，仅短接线束远端的 TX 与 RX。VH 和 GND 留空。完成后移除短接线再接回打印机。"
            }
            Row {
                visible: panel.printer.state.uart9
                spacing: 12
                Button {
                    objectName: "printerLoopback"
                    visible: !panel.printer.state.loopback
                    enabled: !panel.printer.state.busy
                    label: "线路自检"
                    onTapped: panel.printer.prepare_loopback(true)
                }
                Button {
                    objectName: "printerOneLine"
                    visible: !panel.printer.state.loopback
                    enabled: !panel.printer.state.busy
                    width: 170
                    label: "TTL 试打一行"
                    onTapped: panel.printer.print_one_line()
                }
                Button {
                    objectName: "printerConfirmLoop"
                    visible: panel.printer.state.loopback
                    enabled: !panel.printer.state.busy
                    width: 240
                    label: "已拔插头并短接，开始"
                    onTapped: panel.printer.run_loopback()
                }
                Button {
                    visible: panel.printer.state.loopback
                    enabled: !panel.printer.state.busy
                    label: "结束自检"
                    onTapped: panel.printer.prepare_loopback(false)
                }
            }
        }

        Column {
            visible: panel.visible && panel.page === 17
            anchors { fill: parent; margins: 20 }
            spacing: 16
            Label { text: "RGB 灯带  ·  10 颗灯珠  ·  J14 第 19 脚"; font.pixelSize: 23 }
            Label { objectName: "rgbStatus"; text: panel.rgb.state.message }
            Row {
                spacing: 10
                Repeater {
                    model: [
                        {label: "红", r: 255, g: 0, b: 0},
                        {label: "绿", r: 0, g: 255, b: 0},
                        {label: "蓝", r: 0, g: 0, b: 255},
                        {label: "白", r: 255, g: 255, b: 255},
                        {label: "关灯", r: 0, g: 0, b: 0}
                    ]
                    Button {
                        objectName: "rgbButton" + index
                        width: 90
                        label: modelData.label
                        visible: !panel.rgb.state.calibration || index < 3 || index === 4
                        enabled: !panel.rgb.state.calibration || index >= 3 || panel.rgb.state.calibration !== ["R","G","B"][index]
                        onTapped: {
                            if (panel.rgb.state.calibration && index < 3)
                                panel.rgb.observed_color(["R","G","B"][index])
                            else panel.rgb.set_color(modelData.r, modelData.g, modelData.b)
                        }
                    }
                }
            }
            Grid {
                enabled: !panel.rgb.state.calibration
                columns: 3; spacing: 8
                Repeater {
                    model: panel.rgb.effects
                    Button {
                        width: 146; height: 40
                        label: (panel.rgb.state.effect === modelData ? "✓ " : "") + modelData
                        onTapped: panel.rgb.set_effect(modelData)
                    }
                }
            }
            Row {
                enabled: !panel.rgb.state.calibration
                spacing: 12
                Button { width: 65; label: "−"; onTapped: panel.rgb.set_brightness(panel.rgb.state.brightness - 5) }
                Label { anchors.verticalCenter: parent.verticalCenter; text: "亮度 " + panel.rgb.state.brightness + "%" }
                Button { width: 65; label: "+"; onTapped: panel.rgb.set_brightness(panel.rgb.state.brightness + 5) }
                Button { width: 120; label: "测试末珠"; onTapped: panel.rgb.test_tail() }
                Button { width: 170; label: "校准颜色 · " + panel.rgb.state.order; onTapped: panel.rgb.start_calibration() }
            }
        }
    }
}
