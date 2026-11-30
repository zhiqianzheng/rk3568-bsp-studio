import QtQuick 2.15

Column {
    id: reader
    spacing: 16
    readonly property var names: ["黑","棕","红","橙","黄","绿","蓝","紫","灰","白","金","银"]
    readonly property var inks: ["#222222","#845238","#ce4240","#e98735","#edcd48","#439267","#427ac4","#9263ad","#899198","#f1f0e7","#c5a14b","#b8bcca"]
    readonly property var tolerance: ({1:1,2:2,5:0.5,6:0.25,7:0.1,8:0.05,10:5,11:10})
    property bool five: false
    property int selected: 0
    property var bands: [1,0,2,10]
    readonly property int digits: five ? 3 : 2
    function allowed(i) {
        if (selected < digits) return i < 10 && (selected > 0 || i > 0)
        if (selected === digits) return true
        return tolerance[i] !== undefined
    }
    function result() {
        var n = 0
        for (var i=0; i<digits; i++) n = n*10 + bands[i]
        var multiplier = bands[digits]
        n *= Math.pow(10, multiplier === 10 ? -1 : multiplier === 11 ? -2 : multiplier)
        var scale = n >= 1e9 ? 1e9 : n >= 1e6 ? 1e6 : n >= 1000 ? 1000 : 1
        return Number((n/scale).toPrecision(5)) + " " + ({1:"Ω",1000:"kΩ",1000000:"MΩ",1000000000:"GΩ"})[scale] + "    ±"+tolerance[bands[digits+1]]+"%"
    }
    Row {
        spacing: 24
        Rectangle {
            width: 205; height: 54; radius: 8; color: "#2d495a"
            Text { anchors.centerIn: parent; color: "white"; text: five ? "五色环 · 切换为四环" : "四色环 · 切换为五环"; font.pixelSize: 17 }
            RemoteHit { remoteLabel: five ? "切换为四环" : "切换为五环"; anchors.fill: parent; onClicked: { five = !five; selected=0; bands=five ? [1,0,0,1,1] : [1,0,2,10] } }
        }
        Text { anchors.verticalCenter: parent.verticalCenter; text: reader.result(); color: "#ffcf86"; font.pixelSize: 32 }
    }
    Text { text: "先选色环位置，再选择下方颜色"; color: "#c0d4df"; font.pixelSize: 18 }
    Row { spacing: 12
        Repeater { model: reader.bands.length
            Rectangle { width: 132; height: 74; radius: 8; color: "#203441"; border.width: 2; border.color: selected === index ? "#e9bd7b" : "#304a58"
                Rectangle { x: 8; y: 10; width: 21; height: 54; radius: 4; color: inks[bands[index]] }
                Text { x: 39; anchors.verticalCenter: parent.verticalCenter; text: (index < digits ? "第 "+(index+1)+" 位" : index === digits ? "倍率" : "误差")+"\n"+names[bands[index]]; color: "white"; font.pixelSize: 16 }
                RemoteHit { remoteLabel: (index < digits ? "第" + (index+1) + "位" : index === digits ? "倍率" : "误差") + names[bands[index]]; anchors.fill: parent; onClicked: selected = index }
            }
        }
    }
    Grid { columns: 6; spacing: 10
        Repeater { model: reader.names
            Rectangle { width: 104; height: 48; radius: 7; color: "#263b49"; enabled: reader.allowed(index); opacity: enabled ? 1 : 0.3
                Rectangle { x: 13; anchors.verticalCenter: parent.verticalCenter; width: 24; height: 24; radius: 12; color: inks[index] }
                Text { x: 49; anchors.verticalCenter: parent.verticalCenter; text: modelData; color: "white"; font.pixelSize: 18 }
                RemoteHit { remoteLabel: modelData; anchors.fill: parent; onClicked: { var b=bands.slice(); b[selected]=index; bands=b } }
            }
        }
    }
}
