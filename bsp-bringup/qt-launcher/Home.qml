import QtQuick 2.15
import QtQuick.Window 2.15
import Board 1.0

PanelWindow {
    id: window
    readonly property QtObject cameraItem: preview
    readonly property QtObject aiCameraItem: aiPanel.previewItem
    readonly property QtObject musicItem: lx
    readonly property QtObject videoItem: video
    readonly property QtObject gameItem: games.emulatorItem
    inverted: screenSettings.panelInverted
    width: 1024
    height: 600
    visible: true
    visibility: Window.FullScreen
    color: "#101923"
    title: "RK3568"
    readonly property real keyboardInset: touchKeyboard.item && touchKeyboard.item.active ? touchKeyboard.height : 0
    property bool voiceInBackground: false
    property bool voiceExpanded: false
    readonly property bool voiceActive: voiceInBackground || page === 23
    readonly property bool remotePrivate: page === 20 || page === 23 || voiceExpanded || remotePanel.localCodeVisible

    property var focusBeforeVoice: null
    onVoiceExpandedChanged: {
        if (voiceExpanded) {
            focusBeforeVoice = window.activeFocusItem
            voiceSheet.forceActiveFocus()
        } else {
            if (focusBeforeVoice && focusBeforeVoice.visible && focusBeforeVoice.enabled)
                focusBeforeVoice.forceActiveFocus()
            focusBeforeVoice = null
        }
    }

    function toggleVoicePanel() {
        if (remoteDesktop.webPointer) return
        if (!voiceActive) boardAdmin.set_session_enabled(true)
        desktopMenu.mode = ""
        volumeBox.visible = false
        musicMenu.visible = false
        if (page === 23) {
            voiceInBackground = true
            voiceExpanded = false
            goBack()
        } else {
            voiceInBackground = true
            voiceExpanded = !voiceExpanded
        }
        Qt.inputMethod.hide()
    }
    function endBackgroundVoice() {
        if (page === 23) openPage(-1)
        voiceExpanded = false
        voiceInBackground = false
        codexVoice.close_session()
        Qt.inputMethod.hide()
    }
    Connections {
        target: boardAdmin
        function onChanged() {
            if (!boardAdmin.state.sessionEnabled && boardAdmin.state.command && window.voiceInBackground && window.page !== 23)
                window.voiceExpanded = true
        }
    }
    onPageChanged: {
        usbPrinter.set_active(page === 22 || page === 28 || page === 31)
        infraredRemote.set_page_open(page === 38)
    }
    property int page: -1
    property int folder: -1
    property int homeSelection: 0
    property int folderSelection: 0
    property int musicSelection: 0
    property bool outsideTiles: false
    readonly property var musicPages: [24, 26]
    property bool musicFromMenu: false
    readonly property int shortcutSelection: folder < 0 ? homeSelection : folderSelection
    readonly property bool showSelection: infraredRemote.state.navigationEnabled && infraredRemote.state.learned.length > 0
    readonly property color selectionColor: "#ffd36d"
    readonly property var apps: [
        { title: "摄像头", accent: "#54d3b2", page: 0 },
        { title: "设备信息", accent: "#79adff", page: 1 },
        { title: "屏幕设置", accent: "#f6c375", page: 2 },
        { title: "音乐", accent: "#d0a4ff", page: 3 },
        { title: "舵机", accent: "#f38a92", page: 4 },
        { title: "AI 模型", accent: "#79d4d5", page: 5 },
        { title: "Wi-Fi 设置", accent: "#79adff", page: 6 },
        { title: "颜色传感器", accent: "#54d3b2", page: 7 },
        { title: "温湿度传感器", accent: "#f6c375", page: 8 },
        { title: "蓝牙", accent: "#77bbfe", page: 9 },
        { title: "远程控制", accent: "#6cd5bd", page: 10 },
        { title: "指纹识别", accent: "#bc9dff", page: 11 },
        { title: "北斗定位", accent: "#79adff", page: 12 },
        { title: "霍尔测速", accent: "#f6c375", page: 13 },
        { title: "超声波测距", accent: "#54d3b2", page: 14 },
        { title: "NFC 读卡", accent: "#bc9dff", page: 15 },
        { title: "扬声器", accent: "#f6c375", page: 16 },
        { title: "RGB 灯带", accent: "#f38a92", page: 17 },
        { title: "游戏", accent: "#e8b975", page: 18 },
        { title: "天气", accent: "#ffcc80", page: 19 },
        { title: "终端", accent: "#8bdbb1", page: 20 },
        { title: "六轴传感器", accent: "#78ccde", page: 21 },
        { title: "热敏打印机", accent: "#ffca87", page: 22 },
        { title: "Codex 管理员语音", accent: "#8ddbc3", page: 23 },
        { title: "落雪音乐", accent: "#9ecfff", page: 24 },
        { title: "壁纸设置", accent: "#83c5af", page: 25 },
        { title: "测试音乐", accent: "#7ad9b3", page: 26 },
        { title: "哔哩哔哩", accent: "#ff99b8", page: 27 },
        { title: "AI 生图", accent: "#ecb189", page: 28 },
        { title: "USB 手柄", accent: "#e8b975", page: 29 },
        { title: "SATA 硬盘", accent: "#8ccab8", page: 30 },
        { title: "外设总览", accent: "#65ddbd", page: 31 },
        { title: "环境值守", accent: "#ffc483", page: 32 },
        { title: "应用 OTA 升级", accent: "#79adff", page: 33 },
        { title: "安装找平验收", accent: "#75edc3", page: 34 },
        { title: "电阻选型台", accent: "#ffcf86", page: 35 },
        { title: "工序节拍台", accent: "#8fc6ee", page: 36 },
        { title: "日期与时间", accent: "#8fc6ee", page: 37 },
        { title: "红外遥控", accent: "#ffb58c", page: 38 },
        { title: "硬件视觉管线", accent: "#4de2c2", page: 39 }
    ]
    readonly property var folders: [
        { title: "视觉与 AI", summary: "摄像头 · AI · 硬件管线", accent: "#54d3b2", apps: [0, 5, 39] },
        { title: "外设与环境", summary: "传感器 · 定位 · 打印", accent: "#f38a92", apps: [32, 38, 4, 7, 8, 11, 12, 13, 14, 15, 16, 17, 21, 22, 29, 30] },
        { title: "系统工具", summary: "网络 · 蓝牙 · 远程控制", accent: "#79adff", apps: [1, 2, 6, 9, 10, 19, 25, 33, 37] }
    ]
    readonly property bool atDesktop: page < 0 && folder < 0
    readonly property string menuFont: menuTypeface.status === FontLoader.Ready ? menuTypeface.name : Qt.application.font.family
    readonly property var desktopEntries: folder < 0 ? folders.concat([apps[3], apps[18], apps[20], apps[23], apps[28], apps[27], apps[31], apps[34], apps[35], apps[36]]) :
        folders[folder].apps.map(function(pageIndex) { return apps[pageIndex] })
    property string cameraStatus: ""
    FontLoader { id: titleFont; source: "TitleFont.otf" }
    FontLoader { id: menuTypeface; source: "VoiceFont.ttf" }
    Component.onCompleted: { if (startCamera) openPage(0) }
    onActiveChanged: { if (!active && page === 4) servoColor.stop_servo() }
    onFolderChanged: {
        if (shortcuts) shortcuts.contentY = 0
        Qt.callLater(revealShortcut)
    }

    function revealShortcut() {
        if (page >= 0 || !showSelection) return
        shortcutGrid.forceLayout()
        var tile = shortcutTiles.itemAt(shortcutSelection)
        if (!tile) return
        shortcuts.cancelFlick()
        if (tile.y < shortcuts.contentY)
            shortcuts.contentY = tile.y
        else if (tile.y + tile.height > shortcuts.contentY + shortcuts.height)
            shortcuts.contentY = Math.max(0, tile.y + tile.height - shortcuts.height)
    }

    function selectShortcut(index) {
        if (folder < 0) homeSelection = index
        else folderSelection = index
    }

    function activateShortcut(index, fromInfrared) {
        var entry = desktopEntries[index]
        if (!entry) return
        outsideTiles = false
        selectShortcut(index)
        if (!fromInfrared && infraredRemote.state.speechEnabled)
            announcements.desktop_focus(entry.title)
        if (entry.apps === undefined) {
            openPage(entry.page, fromInfrared)
        } else {
            folderSelection = 0
            folder = index
        }
    }

    function moveShortcut(key) {
        var index = shortcutSelection
        var cols = shortcutGrid.columns
        var column = index % cols
        var last = desktopEntries.length - 1
        if (key === "←" && column > 0) --index
        else if (key === "→" && column + 1 < cols && index < last) ++index
        else if (key === "↑" && index >= cols) index -= cols
        else if (key === "↓" && index - column + cols <= last) index = Math.min(index + cols, last)
        if (index === shortcutSelection && (key === "↑" || key === "↓")) {
            leaveTiles(shortcutTiles.itemAt(index), key)
            return
        }
        selectShortcut(index)
        revealShortcut()
    }

    function activateMusicTile(index, fromInfrared) {
        musicSelection = index
        var entry = apps[musicPages[index]]
        if (!fromInfrared && infraredRemote.state.speechEnabled)
            announcements.desktop_focus(entry.title)
        openPage(entry.page)
    }

    function leaveTiles(tile, key) {
        if (!tile) return
        outsideTiles = true
        controls.sync()
        controls.current = tile
        controls.navigate(key)
        returnToTile()
    }

    function returnToTile() {
        var item = controls.current
        if (!outsideTiles || controls.scope !== displaySurface || !item || item.remoteTileIndex === undefined) return
        if (page === 3) musicSelection = item.remoteTileIndex
        else { selectShortcut(item.remoteTileIndex); revealShortcut() }
        outsideTiles = false
    }

    function focusedTitle() {
        if (desktopMenu.mode === "tasks") return desktopMenu.focusedTitle()
        if (controls.scope) { controls.sync(); return controls.title }
        if (page < 0) return desktopEntries[shortcutSelection].title
        if (page === 3) return apps[musicPages[musicSelection]].title
        return ""
    }

    function focusedControl() {
        if (desktopMenu.mode === "tasks") return "task/" + desktopMenu.selectedTask
        if (controls.scope) return controls.current
        if (page < 0) return shortcutTiles.itemAt(shortcutSelection)
        if (page === 3) return musicTiles.itemAt(musicSelection)
        return null
    }

    function navigateRemote(key) {
        if (key === "0") {
            outsideTiles = false
            desktopMenu.mode = ""
            musicMenu.visible = false
            volumeBox.visible = false
            lxSearch.visible = false
            homeSelection = 0
            folder = -1
            openPage(-1)
            Qt.callLater(revealShortcut)
        } else if (key === "*") {
            if (desktopMenu.mode !== "tasks") {
                musicMenu.visible = false
                volumeBox.visible = false
                Qt.inputMethod.hide()
                desktopMenu.show("tasks")
            }
        } else if (desktopMenu.mode === "tasks" || (desktopMenu.visible && key === "#")) {
            desktopMenu.navigate(key)
        } else if (key === "#") {
            if (touchKeyboard.visible) Qt.inputMethod.hide()
            else if (volumeBox.visible) volumeBox.visible = false
            else if (musicMenu.visible) musicMenu.visible = false
            else if (lxSearch.visible) lxSearch.visible = false
            else if (!controls.back()) {
                if (outsideTiles) outsideTiles = false
                else goBack()
            }
        } else if (controls.scope) {
            if (touchKeyboard.visible && touchKeyboard.item) touchKeyboard.item.remoteTyping = true
            controls.navigate(key)
            returnToTile()
        } else if (page < 0) {
            if (key === "OK") activateShortcut(shortcutSelection, true)
            else moveShortcut(key)
        } else if (page === 3) {
            if (key === "←") musicSelection = 0
            else if (key === "→") musicSelection = 1
            else if (key === "OK") activateMusicTile(musicSelection, true)
            else leaveTiles(musicTiles.itemAt(musicSelection), key)
        }
    }

    ControlNavigator {
        id: controls
        objectName: "remoteControls"
        surface: window.displaySurface
        page: window.page
        enabled: window.showSelection
        highlight: window.selectionColor
        scope: desktopMenu.mode === "tasks" ? null : desktopMenu.visible ? desktopMenu
               : touchKeyboard.visible ? touchKeyboard : volumeBox.visible ? volumeBox : musicMenu.visible ? musicMenu
               : lxSearch.visible ? lxSearch : voiceSheet.visible ? voiceSheet
               : window.outsideTiles || (window.page >= 0 && window.page !== 3) ? surface : null
    }

    Connections {
        target: infraredRemote
        function onNavigationReleased(cancelled) { controls.release(cancelled) }
        function onNavigationRequested(key) {
            var previous = window.focusedTitle()
            var previousControl = window.focusedControl()
            var openingTasks = key === "*" && desktopMenu.mode !== "tasks"
            window.navigateRemote(key)
            if (!infraredRemote.state.speechEnabled) return
            var current = window.focusedTitle()
            if (openingTasks) announcements.desktop_focus(desktopMenu.tasksTitle, true)
            else if (current && (current !== previous || window.focusedControl() !== previousControl))
                announcements.desktop_focus(current, key !== "OK" && key !== "#")
        }
    }

    Rectangle {
        id: cardNotice
        z: 120
        anchors { top: parent.top; topMargin: 82; horizontalCenter: parent.horizontalCenter }
        width: Math.min(parent.width - 36, noticeText.implicitWidth + 40)
        height: 48; radius: 8; color: "#225253"; visible: false
        Text { id: noticeText; anchors.centerIn: parent; width: Math.min(implicitWidth, parent.width - 28)
            elide: Text.ElideRight; color: "white"; font.family: window.menuFont
            font.pixelSize: 19; textFormat: Text.PlainText }
        MouseArea { anchors.fill: parent; onClicked: { cardNotice.visible=false; window.openPage(15) } }
        Timer { id: noticeTimer; interval: 4500; onTriggered: cardNotice.visible=false }
        Connections { target: nfcReader
            function onNotification(message) {
                if (window.page === 15 || message.indexOf("发现新卡 ") === 0 ||
                    message.endsWith("签到成功") || message.endsWith("今天已签到")) return
                noticeText.text = message
                cardNotice.visible = true
                noticeTimer.restart()
            }
        }
    }

    Rectangle {
        id: recognitionNotice
        objectName: "recognitionNotice"
        anchors.centerIn: parent
        z: 1000
        visible: false
        width: Math.min(parent.width - 32, Math.max(260, recognitionDetail.implicitWidth + 96))
        height: 98
        radius: 18
        color: "#113d37"
        border.color: "#69e1af"
        Row {
            anchors.centerIn: parent
            spacing: 16
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 48; height: 48; radius: 24; color: "#68e1ab"
                Canvas {
                    anchors.fill: parent
                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.beginPath(); ctx.moveTo(12, 25); ctx.lineTo(21, 33); ctx.lineTo(37, 15)
                        ctx.lineWidth = 5; ctx.lineCap = "round"; ctx.lineJoin = "round"
                        ctx.strokeStyle = "#123d32"; ctx.stroke()
                    }
                }
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                Text { id: recognitionTitle; color: "white"; font.family: window.menuFont; font.pixelSize: 25; font.bold: true }
                Text { id: recognitionDetail; width: Math.min(implicitWidth, recognitionNotice.width - 90)
                    elide: Text.ElideRight; textFormat: Text.PlainText; color: "#cdf4e4"; font.family: window.menuFont; font.pixelSize: 17 }
            }
        }
        Timer { id: recognitionTimer; interval: 1000; onTriggered: recognitionNotice.visible = false }
        Connections { target: announcements
            function onSuccessNotice(title, detail) {
                recognitionTitle.text = title
                recognitionDetail.text = detail
                recognitionNotice.visible = true
                recognitionTimer.restart()
            }
        }
    }

    function openPage(index, fromInfrared) {
        if ((index === 20 || index === 23) && remoteDesktop.webPointer)
            return
        outsideTiles = false
        var leavingCamera = page === 0 && index !== 0
        if (page === 4 && index !== 4)
            servoColor.stop_servo()
        if (page === 7 && index !== 7 && servoColor.state.ledOn)
            servoColor.set_led(false)
        if (index === 23) {
            // Only a tap on the board itself enables a new administrator session.
            voiceInBackground = true
            if (!fromInfrared) boardAdmin.set_session_enabled(true)
        }
        if (index === 3 && page !== 24 && page !== 26) musicSelection = 0
        if (index === 24 && page !== 24) musicFromMenu = page === 3
        voiceExpanded = false
        if (index === 18 || index === 24 || index === 27)
            musicPlayer.stop()
        Qt.inputMethod.hide()
        if (index === 24) lx.start("music")
        page = index
        console.log("Launcher page", page)
        if (leavingCamera) {
            preview.stop()
            visionPipeline.stop()
        }
        if (page === 0) {
            var cw = preview.width > 0 ? preview.width : 1024
            var ch = preview.height > 0 ? preview.height : 528
            var sc = Math.min(cw / 640, ch / 480)
            var dw = 640 * sc, dh = 480 * sc
            var pt = preview.mapToItem(null, (cw - dw) / 2, (ch - dh) / 2)
            var ux = screenSettings.panelInverted ? (1.0 - pt.x / window.width) : (pt.x / window.width)
            var uy = screenSettings.panelInverted ? (1.0 - pt.y / window.height) : (pt.y / window.height)
            visionPipeline.startMode("camera", false, ux, uy, dw / window.width, dh / window.height)
            preview.start()
        }
    }

    function goBack() {
        if (voiceExpanded) {
            voiceExpanded = false
            Qt.inputMethod.hide()
            return
        }
        if (page === 26 || (page === 24 && musicFromMenu)) {
            openPage(3)
        } else if (page === 24) {
            folder = -1
            openPage(-1)
        } else if (page >= 0)
            openPage(-1)
        else
            folder = -1
    }

    Rectangle {
        id: topBar
        readonly property bool remoteToolbar: true

        Column {
            anchors { right: stopAnnouncement.left; left: pageTitle.right; margins: 12; verticalCenter: parent.verticalCenter }
            spacing: 3
            Repeater {
                model: networkStatus.lines
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignRight
                    text: modelData
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: "#afd5e6"
                    font.family: window.menuFont
                    font.pixelSize: 15
                }
            }
        }
        PanelButton {
            id: stopAnnouncement
            objectName: "stopAnnouncement"
            anchors { right: systemButtons.left; verticalCenter: parent.verticalCenter }
            visible: announcements.active
            width: visible ? 108 : 0; height: 46
            color: "#844442"; label: "停止播报"
            onTapped: announcements.stop()
        }
        Row {
            id: systemButtons
            anchors { right: musicTray.left; verticalCenter: parent.verticalCenter }
            Repeater {
                model: ["voice", "tasks", "power"]
                Rectangle {
                    width: 44; height: 44; radius: 8
                    objectName: modelData === "voice" ? "voiceStatusButton" : ""
                    Accessible.name: modelData === "voice" ? "Codex 管理员语音" : modelData
                    color: modelData === "voice" && window.voiceActive ? "#275b57" : desktopMenu.mode === modelData ? "#345668" : "transparent"
                    Canvas {
                        anchors.centerIn: parent; width: 24; height: 24
                        onPaint: {
                            var c = getContext("2d"); c.clearRect(0,0,24,24)
                            c.strokeStyle = "#ecf6fb"; c.lineWidth = 2; c.lineCap = "round"
                            c.beginPath()
                            if (modelData === "voice") {
                                c.arc(12,6,3,Math.PI,0); c.lineTo(15,11)
                                c.arc(12,11,3,0,Math.PI); c.closePath(); c.fillStyle="#e1f4ef"; c.fill()
                                c.beginPath(); c.arc(12,11,7,0,Math.PI)
                                c.moveTo(12,18); c.lineTo(12,22); c.moveTo(8,22); c.lineTo(16,22)
                            } else if (modelData === "power") {
                                c.arc(12,13,8, -1.02, Math.PI+1.02)
                                c.moveTo(12,2); c.lineTo(12,12)
                            } else {
                                c.strokeRect(2,4,20,15); c.moveTo(5,13); c.lineTo(9,13)
                                c.lineTo(11,9); c.lineTo(14,15); c.lineTo(16,12); c.lineTo(19,12)
                            }
                            c.stroke()
                        }
                    }
                    RemoteHit { remoteLabel: modelData === "voice" ? "" : modelData === "tasks" ? "任务管理器" : "电源"; anchors.fill: parent; onClicked: {
                        volumeBox.visible = false; musicMenu.visible = false
                        if (modelData === "voice") window.toggleVoicePanel()
                        else desktopMenu.show(modelData)
                    } }
                }
            }
        }
        Rectangle {
            id: musicTray
            anchors { right: volumeButton.left; verticalCenter: parent.verticalCenter }
            visible: lx.running
            width: visible ? 44 : 0; height: 44; radius: 8
            color: musicMenu.visible ? "#345668" : "transparent"
            Text { anchors.centerIn: parent; text: "♫"; font.pixelSize: 27; color: "#d7eaff" }
            RemoteHit { remoteLabel: "音乐控制"; anchors.fill: parent; onClicked: { volumeBox.visible=false; musicMenu.visible=!musicMenu.visible } }
        }
        Rectangle {
            id: volumeButton
            anchors { right: clockBadge.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
            width: 44; height: 44; radius: 8; color: volumeBox.visible ? "#345668" : "transparent"
            Canvas {
                anchors.centerIn: parent; width: 24; height: 24
                property bool muted: audioOutput.volume === 0
                onMutedChanged: requestPaint()
                onPaint: {
                    var c = getContext("2d"); c.clearRect(0,0,24,24)
                    c.fillStyle = c.strokeStyle = "#ecf6fb"; c.lineWidth = 2
                    c.beginPath(); c.moveTo(2,9); c.lineTo(6,9); c.lineTo(12,4)
                    c.lineTo(12,20); c.lineTo(6,15); c.lineTo(2,15); c.closePath(); c.fill()
                    if (muted) {
                        c.beginPath(); c.moveTo(16,9); c.lineTo(22,15); c.moveTo(22,9); c.lineTo(16,15); c.stroke()
                    } else {
                        for (var r=6;r<=10;r+=4) {
                            c.beginPath(); c.arc(11,12,r,-0.85,0.85); c.stroke()
                        }
                    }
                }
            }
            RemoteHit { remoteLabel: "音量"; anchors.fill: parent; onClicked: { musicMenu.visible=false; volumeBox.visible = !volumeBox.visible } }
        }
        Item {
            id: clockBadge
            anchors { right: parent.right; rightMargin: 23; verticalCenter: parent.verticalCenter }
            width: Math.max(112, clockLabel.implicitWidth)
            height: 66
            Text {
                id: clockLabel
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                text: weatherPanel.clock
                color: "#d9ebf5"
                font.family: window.menuFont
                font.pixelSize: 22
            }
            RemoteHit { remoteLabel: "天气"; anchors.fill: parent; onClicked: window.openPage(19) }
        }
        z: 145
        width: parent.width
        height: 76
        color: "#182532"

        Rectangle {
            objectName: "launcherBack"
            visible: !window.atDesktop
            x: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 132
            height: 68
            radius: 9
            color: back.pressed ? "#3b5367" : "#293e51"
            Text {
                anchors.centerIn: parent
                text: window.page === 26 || (window.page === 24 && window.musicFromMenu) ? "‹  返回音乐" :
                      window.page >= 0 && window.page !== 24 && window.folder >= 0 ? "‹  返回分类" : "‹  首页"
                color: "white"
                font.family: window.menuFont
                font.pixelSize: 20
            }
            RemoteHit { remoteLabel: "返回"; id: back; anchors.fill: parent; onClicked: window.goBack() }
            MultiPointTouchArea {
                anchors.fill: parent
                mouseEnabled: false
                maximumTouchPoints: 1
                onPressed: window.goBack()
            }
        }

        Text {
            id: pageTitle
            anchors.verticalCenter: parent.verticalCenter
            x: window.atDesktop ? 32 : 156
            text: window.page >= 0 ? window.apps[window.page].title :
                  (window.folder >= 0 ? window.folders[window.folder].title : "郑智乾的RK3568 BSP开发")
            font.family: window.atDesktop && titleFont.status === FontLoader.Ready ? titleFont.name : window.menuFont
            color: "#f0f6fb"
            font.pixelSize: 27
            font.bold: true
        }
    }

    DesktopMenu {
        id: desktopMenu
        objectName: "desktopMenu"
        anchors.fill: parent
        z: 140
        topInset: topBar.height
        currentPage: window.page
        apps: window.apps
        typeface: window.menuFont
        showSelection: window.showSelection
        selectionColor: window.selectionColor
        onClosePage: function(index) {
            if (index === 23) window.endBackgroundVoice()
            else if (window.page === index) window.goBack()
        }
    }

    Rectangle {
        id: musicMenu
        anchors { right: parent.right; top: topBar.bottom; margins: 8 }
        visible: false; z: 100; width: 418; height: 74; radius: 10; color: "#243e50"
        MouseArea { anchors.fill: parent }
        Row {
            anchors.centerIn: parent; spacing: 8
            PanelButton { width: 92; label: "上一首"; onTapped: lx.eventInput("key", "ctrl+Left") }
            PanelButton { width: 92; label: "下一首"; onTapped: lx.eventInput("key", "ctrl+Right") }
            PanelButton { width: 104; label: "打开落雪"; onTapped: { window.openPage(24); musicMenu.visible=false } }
            PanelButton { width: 82; label: "退出"; onTapped: {
                musicMenu.visible=false
                if (window.page === 24) window.goBack()
                lx.stop()
            } }
        }
        Connections { target: lx; function onChanged() { if (!lx.running) musicMenu.visible=false } }
    }
    Rectangle {
        id: volumeBox
        anchors { right: parent.right; top: topBar.bottom; margins: 8 }
        width: 350; height: 175; radius: 10; z: 100; visible: false; color: "#243e50"
        MouseArea { anchors.fill: parent }
        Text { x: 16; y: 12; color: "white"; font.pixelSize: 19; font.family: window.menuFont
            text: "当前输出：" + audioOutput.output + "   " + audioOutput.volume + "%" }
        Row {
            x: 12; y: 46; spacing: 7
            Repeater {
                model: [{key:"speaker", name:"板载扬声器"}, {key:"headphones", name:"耳机"}, {key:"bluetooth", name:"蓝牙"}]
                PanelButton { width: modelData.key === "speaker" ? 130 : 90
                    label: (audioOutput.selected === modelData.key ? "✓ " : "") + modelData.name
                    onTapped: audioOutput.select(modelData.key) }
            }
        }
        Row {
            x: 12; y: 108; spacing: 7
            PanelButton { width: 63; label: "−"; onTapped: audioOutput.setVolume(audioOutput.volume-5) }
            PanelButton { width: 63; label: "+"; onTapped: audioOutput.setVolume(audioOutput.volume+5) }
            PanelButton { width: 88; label: audioOutput.volume ? "静音" : "恢复"; onTapped: audioOutput.mute() }
            PanelButton { width: 85; label: "完成"; onTapped: volumeBox.visible=false }
        }
    }
    Image {
        anchors { top: topBar.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
        visible: window.page < 0
        source: wallpapers.desktop
        fillMode: Image.PreserveAspectCrop
        cache: false
    }
    Column {
        id: timePage
        visible: window.page === 37
        anchors.centerIn: parent
        width: parent.width - 100; spacing: 18
        Text { text: "北京时间   UTC+08:00"; color: "#92d3c1"; font.pixelSize: 22 }
        Text { id: localDate; color: "white"; font.pixelSize: 34 }
        onVisibleChanged: if (visible) localDate.text = networkTime.current()
        Timer { interval: 500; running: timePage.visible; repeat: true; onTriggered: localDate.text = networkTime.current() }
        Text { text: networkTime.status; width: parent.width; wrapMode: Text.WrapAnywhere; color: "#bdd1df"; font.pixelSize: 17 }
        Text { text: "开机自动联网校时。离线启动从硬件时钟读取时间，断电走时需连接 RTC 电池。"; color: "#a9becb"; font.pixelSize: 16 }
        PanelButton { width: 170; label: "立即联网校时"; enabled: !networkTime.busy; onTapped: networkTime.sync() }
    }

    Column {
        visible: window.page === 33
        onVisibleChanged: if (visible) otaPanel.refresh()
        Timer { interval: 1500; running: parent.visible; repeat: true; onTriggered: otaPanel.refresh() }
        anchors.centerIn: parent
        width: parent.width - 100
        spacing: 22
        Text { text: "Qt 桌面应用版本  " + otaPanel.version; font.pixelSize: 28; color: "white"; font.family: window.menuFont }
        Text { text: otaPanel.status; width: parent.width; wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText; color: "#a9c5d8"; font.pixelSize: 19; font.family: window.menuFont }
        Text { text: "安装或恢复后，桌面和正在使用的应用将重新启动。"; color: "#a9c5d8"; font.family: window.menuFont }
        Row {
            spacing: 12
            PanelButton { width: 145; label: "检查更新"; enabled: !otaPanel.busy; onTapped: otaPanel.request("check") }
            PanelButton { width: 145; visible: otaPanel.available > 0; label: "安装并重启桌面"; enabled: !otaPanel.busy; onTapped: otaPanel.request("install") }
            PanelButton { width: 145; visible: otaPanel.rollbackAvailable; label: "恢复上一版"; enabled: !otaPanel.busy; onTapped: otaPanel.request("rollback") }
        }
    }
    Column {
        id: wallpaperMenu
        visible: window.page === 25
        anchors.centerIn: parent
        anchors.verticalCenterOffset: 42
        spacing: 18
        property bool boot: false
        Row {
            spacing: 10
            PanelButton { width: 140; label: "桌面壁纸"; onTapped: parent.parent.boot = false }
            PanelButton { width: 140; label: "开机壁纸"; onTapped: parent.parent.boot = true }
        }
        Text { text: parent.boot ? "选择开机画面" : "选择桌面背景"; color: "white"; font.family: window.menuFont; font.pixelSize: 22 }
        GridView {
            width: Math.min(664,window.width-64)
            height: Math.min(236,contentHeight)
            cellWidth: 166; cellHeight: 93
            clip: true
                model: wallpaperMenu.visible ? wallpapers.gallery : []
                delegate: Rectangle {
                    width: 158; height: 85; clip: true
                    Image { anchors.fill: parent; source: modelData.url; sourceSize.width: 220; fillMode: Image.PreserveAspectCrop }
                    Rectangle {
                        anchors { bottom: parent.bottom; left: parent.left; right: parent.right }
                        height: 22; color: "#aa122435"
                        Text { anchors.centerIn: parent; color: "white"; text: modelData.name; font.family: window.menuFont }
                    }
                    RemoteHit { remoteLabel: modelData.name; anchors.fill: parent; onClicked: wallpapers.apply(wallpaperMenu.boot, modelData.name) }
                }
        }
        Row {
            spacing: 10
            Repeater {
                model: ["选择图片","默认"]
                PanelButton { width: 140; label: modelData; onTapped: wallpapers.apply(parent.parent.boot,modelData) }
            }
        }
        Text { text: wallpapers.status; color: "#a9c5d8"; font.family: window.menuFont }
    }
    Timer {
        interval: 30000
        triggeredOnStart: true
        repeat: true
        running: window.atDesktop
        onTriggered: environmentWatch.refresh()
    }

    PanelButton {
        id: rotatePanel
        objectName: "rotatePanel"
        visible: window.atDesktop
        z: 3
        anchors { left: parent.left; bottom: parent.bottom; margins: 12 }
        width: 146; height: 44
        label: window.inverted ? "恢复原方向" : "旋转 180°"
        onTapped: screenSettings.flipPanel()
    }

    PanelButton {
        z: 2
        anchors { left: rotatePanel.right; bottom: parent.bottom; margins: 12 }
        visible: window.atDesktop && (environmentWatch.state.active > 0 || environmentWatch.state.status === "记录器未更新" || environmentWatch.state.status === "记录库暂不可用")
        width: 226; height: 44
        label: environmentWatch.state.active ? "环境值守 · " + environmentWatch.state.active + " 项异常" : "环境值守 · 请检查采集"
        onTapped: { window.folder = 1; window.openPage(32) }
    }

    Flickable {
        id: shortcuts
        objectName: "desktopShortcuts"
        visible: window.page < 0
        anchors { top: topBar.bottom; bottom: parent.bottom; left: parent.left; right: parent.right; margins: 30 }
        contentHeight: shortcutGrid.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        onVisibleChanged: { if (visible) Qt.callLater(window.revealShortcut) }

        Grid {
            id: shortcutGrid
            columns: Math.max(1, Math.floor((shortcuts.width + spacing) / (168 + spacing)))
            spacing: 16
            onColumnsChanged: Qt.callLater(window.revealShortcut)

            Repeater {
                id: shortcutTiles
                model: window.desktopEntries
                delegate: Rectangle {
                    objectName: modelData.apps === undefined ? "homeTile" + modelData.page : "desktopGroup" + index
                    width: 168
                    height: 126
                    radius: 13
                    readonly property int remoteTileIndex: index
                    readonly property string remoteLabel: modelData.title
                    function remoteActivate() { window.activateShortcut(index, true) }
                    readonly property bool selected: window.showSelection && !controls.scope && !desktopMenu.visible && index === window.shortcutSelection
                    color: tileTouch.pressed || selected ? "#304c61" : "#1c2d3b"
                    border.width: selected ? 4 : 1
                    border.color: selected ? window.selectionColor : "#31485a"

                    Canvas {
                        id: icon
                        width: 49
                        height: 49
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 12
                        onPaint: {
                            var ctx = getContext("2d")
                            ctx.clearRect(0, 0, width, height)
                            ctx.save()
                            ctx.scale(width / 76, height / 76)
                            ctx.strokeStyle = modelData.accent
                            ctx.lineWidth = 4
                            if (modelData.apps !== undefined) {
                                ctx.beginPath()
                                ctx.moveTo(8, 22); ctx.lineTo(8, 60); ctx.lineTo(68, 60)
                                ctx.lineTo(68, 27); ctx.lineTo(37, 27); ctx.lineTo(30, 17)
                                ctx.lineTo(8, 17); ctx.closePath()
                                ctx.stroke()
                            } else if (modelData.page === 39) {
                                ctx.strokeRect(10, 18, 28, 40)
                                ctx.beginPath()
                                ctx.arc(24, 38, 8, 0, 2 * Math.PI)
                                ctx.moveTo(38, 28); ctx.lineTo(50, 28); ctx.lineTo(50, 22); ctx.lineTo(66, 22)
                                ctx.moveTo(38, 38); ctx.lineTo(66, 38)
                                ctx.moveTo(38, 48); ctx.lineTo(50, 48); ctx.lineTo(50, 54); ctx.lineTo(66, 54)
                                ctx.stroke()
                            } else if (modelData.page === 38) {
                                ctx.strokeRect(24, 16, 28, 46)
                                for (var row = 0; row < 3; row++) {
                                    for (var col = 0; col < 3; col++)
                                        ctx.fillRect(29 + col * 7, 24 + row * 7, 4, 4)
                                }
                                ctx.beginPath()
                                ctx.arc(38, 50, 4, 0, 2 * Math.PI)
                                ctx.stroke()
                            } else if (modelData.page === 34) {
                                ctx.strokeRect(5,26,66,24); ctx.beginPath(); ctx.arc(38,38,8,0,2*Math.PI); ctx.stroke()
                            } else if (modelData.page === 35) {
                                ctx.strokeRect(15,27,46,22); ctx.beginPath()
                                ctx.moveTo(4,38); ctx.lineTo(15,38); ctx.moveTo(61,38); ctx.lineTo(72,38)
                                for (var k=25;k<57;k+=10) { ctx.moveTo(k,27); ctx.lineTo(k,49) }
                                ctx.stroke()
                            } else if (modelData.page === 36) {
                                ctx.beginPath(); ctx.arc(38,43,23,0,2*Math.PI); ctx.moveTo(38,43); ctx.lineTo(48,30)
                                ctx.moveTo(38,20); ctx.lineTo(38,10); ctx.moveTo(29,10); ctx.lineTo(47,10); ctx.stroke()
                            } else if (modelData.page === 33) {
                                ctx.beginPath(); ctx.moveTo(38,8); ctx.lineTo(38,46)
                                ctx.moveTo(24,32); ctx.lineTo(38,46); ctx.lineTo(52,32)
                                ctx.moveTo(10,47); ctx.lineTo(10,60); ctx.lineTo(66,60); ctx.lineTo(66,47); ctx.stroke()
                            } else if (modelData.page === 32) {
                                ctx.strokeRect(14,10,48,57); ctx.beginPath(); ctx.moveTo(21,43)
                                ctx.lineTo(30,43); ctx.lineTo(36,28); ctx.lineTo(43,50); ctx.lineTo(52,36); ctx.stroke()
                            } else if (modelData.page === 31) {
                                ctx.strokeRect(6,14,64,46); ctx.beginPath(); ctx.moveTo(11,40)
                                ctx.lineTo(24,40); ctx.lineTo(31,27); ctx.lineTo(40,49)
                                ctx.lineTo(47,36); ctx.lineTo(65,36); ctx.stroke()
                            } else if (modelData.page === 30) {
                                ctx.strokeRect(10,15,56,46)
                                ctx.beginPath();ctx.moveTo(10,44);ctx.lineTo(66,44);ctx.moveTo(19,52);ctx.lineTo(27,52);ctx.stroke()
                            } else if (modelData.page === 28) {
                                ctx.strokeRect(8,12,60,49)
                                ctx.beginPath();ctx.moveTo(10,55);ctx.lineTo(29,35);ctx.lineTo(42,49);ctx.lineTo(51,40);ctx.lineTo(66,54);ctx.stroke()
                                ctx.beginPath();ctx.arc(52,26,5,0,2*Math.PI);ctx.stroke()
                            } else if (modelData.page === 0) {
                                ctx.strokeRect(7, 23, 62, 42)
                                ctx.strokeRect(25, 14, 25, 9)
                                ctx.beginPath()
                                ctx.arc(38, 43, 12, 0, 2 * Math.PI)
                                ctx.stroke()
                            } else if (modelData.page === 20) {
                                ctx.strokeRect(10, 16, 56, 44)
                                ctx.beginPath()
                                ctx.moveTo(20, 27)
                                ctx.lineTo(31, 37)
                                ctx.lineTo(20, 47)
                                ctx.moveTo(36, 46)
                                ctx.lineTo(53, 46)
                                ctx.stroke()
                            } else if (modelData.page === 18 || modelData.page === 27 || modelData.page === 29) {
                                ctx.strokeRect(12, 24, 52, 30)
                                ctx.beginPath()
                                ctx.moveTo(19, 39)
                                ctx.lineTo(33, 39)
                                ctx.moveTo(26, 32)
                                ctx.lineTo(26, 46)
                                ctx.stroke()
                                ctx.fillStyle = modelData.accent
                                ctx.fillRect(43, 40, 5, 5)
                                ctx.fillRect(53, 32, 5, 5)
                            } else if (modelData.page === 1) {
                                ctx.strokeRect(17, 17, 42, 42)
                                ctx.strokeRect(28, 28, 20, 20)
                                for (var n = 27; n < 51; n += 11) {
                                    ctx.beginPath()
                                    ctx.moveTo(n, 7); ctx.lineTo(n, 17)
                                    ctx.moveTo(n, 59); ctx.lineTo(n, 69)
                                    ctx.moveTo(7, n); ctx.lineTo(17, n)
                                    ctx.moveTo(59, n); ctx.lineTo(69, n)
                                    ctx.stroke()
                                }
                            } else if (modelData.page === 3) {
                                ctx.beginPath()
                                ctx.moveTo(32, 53); ctx.lineTo(32, 22)
                                ctx.lineTo(61, 15); ctx.lineTo(61, 46)
                                ctx.stroke()
                                ctx.beginPath()
                                ctx.arc(23, 55, 8, 0, 2 * Math.PI)
                                ctx.stroke()
                                ctx.beginPath()
                                ctx.arc(52, 48, 8, 0, 2 * Math.PI)
                                ctx.stroke()
                            } else if (modelData.page === 4) {
                                ctx.strokeRect(12, 28, 52, 36)
                                ctx.strokeRect(32, 17, 12, 11)
                                ctx.beginPath()
                                ctx.moveTo(20, 17); ctx.lineTo(56, 17)
                                ctx.moveTo(3, 46); ctx.lineTo(12, 46)
                                ctx.moveTo(64, 46); ctx.lineTo(73, 46)
                                ctx.stroke()
                            } else if (modelData.page === 7) {
                                ctx.beginPath()
                                ctx.moveTo(42, 30)
                                ctx.arc(27, 30, 15, 0, 2 * Math.PI)
                                ctx.moveTo(64, 30)
                                ctx.arc(49, 30, 15, 0, 2 * Math.PI)
                                ctx.moveTo(53, 49)
                                ctx.arc(38, 49, 15, 0, 2 * Math.PI)
                                ctx.stroke()
                            } else if (modelData.page === 8) {
                                ctx.beginPath()
                                ctx.moveTo(27, 49); ctx.lineTo(27, 17)
                                ctx.arc(34, 17, 7, Math.PI, 2 * Math.PI)
                                ctx.lineTo(41, 49)
                                ctx.arc(34, 59, 12, -0.95, Math.PI + 0.95)
                                ctx.closePath()
                                ctx.moveTo(48, 24); ctx.lineTo(59, 24)
                                ctx.moveTo(48, 35); ctx.lineTo(55, 35)
                                ctx.stroke()
                            } else if (modelData.page === 5) {
                                ctx.strokeRect(15, 17, 46, 42)
                                ctx.beginPath()
                                ctx.arc(38, 38, 10, 0, 2 * Math.PI)
                                ctx.moveTo(38, 9); ctx.lineTo(38, 27)
                                ctx.moveTo(38, 49); ctx.lineTo(38, 67)
                                ctx.moveTo(7, 38); ctx.lineTo(26, 38)
                                ctx.moveTo(50, 38); ctx.lineTo(69, 38)
                                ctx.stroke()
                            } else if (modelData.page === 11) {
                                for (var arc = 12; arc <= 26; arc += 7) {
                                    ctx.beginPath()
                                    ctx.arc(38, 37, arc, Math.PI, 2 * Math.PI)
                                    ctx.lineTo(38 + arc, 53)
                                    ctx.stroke()
                                }
                                ctx.beginPath()
                                ctx.moveTo(38, 37); ctx.lineTo(38, 64)
                                ctx.stroke()
                            } else if (modelData.page === 12) {
                                ctx.beginPath()
                                ctx.moveTo(38, 65)
                                ctx.bezierCurveTo(8, 43, 12, 13, 38, 13)
                                ctx.bezierCurveTo(64, 13, 68, 43, 38, 65)
                                ctx.stroke()
                                ctx.beginPath()
                                ctx.arc(38, 33, 7, 0, 2 * Math.PI)
                                ctx.stroke()
                            } else if (modelData.page === 17) {
                                for (var light = 17; light <= 59; light += 21) {
                                    ctx.beginPath()
                                    ctx.arc(light, 38, 8, 0, 2 * Math.PI)
                                    ctx.stroke()
                                }
                            } else if (modelData.page === 23) {
                                ctx.strokeRect(12, 15, 52, 36)
                                ctx.beginPath()
                                ctx.moveTo(26, 51); ctx.lineTo(26, 63); ctx.lineTo(40, 51)
                                ctx.moveTo(23, 33); ctx.lineTo(33, 33)
                                ctx.moveTo(43, 33); ctx.lineTo(53, 33)
                                ctx.stroke()
                            } else if (modelData.page === 21) {
                                ctx.strokeRect(12, 12, 52, 52)
                                ctx.beginPath()
                                ctx.moveTo(26, 51); ctx.lineTo(26, 24)
                                ctx.moveTo(26, 51); ctx.lineTo(54, 51)
                                ctx.moveTo(26, 51); ctx.lineTo(48, 29)
                                ctx.stroke()
                            } else if (modelData.page === 22) {
                                ctx.strokeRect(13, 27, 50, 28)
                                ctx.strokeRect(24, 12, 28, 15)
                                ctx.strokeRect(23, 44, 30, 21)
                                ctx.beginPath()
                                ctx.moveTo(30, 55); ctx.lineTo(46, 55)
                                ctx.stroke()
                            } else if (modelData.page === 16) {
                                ctx.beginPath()
                                ctx.moveTo(10, 28); ctx.lineTo(24, 28); ctx.lineTo(40, 16)
                                ctx.lineTo(40, 60); ctx.lineTo(24, 48); ctx.lineTo(10, 48)
                                ctx.closePath()
                                ctx.stroke()
                                ctx.beginPath()
                                ctx.arc(39, 38, 21, -0.75, 0.75)
                                ctx.stroke()
                            } else if (modelData.page === 15) {
                                ctx.strokeRect(10, 20, 43, 36)
                                ctx.strokeRect(17, 29, 12, 10)
                                ctx.beginPath()
                                ctx.arc(41, 39, 17, -0.85, 0.85)
                                ctx.stroke()
                                ctx.beginPath()
                                ctx.arc(41, 39, 27, -0.85, 0.85)
                                ctx.stroke()
                            } else if (modelData.page === 14) {
                                ctx.beginPath()
                                ctx.arc(23, 38, 10, 0, 2 * Math.PI)
                                ctx.moveTo(53, 38)
                                ctx.arc(43, 38, 10, 0, 2 * Math.PI)
                                ctx.stroke()
                                ctx.beginPath()
                                ctx.arc(44, 38, 24, -0.62, 0.62)
                                ctx.stroke()
                            } else if (modelData.page === 13) {
                                ctx.beginPath()
                                ctx.moveTo(6, 54); ctx.lineTo(21, 54); ctx.lineTo(21, 23)
                                ctx.lineTo(52, 23); ctx.lineTo(52, 54); ctx.lineTo(70, 54)
                                ctx.stroke()
                            } else if (modelData.page === 10) {
                                ctx.strokeRect(8, 12, 60, 43)
                                ctx.beginPath()
                                ctx.moveTo(38, 55); ctx.lineTo(38, 64)
                                ctx.moveTo(24, 64); ctx.lineTo(52, 64)
                                ctx.moveTo(27, 34); ctx.lineTo(49, 34)
                                ctx.lineTo(43, 28)
                                ctx.moveTo(49, 34); ctx.lineTo(43, 40)
                                ctx.stroke()
                            } else if (modelData.page === 9) {
                                ctx.beginPath()
                                ctx.moveTo(38, 8); ctx.lineTo(38, 68)
                                ctx.lineTo(54, 54); ctx.lineTo(21, 22)
                                ctx.moveTo(21, 54); ctx.lineTo(54, 22); ctx.lineTo(38, 8)
                                ctx.stroke()
                            } else if (modelData.page === 6) {
                                ctx.beginPath()
                                for (var ring = 14; ring <= 42; ring += 14) {
                                    ctx.moveTo(38 - ring * Math.SQRT1_2, 61 - ring * Math.SQRT1_2)
                                    ctx.arc(38, 61, ring, 1.25 * Math.PI, 1.75 * Math.PI)
                                }
                                ctx.stroke()
                                ctx.fillStyle = modelData.accent
                                ctx.beginPath()
                                ctx.arc(38, 61, 3, 0, 2 * Math.PI)
                                ctx.fill()
                            } else {
                                ctx.beginPath()
                                ctx.arc(38, 38, 14, 0, 2 * Math.PI)
                                ctx.stroke()
                                for (var spoke = 0; spoke < 8; spoke++) {
                                    var a = Math.PI * spoke / 4
                                    ctx.beginPath()
                                    ctx.moveTo(38 + 23 * Math.cos(a), 38 + 23 * Math.sin(a))
                                    ctx.lineTo(38 + 31 * Math.cos(a), 38 + 31 * Math.sin(a))
                                    ctx.stroke()
                                }
                            }
                            ctx.restore()
                        }
                    }

                    Text {
                        id: shortcutTitle
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.top: icon.bottom
                        anchors.topMargin: 7
                        text: modelData.title
                        color: "#f0f6fb"
                        font.family: window.menuFont
                        font.pixelSize: 18
                        font.bold: true
                    }
                    Text {
                        visible: modelData.summary !== undefined
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.top: shortcutTitle.bottom
                        anchors.topMargin: 6
                        text: modelData.summary || ""
                        color: "#aeccdf"
                        font.family: window.menuFont
                        font.pixelSize: 13
                    }
                    MouseArea {
                        id: tileTouch
                        anchors.fill: parent
                        onClicked: window.activateShortcut(index, false)
                    }
                }
            }
        }
    }

    Loader {
        active: window.page === 39
        source: "VisionPipelinePanel.qml"
        onLoaded: item.typeface = window.menuFont
        anchors { top: topBar.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
    }
    Loader {
        active: window.page === 38
        source: "InfraredPanel.qml"
        anchors { top: topBar.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
    }
    Loader {
        active: window.page === 32
        source: "WatchPanel.qml"
        onLoaded: item.typeface = window.menuFont
        anchors { top: topBar.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
    }

    Loader {
        active: window.page === 31
        source: "SensorOverview.qml"
        onLoaded: item.typeface = window.menuFont
        anchors { top: topBar.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
    }

    WifiPanel {
        anchors { top: topBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: window.keyboardInset }
        visible: window.page === 6
        controller: wifiSettings
        hotspot: hotspotSettings
        typeface: window.menuFont
    }

    BluetoothPanel {
        anchors { top: topBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: window.keyboardInset }
        visible: window.page === 9
        controller: bluetoothSettings
        typeface: window.menuFont
    }

    RemotePanel {
        id: remotePanel
        anchors { top: topBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        visible: window.page === 10
        controller: remoteDesktop
        typeface: window.menuFont
    }

    component WorkbenchLoader: Loader {
        required property int pageNumber
        visible: window.page === pageNumber
        anchors { top: topBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        active: false
        onVisibleChanged: if (visible) active = true
        Component.onCompleted: if (visible) active = true
    }

    WorkbenchLoader {
        pageNumber: 34
        sourceComponent: WorkbenchPage {
            id: alignment
            kind: "align"; primary: "安装验收"; secondary: "实时水平仪"
            AlignmentCheck { anchors.fill: parent; visible: alignment.tab === 0 }
            BenchLevel { anchors.fill: parent; visible: alignment.tab === 1 }
        }
    }
    WorkbenchLoader {
        pageNumber: 35
        sourceComponent: WorkbenchPage {
            id: resistor
            kind: "divider"; primary: "分压选型"; secondary: "色环读数"
            DividerDesign { visible: resistor.tab === 0 }
            ResistorReader { anchors.centerIn: parent; visible: resistor.tab === 1 }
        }
    }
    WorkbenchLoader {
        pageNumber: 36
        sourceComponent: WorkbenchPage {
            id: cycles
            kind: "cycle"; primary: "批次计件"; secondary: "分段秒表"
            CycleBatch { anchors.fill: parent; visible: cycles.tab === 0 }
            ProcessTimer { anchors.fill: parent; visible: cycles.tab === 1 }
        }
    }
    HeaderPeripheralPanel {
        anchors { top: topBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        visible: (window.page >= 11 && window.page <= 17) || window.page === 21 || window.page === 22
        page: window.page
        voiceActive: window.voiceActive
        typeface: window.menuFont
        fingerprint: fingerprintSensor
        gnss: gnssReceiver
        hall: hallSensor
        ultrasonic: ultrasonicSensor
        nfc: nfcReader
        rgb: rgbStrip
        audio: musicPlayer
        motion: motionSensor
        printer: usbPrinter
    }

    Rectangle {
        anchors.top: topBar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        color: "#080e14"
        visible: window.page === 0
        VisionShmPreview {
            id: preview
            objectName: "cameraPreview"
            anchors.fill: parent
        }
        Rectangle {
            anchors { top: parent.top; left: parent.left; margins: 12 }
            width: camHud.implicitWidth + 18
            height: 30
            radius: 6
            color: "#bb0c1924"
            border.color: "#386075"
            Text {
                id: camHud
                anchors.centerIn: parent
                text: "RGA2 + MPP H.264 · " + (visionPipeline.metrics.cap_fps || 0).toFixed(1)
                      + " FPS · " + (visionPipeline.metrics.width || 1280) + "×" + (visionPipeline.metrics.height || 960)
                      + " · " + Math.round(visionPipeline.metrics.bitrate_kbps || 0) + " kbps"
                color: "#8ff2dc"
                font.family: window.menuFont
                font.pixelSize: 14
            }
        }
    }

    Rectangle {
        id: servoPage
        objectName: "servoPage"
        visible: window.page === 4
        anchors.top: topBar.bottom
        anchors.topMargin: 30
        x: 30
        width: 450; height: 310; radius: 20
        color: "#1c2d3b"; border.color: "#31485a"
        Column {
            anchors.fill: parent
            anchors.margins: 24
            spacing: 16
            Text { text: "连续旋转舵机"; color: "#f0f6fb"; font.pixelSize: 26; font.bold: true }
            Text {
                text: servoColor.state.servoStatus
                color: "#54d3b2"; font.pixelSize: 28; font.bold: true
            }
            Row {
                spacing: 9
                Repeater {
                    model: ["点动反转", "停止", "点动正转"]
                    PanelButton {
                        width: 125
                        label: modelData
                        onTapped: {
                            if (index === 1)
                                servoColor.stop_servo()
                            else
                                servoColor.jog(index === 0 ? -1 : 1)
                        }
                    }
                }
            }
            Text { text: "点动转 0.3 秒。持续转动时，松开 OK 即停。"; color: "#aeccdf"; font.pixelSize: 18 }
            Row {
                spacing: 9
                Repeater {
                    model: ["按住反转", "按住正转"]
                    delegate: Rectangle {
                        width: 192; height: 53; radius: 9
                        property string remoteLabel: modelData
                        property bool remoteHeld: false
                        function remoteBegin() { remoteHeld = true; servoColor.hold(index === 0 ? -1 : 1) }
                        function remoteEnd(cancelled) { remoteHeld = false; servoColor.stop_servo() }
                        color: holdTouch.pressed || remoteHeld ? "#3b5367" : "#293e51"
                        Text {
                            anchors.centerIn: parent
                            text: modelData
                            color: "white"; font.pixelSize: 19
                        }
                        MouseArea {
                            id: holdTouch
                            anchors.fill: parent
                            onPressed: servoColor.hold(index === 0 ? -1 : 1)
                            onReleased: servoColor.stop_servo()
                            onCanceled: servoColor.stop_servo()
                            onContainsMouseChanged: {
                                if (pressed && !containsMouse) servoColor.stop_servo()
                            }
                        }
                        Timer {
                            interval: 100
                            running: servoPage.visible && (parent.remoteHeld || (holdTouch.pressed && holdTouch.containsMouse))
                            repeat: true
                            onTriggered: servoColor.renew_hold()
                        }
                    }
                }
            }
        }
    }

    Rectangle {
        id: colorSensorPage
        objectName: "colorSensorPage"
        visible: window.page === 7
        anchors.top: topBar.bottom
        anchors.topMargin: 30
        x: 30
        width: 450; height: 332; radius: 20
        color: "#1c2d3b"; border.color: "#31485a"
        Timer {
            interval: 700
            running: colorSensorPage.visible
            repeat: true
            triggeredOnStart: true
            onTriggered: servoColor.refresh()
        }
        Column {
            anchors.fill: parent
            anchors.margins: 24
            spacing: 12
            Text { text: "Color sensor"; color: "#f0f6fb"; font.pixelSize: 26; font.bold: true }
            Text { text: servoColor.state.lightStatus; color: "#aeccdf"; font.pixelSize: 18 }
            Grid {
                columns: 2; rowSpacing: 10; columnSpacing: 10
                Repeater {
                    model: [
                        { key: "red", color: "#f38a92" },
                        { key: "green", color: "#54d3b2" },
                        { key: "blue", color: "#79adff" },
                        { key: "clear", color: "#e5edf5" }
                    ]
                    Rectangle {
                        width: 192; height: 47; radius: 8; color: "#101923"
                        Text {
                            objectName: "color-" + modelData.key
                            anchors.centerIn: parent
                            text: modelData.key.toUpperCase() + "  " +
                                  (servoColor.state.sample[modelData.key] === undefined ?
                                   "—" : servoColor.state.sample[modelData.key])
                            color: modelData.color; font.pixelSize: 21
                        }
                    }
                }
            }
            Row {
                spacing: 14
                PanelButton {
                    width: 160
                    label: servoColor.state.ledOn ? "关闭补光灯" : "打开补光灯"
                    onTapped: servoColor.set_led(!servoColor.state.ledOn)
                }
                Rectangle {
                    width: 60; height: 53; radius: 8
                    border.color: "#617c90"
                    color: {
                        var s = servoColor.state.sample
                        if (s.clear === undefined || s.clear < 8)
                            return "#101923"
                        var peak = Math.max(1, s.red, s.green, s.blue)
                        return Qt.rgba(s.red / peak, s.green / peak, s.blue / peak, 1)
                    }
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Relative color"
                    color: "#aeccdf"; font.pixelSize: 16
                }
            }
        }
    }

    Rectangle {
        id: ambientPage
        objectName: "ambientPage"
        visible: window.page === 8
        anchors.top: topBar.bottom
        anchors.topMargin: 30
        x: 30
        width: 450; height: 185; radius: 20
        color: "#1c2d3b"; border.color: "#31485a"

        Timer {
            interval: 3000
            running: ambientPage.visible
            repeat: true
            triggeredOnStart: true
            onTriggered: ambientSensor.refresh()
        }

        Column {
            anchors.fill: parent
            anchors.margins: 24
            spacing: 12
            Text {
                text: "DHT11"
                color: "#f0f6fb"; font.pixelSize: 26; font.bold: true
            }
            Row {
                width: parent.width
                spacing: 12
                Repeater {
                    model: [
                        { key: "temperature", title: "Temperature", unit: "°C" },
                        { key: "humidity", title: "Humidity", unit: "%RH" }
                    ]
                    Rectangle {
                        width: (parent.width - 12) / 2
                        height: 58
                        radius: 8
                        color: "#101923"
                        Column {
                            anchors.centerIn: parent
                            spacing: 3
                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                text: modelData.title
                                color: "#aeccdf"
                                font.pixelSize: 15
                            }
                            Text {
                                objectName: "ambient-" + modelData.key
                                anchors.horizontalCenter: parent.horizontalCenter
                                property var reading: ambientSensor.state.values[modelData.key]
                                text: reading === undefined ? "—" : reading.toFixed(1) + " " + modelData.unit
                                color: "#f0f6fb"
                                font.pixelSize: 23
                            }
                        }
                    }
                }
            }
            Text {
                objectName: "ambient-status"
                text: "DHT11 · " + ambientSensor.state.status
                color: "#aeccdf"
                font.pixelSize: 15
            }
        }
    }

    component PanelButton: Rectangle {
        id: panelButton
        property string label
        property string remoteLabel: label === "+" ? "增加" : label === "−" ? "减少" : label
        signal tapped()
        height: 53; radius: 9
        color: touch.pressed ? "#3b5367" : "#293e51"
        Text { anchors.centerIn: parent; text: panelButton.label; color: "white"; font.pixelSize: 19 }
        MouseArea { id: touch; anchors.fill: parent; onClicked: panelButton.tapped() }
    }

    DeviceInfo {
        objectName: "deviceInfoPanel"
        visible: window.page === 1
        anchors { top: topBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
    }

    Row {
        id: spokenReports
        z: 4; spacing: 10
        visible: window.atDesktop || (window.page < 0 && window.folder === 1) || window.page === 1
        anchors.right: parent.right
        anchors.rightMargin: window.page === 1 ? 165 : 24
        y: window.page === 1 ? topBar.height + 6 : window.height - height - 8
        Text { anchors.verticalCenter: parent.verticalCenter; text: announcements.status
            font.family: window.menuFont; color: "#a9c5d8"; font.pixelSize: 16 }
        PanelButton { width: 150; height: 44; label: "播报外设"; onTapped: announcements.sensors() }
        PanelButton { width: 150; height: 44; label: "播报系统"; onTapped: announcements.system() }
    }


    WeatherPanel {
        typeface: window.menuFont
        visible: window.page === 19
        anchors { top: topBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: window.keyboardInset }
    }

    Loader {
        id: localTerminal
        active: window.page === 20
        source: "TerminalPanel.qml"
        anchors { top: topBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: window.keyboardInset }
    }

    Connections {
        target: localTerminal.item
        function onCloseRequested() { window.goBack() }
    }

    component EmbeddedPlayer: LxView {
        id: player
        required property string application
        property bool remotePointer: false
        readonly property bool remoteModal: remotePointer
        property real pointerX: .5
        property real pointerY: .5
        function remoteBack() { remotePointer = false }
        function remoteKey(key) {
            if (!remotePointer) return false
            if (key === "OK") {
                var point = Math.round(pointerX * 1023) + " " + Math.round(pointerY * 599)
                eventInput("down", point); eventInput("up", point)
            } else if (key === "←" || key === "→") {
                pointerX = Math.max(0, Math.min(1, pointerX + (key === "→" ? .025 : -.025)))
            } else {
                pointerY = Math.max(0, Math.min(1, pointerY + (key === "↓" ? .04 : -.04)))
            }
            return true
        }
        anchors { top: topBar.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
        onVisibleChanged: {
            if (!visible) remotePointer = false
            if (visible) {
                if (application === "bilibili") start(application)
                if (running) foreground(true)
                forceActiveFocus()
            }
            else if (application === "bilibili") stop()
            else if (running) foreground(false)
        }
        Text { anchors.centerIn: parent; color: "white"; text: player.status; font.family: window.menuFont }
        MouseArea {
            anchors.fill: parent
            readonly property string remoteLabel: player.application === "music" ? "播放器画面" : "视频画面"
            function remoteActivate() { player.remotePointer = true }
            function coords(x,y) { return Math.min(1023,Math.max(0,Math.floor(x*1024/width))) + " " + Math.min(599,Math.max(0,Math.floor(y*600/height))) }
            onPressed: player.eventInput("down",coords(mouse.x,mouse.y))
            onReleased: player.eventInput("up",coords(mouse.x,mouse.y))
            onCanceled: player.eventInput("up",coords(mouseX,mouseY))
            onWheel: player.eventInput("wheel",wheel.angleDelta.y>0?"4":"5")
        }
        Rectangle {
            visible: player.remotePointer
            x: player.pointerX * (parent.width - 1) - width / 2
            y: player.pointerY * (parent.height - 1) - height / 2
            width: 17; height: 17; radius: 9; color: "#90304050"; border.color: window.selectionColor; border.width: 3
        }
        Text { visible: player.remotePointer; anchors { left: parent.left; bottom: parent.bottom; margins: 8 }
            color: "white"; style: Text.Outline; styleColor: "#152330"; text: "方向键移动光标　OK 点击　# 退出光标"; font.pixelSize: 17 }
        Keys.onPressed: {
            if (event.key === Qt.Key_Backspace) player.eventInput("key","BackSpace")
            else if (event.key === Qt.Key_Return) player.eventInput("key","Return")
            else if (event.text) player.eventInput("text",event.text)
        }
    }

    EmbeddedPlayer { id: lx; application: "music"; visible: window.page === 24 }
    EmbeddedPlayer { id: video; application: "bilibili"; visible: window.page === 27 }

    Rectangle {
        visible: window.page === 24
        anchors { right: topBar.right; top: topBar.bottom; margins: 8 }
        width: 125; height: 38; radius: 6; color: "#284454"
        Text { anchors.centerIn: parent; text: "输入歌名"; color: "white"; font.family: window.menuFont }
        RemoteHit { remoteLabel: "输入歌名"; anchors.fill: parent; onClicked: { lxSearch.visible=true; lxQuery.forceActiveFocus(); Qt.inputMethod.show() } }
    }
    Rectangle {
        id: lxSearch
        visible: false
        anchors { horizontalCenter: parent.horizontalCenter; top: topBar.bottom; topMargin: 12 }
        width: 620; height: 130; radius: 9; color: "#203749"
        onVisibleChanged: if (!visible) Qt.inputMethod.hide()
        Connections { target: window; function onPageChanged() { lxSearch.visible=false } }
        function search(term) {
            if (!term.trim()) return
            lxQuery.text=term
            lxSearch.visible=false
            lx.forceActiveFocus()
            lx.eventInput("search",encodeURIComponent(term.trim()))
        }
        TextInput { id: lxQuery; property string remoteLabel: "输入歌名"; x: 18; y: 12; width: 430; height: 42; color: "white"; font.pixelSize: 23; clip:true
            font.family: window.menuFont; verticalAlignment: TextInput.AlignVCenter
            onAccepted: lxSearch.search(text)
        }
        PanelButton { x: 460; y: 6; width: 140; label: "搜索"; onTapped: lxSearch.search(lxQuery.text) }
        PanelButton { x: 16; y: 64; width: 315; label: "公开作品 · Kevin MacLeod"; onTapped: lxSearch.search("Monkeys Spinning Monkeys") }
        PanelButton { x: 460; y: 64; width: 140; label: "取消"; onTapped: lxSearch.visible=false }
    }
    Column {
        visible: window.page === 29 || window.page === 30
        anchors { top: topBar.bottom; left: parent.left; margins: 32 }
        spacing: 16
        onVisibleChanged: if (expansionStatus) expansionStatus.select(visible ? window.page : -1)
        Repeater {
            model: expansionStatus.rows
            Text { text: modelData; textFormat: Text.PlainText; font.family: window.menuFont; font.pixelSize: 23; color: "#e5f5ff" }
        }
    }
    ImageStudioPanel {
        visible: window.page === 28
        typeface: window.menuFont
        anchors { top: topBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: window.keyboardInset }
    }
    Rectangle {
        id: voiceSheet
        objectName: "globalVoicePanel"
        visible: window.page === 23 || window.voiceExpanded
        color: "#101923"; z: 40
        anchors { top: topBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: window.keyboardInset }
        MouseArea { anchors.fill: parent; onWheel: wheel.accepted = true }
        Row {
            id: voiceBar
            anchors { right: parent.right; top: parent.top; margins: 6 }
            spacing: 8
            PanelButton {
                remoteLabel: ""
                width: 172; height: 38
                label: boardAdmin.state.sessionEnabled ? "管理员模式：开" : "开启管理员模式"
                onTapped: if (!remoteDesktop.webPointer) boardAdmin.set_session_enabled(!boardAdmin.state.sessionEnabled)
            }
            PanelButton { width: 134; height: 38; label: "后台继续"; onTapped: window.toggleVoicePanel() }
            PanelButton { width: 134; height: 38; label: "结束对话"; onTapped: window.endBackgroundVoice() }
        }
        CodexVoicePanel {
            controller: codexVoice
            typeface: window.menuFont
            sessionActive: window.voiceActive
            anchors { fill: parent; topMargin: voiceBar.visible ? 48 : 0 }
        }
    }

    Loader {
        id: touchKeyboard
        z: 50
        width: Math.min(parent.width, 930)
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom }
        source: "TouchKeyboard.qml"
        visible: item && item.active
    }

    GamePanel {
        id: games
        visible: window.page === 18
        typeface: window.menuFont
        anchors { top: topBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
    }

    AiPanel {
        id: aiPanel
        objectName: "aiPanel"
        visible: window.page === 5
        anchors { top: topBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
    }

    Column {
        visible: window.page === 2
        anchors.centerIn: parent
        spacing: 24
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: screenSettings && screenSettings.maxBrightness > 0
                ? "Brightness " + screenSettings.brightness + " / " + screenSettings.maxBrightness
                : "Backlight unavailable"
            color: "#f0f6fb"
            font.pixelSize: 28
        }
        Row {
            visible: screenSettings && screenSettings.maxBrightness > 0
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 16
            Repeater {
                model: [-1, 1]
                delegate: Rectangle {
                    width: 100; height: 64; radius: 10
                    color: adjustment.pressed ? "#3b5367" : "#293e51"
                    Text {
                        anchors.centerIn: parent
                        text: modelData > 0 ? "+" : "−"
                        color: "white"; font.pixelSize: 30
                    }
                    RemoteHit {
                        remoteLabel: modelData < 0 ? "降低亮度" : "提高亮度"
                        id: adjustment
                        anchors.fill: parent
                        onClicked: screenSettings.changeBrightness(modelData)
                    }
                }
            }
        }
    }

    Row {
        visible: window.page === 3
        anchors.centerIn: parent
        spacing: 20
        Repeater {
            id: musicTiles
            model: window.musicPages
            Rectangle {
                readonly property int remoteTileIndex: index
                readonly property string remoteLabel: window.apps[modelData].title
                function remoteActivate() { window.activateMusicTile(index, true) }
                readonly property bool selected: window.showSelection && !controls.scope && !desktopMenu.visible && index === window.musicSelection
                width: 180; height: 138; radius: 13; color: musicHit.pressed || selected ? "#304c61" : "#1c2d3b"
                border.width: selected ? 4 : 0
                border.color: window.selectionColor
                Canvas {
                    width: 60; height: 55; anchors.horizontalCenter: parent.horizontalCenter; y: 18
                    onPaint: {
                        var c = getContext("2d"); c.strokeStyle = window.apps[modelData].accent; c.lineWidth = 4
                        c.beginPath()
                        if (modelData === 24) {
                            c.moveTo(18,39); c.lineTo(18,14); c.lineTo(43,8); c.lineTo(43,34)
                            c.stroke(); c.beginPath(); c.arc(12,40,6,0,Math.PI*2); c.moveTo(43,35); c.arc(37,35,6,0,Math.PI*2)
                        } else {
                            for (var i=0;i<7;i++){var h=[8,16,10,24,13,18,7][i]; c.moveTo(6+i*8,27-h); c.lineTo(6+i*8,27+h)}
                        }
                        c.stroke()
                    }
                }
                Text { anchors.horizontalCenter: parent.horizontalCenter; y: 89; text: window.apps[modelData].title; font.family: window.menuFont; font.pixelSize: 22; color: "white" }
                MouseArea { id: musicHit; anchors.fill: parent; onClicked: window.activateMusicTile(index, false) }
            }
        }
    }
    Column {
        visible: window.page === 26
        anchors.centerIn: parent
        spacing: 12
        Repeater {
            model: musicPlayer.titles
            delegate: Rectangle {
                width: 500; height: 60; radius: 10
                color: track.pressed ? "#3b5367" : "#293e51"
                Text {
                    anchors.centerIn: parent
                    text: modelData
                    color: "#f0f6fb"; font.pixelSize: 22
                }
                RemoteHit { remoteLabel: modelData; id: track; anchors.fill: parent; onClicked: musicPlayer.play(index) }
            }
        }
        Text {
            width: 500
            text: musicPlayer.status
            elide: Text.ElideRight
            color: "#aeccdf"; font.pixelSize: 19
        }
        Rectangle {
            width: 110; height: 52; radius: 10
            color: stopMusic.pressed ? "#3b5367" : "#293e51"
            Text { anchors.centerIn: parent; text: "Stop"; color: "white"; font.pixelSize: 20 }
            RemoteHit { remoteLabel: "停止"; id: stopMusic; anchors.fill: parent; onClicked: musicPlayer.stop() }
        }
    }
}
