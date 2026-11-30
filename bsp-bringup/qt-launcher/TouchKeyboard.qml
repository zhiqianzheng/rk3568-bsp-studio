import QtQuick 2.15
import QtQuick.VirtualKeyboard 2.4
import QtQuick.VirtualKeyboard.Settings 2.2

Item {
    id: board
    property bool chinese: true
    property bool remoteTyping: false
    property bool uppercase: false
    property bool symbols: false
    property string spelling: ""
    readonly property bool active: nativePanel.active
    readonly property var choices: spelling ? codexVoice.candidates(spelling) : []
    implicitHeight: chinese || remoteTyping ? (remoteTyping && !chinese ? 270 : 225) : nativePanel.height + 38
    onActiveChanged: if (!active) { spelling = ""; remoteTyping = false; uppercase = false; symbols = false }
    Connections {
        target: InputContext
        function onInputItemChanged() { board.spelling = "" }
    }
    Component.onCompleted: VirtualKeyboardSettings.locale = "en_US"

    function selectWord(word) {
        var used = codexVoice.consumed_letters(spelling, word)
        if (!used) return
        InputContext.commit(word)
        spelling = spelling.slice(used)
    }
    function enter(key) {
        if (key === "中 / EN") { spelling = ""; symbols = false; chinese = !chinese }
        else if (key === "大写" || key === "小写") uppercase = !uppercase
        else if (key === "符号" || key === "字母") symbols = !symbols
        else if (key === "收起") { spelling = ""; Qt.inputMethod.hide() }
        else if (key === "退格") {
            if (spelling) spelling = spelling.slice(0,-1)
            else InputContext.sendKeyClick(Qt.Key_Backspace, "")
        } else if (key === "空格" || key === "确定") {
            if (spelling) { if (choices.length) selectWord(choices[0]); else { InputContext.commit(spelling); spelling = "" } }
            else if (key === "空格") InputContext.commit(" ")
            else InputContext.sendKeyClick(Qt.Key_Return, "\n")
        } else if (chinese && /^[a-z]$/.test(key)) spelling += key
        else { if (spelling && choices.length) selectWord(choices[0]); InputContext.commit(key) }
    }
    component Key: Rectangle {
        property string label
        readonly property string remoteLabel: label
        function remoteActivate() { tap() }
        signal tap
        color: hit.pressed ? "#456981" : "#294458"
        radius: 5
        Text { anchors.centerIn: parent; text: parent.label; font.family: window.menuFont; font.pixelSize: 18; color: "white" }
        MouseArea { id: hit; anchors.fill: parent; onClicked: parent.tap() }
    }
    Rectangle { anchors.fill: parent; color: "#152633" }
    Row {
        id: header
        spacing: 4
        Key { width: 100; height: 36; label: board.chinese ? "中文拼音" : "切换中文"; onTap: board.enter("中 / EN") }
        Text { width: Math.min(board.width * 0.28,implicitWidth); elide: Text.ElideLeft; text: board.spelling; color: "white"; font.pixelSize: 18 }
        ListView {
            width: Math.max(0, board.width-x); height: 36; clip: true
            orientation: ListView.Horizontal; spacing: 4; model: board.choices
            onModelChanged: positionViewAtBeginning()
            delegate: Key { width: Math.max(44,label.length*24); height: 36; label: modelData
                onTap: board.selectWord(modelData) }
        }
    }
    InputPanel { id: nativePanel; visible: !board.chinese && !board.remoteTyping; width: parent.width; anchors.bottom: parent.bottom }
    Column {
        visible: board.chinese || board.remoteTyping
        anchors { top: header.bottom; horizontalCenter: parent.horizontalCenter; topMargin: 4 }
        spacing: 4
        Repeater {
            model: {
                var rows = board.symbols ? ["!@#$%^&*()", "-_=+[]{};:", "'\"/\\|,.<>?`~"] : ["qwertyuiop","asdfghjkl","zxcvbnm"]
                if (!board.chinese && board.uppercase) rows = rows.map(function(r) { return r.toUpperCase() })
                if (!board.chinese) rows.unshift("1234567890")
                return rows.map(function(r) { return r.split("") }).concat([board.chinese
                    ? ["中 / EN","，","。","空格","退格","确定","收起"]
                    : ["中 / EN",board.uppercase ? "小写" : "大写",board.symbols ? "字母" : "符号","空格","退格","确定","收起"]])
            }
            delegate: Row {
                id: line
                property var keys: modelData
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 4
                Repeater { model: line.keys
                    delegate: Key { width: Math.floor(board.width/Math.max(10,line.keys.length))-4; height: 42; label: modelData; onTap: board.enter(label) }
                }
            }
        }
    }
}
