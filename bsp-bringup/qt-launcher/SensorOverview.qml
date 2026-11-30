import QtQuick 2.15

Flickable {
    id: panel
    readonly property bool remoteScroll: true
    readonly property string remoteLabel: contentHeight > height + 1 ? "外设读数" : ""
    property string typeface
    clip: true
    contentWidth: width
    contentHeight: grid.height + 32
    boundsBehavior: Flickable.StopAtBounds
    property var env: ambientSensor.state.values
    property var rgbc: servoColor.state.sample
    property var imu: motionSensor.state
    property var gps: gnssReceiver.state
    property var hall: hallSensor.state
    property var finger: fingerprintSensor.state
    property var nfc: nfcReader.state
    property var ports: ({})
    Timer { running: true; repeat: true; triggeredOnStart: true; interval: 1000
        onTriggered: { ambientSensor.refresh(); servoColor.refresh(); panel.ports = expansionStatus.overview(); grid.arrange() } }
    Timer { running: true; repeat: true; triggeredOnStart: true; interval: 10000
        onTriggered: fingerprintSensor.run("probe") }

    component Tile: Rectangle {
        property string title
        property string value
        required property int priority
        property double lastReady: -10000
        property int lastReadyPriority: 2
        width: (grid.width - grid.columnSpacing * (grid.columns-1)) / grid.columns
        height: Math.max(102, details.implicitHeight + 51)
        color: "#1b2e3b"; radius: 9
        Text { x: 12; y: 10; text: parent.title; color: "#81dccc"; font.pixelSize: 17; font.bold: true; font.family: panel.typeface }
        Text { id: details; x: 12; y: 40; width: parent.width-24; text: parent.value; textFormat: Text.PlainText
            wrapMode: Text.Wrap; color: "#e2edf3"; font.pixelSize: 16; font.family: panel.typeface }
    }
    Item {
        id: grid
        // 同组保持原顺序。单次超时立即更新文字，连续五秒无数据再后移。
        function arrange() {
            if (panel.moving || !children.length) return
            var now = Date.now()
            var groups = [[], [], []]
            for (var i = 0; i < children.length; ++i) {
                var tile = children[i]
                var rank = tile.priority
                if (rank < 2) {
                    tile.lastReady = now
                    tile.lastReadyPriority = rank
                } else if (now - tile.lastReady < 5000) {
                    rank = tile.lastReadyPriority
                }
                groups[rank].push(tile)
            }
            var tiles = groups[0].concat(groups[1], groups[2])
            var top = 0, rowHeight = 0
            for (i = 0; i < tiles.length; ++i) {
                var col = i % columns
                if (i && col === 0) {
                    top += rowHeight + rowSpacing
                    rowHeight = 0
                }
                tiles[i].x = col * (tiles[i].width + columnSpacing)
                tiles[i].y = top
                rowHeight = Math.max(rowHeight, tiles[i].height)
            }
            height = top + rowHeight
        }
        Component.onCompleted: arrange()
        onWidthChanged: Qt.callLater(arrange)
        x: 16; y: 16; width: panel.width - 32
        readonly property int columns: width >= 860 ? 3 : width >= 540 ? 2 : 1
        readonly property int columnSpacing: 10
        readonly property int rowSpacing: 10
        Tile { priority: (env.temperature !== undefined) ? 0 : 2; title: "温湿度 · DHT11"; value: env.temperature === undefined ? "暂无有效读数" : env.temperature+" °C   "+env.humidity+" %RH" }
        Tile { priority: (rgbc.red !== undefined) ? 0 : 2; title: "颜色 · TCS34725"; value: rgbc.red === undefined ? "等待传感器应答" : "R "+rgbc.red+"   G "+rgbc.green+"   B "+rgbc.blue+"\n总光强 "+rgbc.clear }
        Tile { priority: (ultrasonicSensor.state.distance != null) ? 0 : 2; title: "超声波 · HC-SR04"; value: ultrasonicSensor.state.distance == null ? ultrasonicSensor.state.message : ultrasonicSensor.state.distance+" cm" }
        Tile { priority: (!!imu.accel) ? 0 : 2; title: "六轴 · "+(imu.model || "惯性模块"); value: imu.accel ? "加速度 "+imu.accel.join(" / ")+" g\n角速度 "+imu.gyro.join(" / ")+" °/s\n芯片温度 "+imu.temperature+" °C" : imu.message }
        Tile { priority: (hall.level >= 0) ? 0 : 2; title: "霍尔 · 3144E"; value: hall.level < 0 ? hall.message : (hall.level ? "高电平" : "低电平")+"   "+hall.count+" 次\n"+hall.hz+" Hz   "+hall.rpm+" RPM" }
        Tile { priority: (gps.fix !== undefined || gps.satellites !== undefined) ? 0 : 2; title: "北斗 · GNSS"; value: gps.message+(gps.satellites == null ? "" : "   "+gps.satellites+" 颗卫星")+(gps.fix && gps.latitude != null ? "\n"+gps.latitude.toFixed(5)+"°, "+gps.longitude.toFixed(5)+"°" : "") }
        Tile { priority: (finger.count >= 0) ? 0 : 2; title: "指纹 · AS608"; value: finger.message+(finger.count >= 0 ? "\n已录入 "+finger.count+" 枚指纹，最多可存 "+finger.capacity+" 枚" : "") }
        Tile { priority: (!!nfc.firmware) ? 0 : 2; title: "刷卡 · PN532"; value: nfc.message+(nfc.history.length ? "\n最近签到 "+nfc.history[0].at : "") }
        Tile { priority: (servoColor.state.servoStatus === "PWM off" || servoColor.state.servoOn) ? 1 : 2; title: "连续旋转舵机"; value: servoColor.state.servoOn ? "PWM 驱动中" : "PWM 已停止" }
        Tile { priority: (rgbStrip.state.message.indexOf("发送失败") !== 0) ? 1 : 2; title: "RGB 灯带"; value: (rgbStrip.state.effect || "RGB "+rgbStrip.state.color.join(" / "))+"\n亮度 "+rgbStrip.state.brightness+"%" }
        Tile { priority: (usbPrinter.state.labels.length > 0) ? 0 : 2; title: "热敏打印 · DP-628"; value: usbPrinter.state.labels.length ? usbPrinter.state.labels.join("\n") : "未发现打印接口" }
        Tile { priority: (["板载扬声器","耳机","蓝牙"].indexOf(audioOutput.output) >= 0) ? 1 : 2; title: "扬声器与耳机"; value: audioOutput.output+"   "+audioOutput.volume+"%" }
        Tile { priority: (!!ports.camera) ? 1 : 2; title: "摄像头 · OV8858"; value: ports.camera ? "摄像头驱动已绑定" : "未检测到驱动绑定" }
        Tile { priority: (screenSettings.maxBrightness > 0) ? 1 : 2; title: "显示屏 · EK79007"; value: "背光 "+screenSettings.brightness+" / "+screenSettings.maxBrightness }
        Tile { priority: (ports.pads && ports.pads.length > 0) ? 0 : 2; title: "USB 手柄"; value: ports.pads && ports.pads.length ? ports.pads.join("\n") : "未识别到手柄" }
        Tile { priority: ((ports.disks || []).some(function(row){ return /^sd[a-z]+\s/.test(row) })) ? 0 : 2; title: "SATA 存储"; value: (ports.disks || []).join("\n") }
        Tile { priority: (networkStatus.lines.some(function(line){ return line.indexOf("未连接") < 0 })) ? 0 : 2; title: "Wi-Fi 与以太网"; value: networkStatus.lines.join("\n") }
        Tile { priority: (bluetoothSettings.state.powered && bluetoothSettings.state.devices.some(function(d){ return d.connected })) ? 0 : 2; title: "蓝牙"; value: !bluetoothSettings.state.powered ? "蓝牙已关闭" : (bluetoothSettings.state.devices.filter(function(d){return d.connected}).map(function(d){return d.name || "无广播名称"}).join("、") || "已开启，暂无连接") }
    }
}
