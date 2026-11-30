import QtQuick 2.15
Rectangle {
    property string label
    property string remoteLabel: label
    signal tapped()
    width: Math.max(108, caption.implicitWidth + 28); height: 44; radius: 7
    color: hit.pressed ? "#375c69" : "#294655"; opacity: enabled ? 1 : 0.42
    Text { id: caption; anchors.centerIn: parent; color: "white"; text: parent.label; font.pixelSize: 17 }
    MouseArea { id: hit; anchors.fill: parent; onClicked: parent.tapped() }
}
