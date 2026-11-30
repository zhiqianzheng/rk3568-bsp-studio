import QtQuick 2.15

Item {
    id: timerPage
    property double started: -1
    property double saved: 0
    property double current: 0
    property double previous: 0
    property int segments: 0
    function elapsed() { return saved + (started < 0 ? 0 : benchClock.milliseconds() - started) }
    function stamp(ms) {
        var cs = Math.floor(ms/10)
        function pad(v) { return v < 10 ? "0"+v : String(v) }
        return pad(Math.floor(cs/6000))+":"+pad(Math.floor(cs/100)%60)+"."+pad(cs%100)
    }
    onVisibleChanged: if (visible && started >= 0) current = elapsed()
    Timer { interval: 80; running: timerPage.visible && started >= 0; repeat: true; onTriggered: current = elapsed() }
    ListModel { id: laps }
    Column {
        x: 40; anchors.verticalCenter: parent.verticalCenter; spacing: 18
        Text { text: started >= 0 ? "正在计时" : saved > 0 ? "已暂停" : "准备计时"; color: "#8fc6ee"; font.pixelSize: 21 }
        Text { text: stamp(current); color: "white"; font.pixelSize: 54 }
        Row { spacing: 8
            Repeater { model: [started >= 0 ? "暂停" : saved > 0 ? "继续" : "开始", "记一段", "清零"]
                Rectangle { width: 94; height: 48; radius: 8; color: "#2d495a"; enabled: index === 0 || (index === 1 ? started >= 0 : started < 0 && saved > 0); opacity: enabled ? 1 : 0.4
                    Text { anchors.centerIn: parent; text: modelData; color: "white"; font.pixelSize: 18 }
                    RemoteHit { remoteLabel: modelData; anchors.fill: parent; onClicked: {
                        if (index === 0) {
                            if (started >= 0) { saved = elapsed(); started = -1; current = saved }
                            else started = benchClock.milliseconds()
                        } else if (index === 1) {
                            var t = elapsed(); segments++
                            laps.insert(0, { seq:segments, duration:stamp(t-previous), total:stamp(t) })
                            if (laps.count > 100) laps.remove(100)
                            previous = t
                        } else { saved=0; current=0; previous=0; segments=0; laps.clear() }
                    } }
                }
            }
        }
    }
    Column {
        x: parent.width*0.47; y: 38; width: parent.width*0.48; spacing: 10
        Text { text: "最近 100 段    ·    分段用时 / 累计用时"; color: "#a9c5d8"; font.pixelSize: 20 }
        Text { visible: laps.count === 0; text: "每完成一道工序，点「记一段」。"; color: "#a9c5d8"; font.pixelSize: 17 }
        ListView {
            readonly property bool remoteScroll: true
            readonly property string remoteLabel: contentHeight > height + 1 ? "分段记录" : ""
            width: parent.width; height: timerPage.height-110; clip: true; model: laps; spacing: 4
            delegate: Rectangle {
                width: ListView.view.width; height: 43; radius: 6; color: "#213440"
                Text { anchors.centerIn: parent; color: "white"; font.pixelSize: 18; text: "第 "+seq+" 段      "+duration+"      /      "+total }
            }
        }
    }
}
