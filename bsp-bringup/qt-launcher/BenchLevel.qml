import QtQuick 2.15

Item {
    id: level
    property var sample: visible ? motionSensor.state : ({})
    readonly property var a: sample.accel || [0,0,0]
    readonly property real magnitude: Math.sqrt(a[0]*a[0]+a[1]*a[1]+a[2]*a[2])
    readonly property bool usable: !!sample.accel && magnitude > 0.85 && magnitude < 1.15
    function angle(i) { return Math.asin(Math.max(-1, Math.min(1, a[i]/(magnitude || 1))))*180/Math.PI }
    property real zeroX: 0
    property real zeroY: 0
    property bool relative: false
    readonly property real tiltX: angle(0) - zeroX
    readonly property real tiltY: angle(1) - zeroY
    Rectangle {
        id: dial
        anchors { verticalCenter: parent.verticalCenter; left: parent.left; leftMargin: 68 }
        width: 290; height: width; radius: width/2
        color: "#162d39"; border.color: "#619aab"; border.width: 2
        Rectangle { anchors.centerIn: parent; width: 130; height: width; radius: width/2; color: "transparent"; border.color: "#365961" }
        Rectangle { anchors.centerIn: parent; width: parent.width-12; height: 1; color: "#54808a" }
        Rectangle { anchors.centerIn: parent; height: parent.height-12; width: 1; color: "#54808a" }
        Rectangle {
            visible: level.usable
            width: 28; height: width; radius: width/2; color: "#75edc3"
            property real scaleFactor: 119/Math.max(30, Math.sqrt(tiltX*tiltX + tiltY*tiltY))
            x: (parent.width-width)/2 + tiltX*scaleFactor
            y: (parent.height-height)/2 - tiltY*scaleFactor
        }
    }
    Column {
        anchors { left: dial.right; leftMargin: 65; verticalCenter: parent.verticalCenter }
        spacing: 16
        Text { color: "#82dcbf"; font.pixelSize: 22; text: relative ? "相对参考面" : "相对水平面" }
        Text { color: "white"; font.pixelSize: 34; text: usable ? "X   "+tiltX.toFixed(1)+"°     Y   "+tiltY.toFixed(1)+"°" : "—" }
        Text { color: "#b4cbd6"; font.pixelSize: 17; text: !sample.accel ? (sample.message || "等待采样") : !usable ? "请保持模块静止" : "将模块平放在待测面，静止后读数。" }
        Row {
            spacing: 12
            Repeater { model: ["以当前面归零","恢复水平基准"]
                Rectangle {
                    width: 148; height: 48; radius: 8; color: "#2d495a"
                    enabled: index === 0 ? usable : relative; opacity: enabled ? 1 : 0.45
                    Text { anchors.centerIn: parent; text: modelData; color: "white"; font.pixelSize: 18 }
                    RemoteHit { remoteLabel: modelData; anchors.fill: parent; onClicked: { relative = index === 0; zeroX = relative ? angle(0) : 0; zeroY = relative ? angle(1) : 0 } }
                }
            }
        }
    }
}
