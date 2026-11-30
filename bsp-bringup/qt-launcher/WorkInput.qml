import QtQuick 2.15
Rectangle {
    property alias value: input.text
    property string label
    width: 160; height: 60; radius: 6; color: "#1e323e"; border.color: input.activeFocus ? "#6fd5bc" : "#425463"
    Text { x: 10; y: 3; text: parent.label; color: "#a1b9c6"; font.pixelSize: 14 }
    TextInput { id: input; property string remoteLabel: parent.label; x: 10; y: 23; width: parent.width-20; height: 34; color: "white"; font.pixelSize: 21
        clip: true; maximumLength: 48; selectByMouse: true
        onAccepted: { focus=false; Qt.inputMethod.hide() }
    }
}
