import QtQuick 2.15

Item {
    id: panel
    objectName: "codexVoicePanel"
    property var controller
    property string typeface
    readonly property var chat: controller ? controller.state :
            ({ hasMessages: false, phase: "idle", status: "", speak: false, headset: true, canReplay: false })
    readonly property bool idle: chat.phase === "idle"
    readonly property bool recording: chat.phase === "recording"
    readonly property bool speaking: chat.phase === "synthesizing" || chat.phase === "playing"
    property bool sessionActive: visible
    onSessionActiveChanged: if (controller) controller.set_active(sessionActive)
    onVisibleChanged: {
        if (!visible) input.focus = false
    }

    property bool chinese: true
    readonly property string syllable: chinese ? (input.text.slice(0, input.cursorPosition).match(/[a-zA-Z]+$/) || [""])[0] : ""
    readonly property var choices: controller && syllable ? controller.candidates(syllable) : []
    function commitChoice(word) {
        var start = input.cursorPosition - syllable.length
        var used = controller.consumed_letters(syllable, word)
        var remaining = syllable.length - used
        input.remove(start, start + used)
        input.insert(start, word)
        input.cursorPosition = start + word.length + remaining
    }

    function send() {
        if (!panel.idle || !input.text.trim()) return
        controller.send_text(input.text)
        input.clear()
        Qt.inputMethod.hide()
        input.focus = false
    }

    component Action: Rectangle {
        id: button
        property string label
        property string remoteLabel: label
        signal tapped
        height: 42
        width: word.implicitWidth + 26
        radius: 8
        color: hit.pressed ? "#42617a" : "#244154"
        opacity: enabled ? 1 : 0.45
        Text {
            id: word
            anchors.centerIn: parent
            text: button.label
            color: "#eef6fb"
            font.family: panel.typeface
            font.pixelSize: 17
        }
        MouseArea { id: hit; anchors.fill: parent; onClicked: button.tapped() }
    }

    Row {
        id: settings
        anchors { top: parent.top; left: parent.left; margins: 18 }
        spacing: 10
        Action {
            label: panel.chat.headset ? "麦克风：耳麦" : "麦克风：主麦"
            enabled: panel.idle
            onTapped: panel.controller.toggle_mic()
        }
        Action {
            label: panel.chat.speak ? "扬声器朗读：开" : "扬声器朗读：关"
            onTapped: panel.controller.toggle_speaker()
        }
        Action {
            label: panel.speaking ? "停止朗读" : "重播回复"
            enabled: panel.speaking || (panel.idle && panel.chat.canReplay)
            onTapped: panel.speaking ? panel.controller.stop_audio() : panel.controller.replay()
        }
        Action {
            label: !panel.chat.accelerate ? "仅板端" : panel.chat.linked ? "电脑加速" : "自动·板端"
            enabled: panel.idle
            onTapped: panel.controller.toggle_acceleration()
        }
        Action {
            label: panel.chinese ? "拼音" : "英文"
            onTapped: panel.chinese = !panel.chinese
        }
        Action {
            label: "新对话"
            enabled: panel.idle && panel.chat.hasMessages
            onTapped: panel.controller.new_chat()
        }
    }

    ListView {
        id: conversation
        objectName: "codexConversation"
        anchors { top: settings.bottom; bottom: candidates.top; left: parent.left; right: parent.right; margins: 18 }
        model: controller ? controller.conversation : []
        clip: true
        spacing: 14
        boundsBehavior: Flickable.StopAtBounds
        delegate: Item {
            readonly property bool fromUser: modelData.role === "user"
            width: conversation.width
            height: participant.height + bubble.height + 6 + (repeatButton.visible ? repeatButton.height + 4 : 0)
            Text {
                id: participant
                anchors.right: fromUser ? bubble.right : undefined
                anchors.left: fromUser ? undefined : bubble.left
                text: fromUser ? "你" : "Codex"
                color: "#9eb8cd"
                font.family: panel.typeface
                font.pixelSize: 15
            }
            Rectangle {
                id: bubble
                anchors.top: participant.bottom
                anchors.topMargin: 6
                anchors.left: fromUser ? undefined : parent.left
                anchors.right: fromUser ? parent.right : undefined
                width: Math.min(parent.width * 0.78, Math.max(75, body.implicitWidth + 26))
                height: body.height + 22
                radius: 12
                color: fromUser ? "#1c5149" : "#20374a"
                Text {
                    id: body
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 }
                    text: modelData.text || "…"
                    color: "#eef6fb"
                    font.family: panel.typeface
                    font.pixelSize: 19
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                }
            }
            Action {
                id: repeatButton
                visible: !fromUser && !!modelData.text
                enabled: panel.idle
                anchors.left: bubble.left
                anchors.top: bubble.bottom
                anchors.topMargin: 4
                label: "重播"
                onTapped: panel.controller.replay_message(index)
            }
        }
        Text {
            anchors.centerIn: parent
            visible: conversation.count === 0
            text: panel.chat.manual ? (panel.chat.headset ? "轻点耳机键，松开后说，再点发送" : "按住线控键或屏幕按钮说话") : panel.chat.listening ? "正在听，中文和英文都可以" : "对话已暂停"
            color: "#9eb8cd"
            font.family: panel.typeface
            font.pixelSize: 20
        }
    }

    Connections {
        target: panel.controller
        function onConversationChanged() {
            if (panel.visible && !conversation.moving)
                Qt.callLater(function() { conversation.positionViewAtEnd() })
        }
    }

    ListView {
        id: candidates
        anchors { left: parent.left; right: parent.right; bottom: status.top; margins: 8 }
        height: panel.choices.length ? 44 : 0
        clip: true
        orientation: ListView.Horizontal
        spacing: 6
        model: panel.choices
        onModelChanged: positionViewAtBeginning()
        delegate: Action {
            label: modelData
            onTapped: panel.commitChoice(modelData)
        }
    }

    Text {
        id: status
        objectName: "codexVoiceStatus"
        anchors { left: parent.left; right: parent.right; bottom: composer.top; leftMargin: 18; rightMargin: 18; bottomMargin: 9 }
        text: panel.chat.hookRecording ? "取消本次录音" : talk.discard ? "松手取消，移回按钮可继续" : panel.chat.partial || panel.chat.status
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: "#add1e6"
        font.family: panel.typeface
        font.pixelSize: 16
    }

    Row {
        id: composer
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 18 }
        spacing: 10
        Rectangle {
            visible: panel.chat.manual && panel.chat.listening
            objectName: "codexPressToTalk"
            width: 170
            height: 48
            radius: 8
            color: talk.discard ? "#9c4343" : "#246256"
            opacity: talk.enabled ? 1 : 0.5
            Text {
                anchors.centerIn: parent
                text: panel.chat.hookRecording ? "取消本次录音" : talk.discard ? "松手取消" : panel.recording ? "松开发送 ↑取消" : "按住说话"
                color: "#f1f8fa"
                font.family: panel.typeface
                font.pixelSize: 19
            }
            MouseArea {
                id: talk
                property string remoteLabel: panel.chat.hookRecording ? "取消本次录音" : "按住说话"
                function remoteBegin() { input.focus = false; Qt.inputMethod.hide(); if (!panel.chat.hookRecording) panel.controller.start_recording() }
                function remoteEnd(cancelled) {
                    if (cancelled || panel.chat.hookRecording) panel.controller.stop_audio()
                    else panel.controller.finish_recording()
                }
                anchors.fill: parent
                enabled: panel.idle || panel.recording
                property bool discard: false
                preventStealing: true
                onPositionChanged: if (pressed) discard = mouse.y < -12
                onPressed: {
                    discard = false
                    input.focus = false
                    Qt.inputMethod.hide()
                    if (!panel.chat.hookRecording) panel.controller.start_recording()
                }
                onReleased: {
                    if (panel.chat.hookRecording || discard || mouse.y < -12) panel.controller.stop_audio()
                    else panel.controller.finish_recording()
                    discard = false
                }
                onCanceled: {
                    discard = false
                    if (panel.recording) panel.controller.stop_audio()
                }
            }
        }
        Action {
            label: panel.chat.listening ? "暂停对话" : "继续对话"
            onTapped: panel.controller.toggle_listening()
        }
        Action {
            label: panel.chat.manual ? "切到免提" : "切到线控"
            onTapped: panel.controller.toggle_handsfree()
        }
        Rectangle {
            width: Math.max(90, composer.width - (panel.chat.manual && panel.chat.listening ? 170 + 10 : 0) - 335)
            height: 48
            radius: 8
            color: "#182c3c"
            border.color: input.activeFocus ? "#6abbab" : "#335267"
            Text {
                anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
                visible: !input.text && !input.activeFocus
                text: "输入文字"
                color: "#9eb8cd"
                font.family: panel.typeface
                font.pixelSize: 18
            }
            TextInput {
                id: input
                    property string remoteLabel: "输入消息"
                objectName: "codexMessageInput"
                anchors { fill: parent; leftMargin: 12; rightMargin: 12 }
                verticalAlignment: TextInput.AlignVCenter
                color: "#edf6fa"
                font.family: panel.typeface
                font.pixelSize: 19
                clip: true
                maximumLength: 1500
                readOnly: !panel.idle
                inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                onAccepted: {
                    if (panel.choices.length) panel.commitChoice(panel.choices[0])
                    else panel.send()
                }
            }
        }
        Action {
            objectName: "codexSendMessage"
            label: "发送"
            width: 76
            height: 48
            enabled: panel.idle && input.text.trim().length > 0
            onTapped: panel.send()
        }
    }

    Rectangle {
        anchors.fill: parent
        z: 80
        readonly property bool remoteModal: true
        function remoteBack() { boardAdmin.cancel() }
        color: "#f5182532"
        visible: typeof boardAdmin !== "undefined" && !boardAdmin.state.sessionEnabled && !!boardAdmin.state.command
        MouseArea { anchors.fill: parent }
        Column {
            anchors.fill: parent; anchors.margins: 24; spacing: 12
            Text { text: "本机管理员操作"; color: "white"; font.pixelSize: 24 }
            Text { width: parent.width; text: parent.parent.visible ? boardAdmin.state.reason : ""
                textFormat: Text.PlainText; color: "#c5dce6"; wrapMode: Text.WrapAnywhere }
            Flickable {
                width: parent.width; height: Math.max(90, parent.height - 158)
                clip: true; contentHeight: script.implicitHeight
                Text { id: script; width: parent.width; text: parent.parent.parent.visible ? boardAdmin.state.command : ""
                    textFormat: Text.PlainText; color: "white"; font.family: "monospace"; font.pixelSize: 19; wrapMode: Text.WrapAnywhere }
            }
            Row { spacing: 16
                Action { label: "取消"; onTapped: boardAdmin.cancel() }
                Action { remoteLabel: ""; label: "授权本次会话"; onTapped: boardAdmin.set_session_enabled(true) }
                Action { remoteLabel: ""; label: "仅执行此条"; enabled: parent.parent.parent.visible && !boardAdmin.state.running
                    onTapped: boardAdmin.approve() }
            }
        }
    }
}
