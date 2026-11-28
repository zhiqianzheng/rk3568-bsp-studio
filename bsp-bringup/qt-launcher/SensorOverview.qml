import QtQuick 2.15

Flickable {
    id: panel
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
        onTriggered: { ambientSensor.refresh(); servoColor.refresh(); panel.ports = expansionStatus.overview() } }
    Timer { running: true; repeat: true; triggeredOnStart: true; interval: 10000
        onTriggered: fingerprintSensor.run("probe") }

    component Tile: Rectangle {
        property string title
        property string value
        width: (grid.width - grid.columnSpacing * (grid.columns-1)) / grid.columns
        height: Math.max(102, details.implicitHeight + 51)
        color: "#1b2e3b"; radius: 9
        Text { x: 12; y: 10; text: parent.title; color: "#81dccc"; font.pixelSize: 17; font.bold: true; font.family: panel.typeface }
        Text { id: details; x: 12; y: 40; width: parent.width-24; text: parent.value; textFormat: Text.PlainText
            wrapMode: Text.Wrap; color: "#e2edf3"; font.pixelSize: 16; font.family: panel.typeface }
    }
    Grid {
        id: grid
        x: 16; y: 16; width: panel.width - 32
        columns: width >= 860 ? 3 : width >= 540 ? 2 : 1
        columnSpacing: 10; rowSpacing: 10
        Tile { title: "温湿度 · DHT11"; value: env.temperature === undefined ? "暂无有效读数" : env.temperature+" °C   "+env.humidity+" %RH" }
        Tile { title: "颜色 · TCS34725"; value: rgbc.red === undefined ? "等待传感器应答" : "R "+rgbc.red+"   G "+rgbc.green+"   B "+rgbc.blue+"\n总光强 "+rgbc.clear }
        Tile { title: "超声波 · HC-SR04"; value: ultrasonicSensor.state.distance == null ? ultrasonicSensor.state.message : ultrasonicSensor.state.distance+" cm" }
        Tile { title: "六轴 · "+(imu.model || "惯性模块"); value: imu.accel ? "加速度 "+imu.accel.join(" / ")+" g\n角速度 "+imu.gyro.join(" / ")+" °/s\n芯片温度 "+imu.temperature+" °C" : imu.message }
        Tile { title: "霍尔 · 3144E"; value: hall.level < 0 ? hall.message : (hall.level ? "高电平" : "低电平")+"   "+hall.count+" 次\n"+hall.hz+" Hz   "+hall.rpm+" RPM" }
        Tile { title: "北斗 · GNSS"; value: gps.message+(gps.satellites == null ? "" : "   "+gps.satellites+" 颗卫星")+(gps.fix && gps.latitude != null ? "\n"+gps.latitude.toFixed(5)+"°, "+gps.longitude.toFixed(5)+"°" : "") }
        Tile { title: "指纹 · AS608"; value: finger.message+(finger.count >= 0 ? "\n模板 "+finger.count+" / "+finger.capacity : "") }
        Tile { title: "刷卡 · PN532"; value: nfc.message+(nfc.history.length ? "\n最近签到 "+nfc.history[0].at : "") }
        Tile { title: "连续旋转舵机"; value: servoColor.state.servoOn ? "PWM 驱动中" : "PWM 已停止" }
        Tile { title: "RGB 灯带"; value: (rgbStrip.state.effect || "RGB "+rgbStrip.state.color.join(" / "))+"\n亮度 "+rgbStrip.state.brightness+"%" }
        Tile { title: "热敏打印 · DP-628"; value: usbPrinter.state.labels.length ? usbPrinter.state.labels.join("\n") : "未发现打印接口" }
        Tile { title: "扬声器与耳机"; value: audioOutput.output+"   "+audioOutput.volume+"%" }
        Tile { title: "摄像头 · OV8858"; value: ports.camera ? "摄像头驱动已绑定" : "未检测到驱动绑定" }
        Tile { title: "显示屏 · EK79007"; value: "背光 "+screenSettings.brightness+" / "+screenSettings.maxBrightness }
        Tile { title: "USB 手柄"; value: ports.pads && ports.pads.length ? ports.pads.join("\n") : "未识别到手柄" }
        Tile { title: "SATA 存储"; value: (ports.disks || []).join("\n") }
        Tile { title: "Wi-Fi 与以太网"; value: networkStatus.lines.join("\n") }
        Tile { title: "蓝牙"; value: !bluetoothSettings.state.powered ? "蓝牙已关闭" : (bluetoothSettings.state.devices.filter(function(d){return d.connected}).map(function(d){return d.name || "无广播名称"}).join("、") || "已开启，暂无连接") }
    }
}
