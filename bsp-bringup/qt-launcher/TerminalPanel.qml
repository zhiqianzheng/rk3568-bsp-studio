import QtQuick 2.15
import QMLTermWidget 1.0

Item {
    id: panel
    objectName: "localTerminalPanel"
    signal closeRequested()

    component Control: Rectangle {
        id: control
        property string label
        property string remoteLabel: ({"↑":"光标上移", "↓":"光标下移", "←":"光标左移", "→":"光标右移"})[label] || label
        signal tapped()
        width: label.length > 3 ? 100 : 58
        height: 37
        radius: 7
        color: click.pressed ? "#42617a" : "#293e51"
        Text {
            text: control.label
            anchors.centerIn: parent
            color: "#e6f2fa"
            font.pixelSize: 16
        }
        MouseArea { id: click; anchors.fill: parent; onClicked: control.tapped() }
    }

    function key(code, modifier, text) {
        terminal.forceActiveFocus()
        terminal.simulateKeyPress(code, modifier, true, 0, text || "")
    }

    Row {
        id: toolbar
        anchors { top: parent.top; left: parent.left; right: parent.right; margins: 10 }
        spacing: 7
        Control { label: "键盘"; onTapped: {
                terminal.forceActiveFocus()
                if (Qt.inputMethod.visible)
                    Qt.inputMethod.hide()
                else
                    Qt.inputMethod.show()
            } }
        Control { label: "Ctrl+C"; onTapped: panel.key(Qt.Key_C, Qt.ControlModifier, "\u0003") }
        Control { label: "Tab"; onTapped: panel.key(Qt.Key_Tab, Qt.NoModifier, "\t") }
        Control { label: "Esc"; onTapped: panel.key(Qt.Key_Escape, Qt.NoModifier, "\u001b") }
        Control { label: "↑"; onTapped: panel.key(Qt.Key_Up, Qt.NoModifier) }
        Control { label: "↓"; onTapped: panel.key(Qt.Key_Down, Qt.NoModifier) }
        Control { label: "←"; onTapped: panel.key(Qt.Key_Left, Qt.NoModifier) }
        Control { label: "→"; onTapped: panel.key(Qt.Key_Right, Qt.NoModifier) }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            leftPadding: 5
            text: "板端本地 · Debian"
            color: "#aac0d0"
            font.pixelSize: 16
        }
    }

    QMLTermWidget {
        id: terminal
        objectName: "localTerminalScreen"
        anchors { top: toolbar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; margins: 10 }
        font.family: "Monospace"
        font.pixelSize: 18
        colorScheme: "WhiteOnBlack"
        focus: true
        session: QMLTermSession {
            id: shell
            objectName: "localTerminalSession"
            shellProgram: "/opt/qt-launcher/terminal-shell"
            initialWorkingDirectory: "/home/boardterm"
            onFinished: Qt.callLater(panel.closeRequested)
        }
        Component.onCompleted: {
            shell.startShellProgram()
            forceActiveFocus()
        }
    }
}
