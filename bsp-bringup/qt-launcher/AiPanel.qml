import QtQuick 2.15
import Board 1.0

Item {
    id: panel
    readonly property QtObject previewItem: camera
    property int task: 0
    property int wavIndex: 0
    property bool live: false
    readonly property bool useHardwareYolo: live && task === 0
    readonly property bool remoteModal: live
    function remoteBack() { stopLive() }
    property string cameraStatus: ""
    property var tasks: ["Object detection", "Hand gestures", "Speech recognition"]
    FontLoader {
        id: voiceFont
        objectName: "voiceFont"
        source: panel.visible ? "VoiceFont.ttf" : ""
    }
    readonly property string resultFont: voiceFont.status === FontLoader.Ready ? voiceFont.name : Qt.application.font.family

    onVisibleChanged: {
        if (visible) {
            wavIndex = 0
            aiRunner.refreshFiles()
        } else {
            stopLive()
        }
    }

    function startHardwareYolo() {
        var pw = hwPreview.width > 0 ? hwPreview.width : 770
        var ph = hwPreview.height > 0 ? hwPreview.height : 496
        var sc = Math.min(pw / 640, ph / 480)
        var dw = 640 * sc, dh = 480 * sc
        var pt = hwPreview.mapToItem(null, (pw - dw) / 2, (ph - dh) / 2)
        var ux = screenSettings.panelInverted ? (1.0 - pt.x / 1024.0) : (pt.x / 1024.0)
        var uy = screenSettings.panelInverted ? (1.0 - pt.y / 600.0) : (pt.y / 600.0)
        visionPipeline.startMode("yolo", true, ux, uy, dw / 1024.0, dh / 600.0)
        hwPreview.start()
    }

    function stopLive() {
        live = false
        hwPreview.stop()
        if (visionPipeline.running)
            visionPipeline.stop()
        camera.stop()
        aiRunner.cancel()
    }

    component Action: Rectangle {
        id: button
        property string label
        property string remoteLabel: label
        property bool selected: false
        signal tapped()
        height: 50
        radius: 9
        color: !enabled ? "#263341" : (touch.pressed || selected ? "#395d75" : "#293e51")
        Text {
            anchors.centerIn: parent
            text: button.label
            color: button.enabled ? "#f0f6fb" : "#91a7b8"
            font.pixelSize: 19
        }
        MouseArea { id: touch; anchors.fill: parent; onClicked: button.tapped() }
    }

    component DetectionOverlay: Item {
        id: overlay
        property var boxesModel: aiRunner.detections
        clip: true
        Canvas {
            anchors.fill: parent
            property var hands: overlay.boxesModel
            onHandsChanged: requestPaint()
            onPaint: {
                var c=getContext("2d"); c.clearRect(0,0,width,height)
                var edges=[[0,1,2,3,4],[0,5,6,7,8],[5,9,13,17,0],[9,10,11,12],[13,14,15,16],[17,18,19,20]]
                c.lineWidth=3; c.strokeStyle="#51ffbb"; c.fillStyle="#ffce61"
                for(var i=0;i<hands.length;i++) {
                    var p=hands[i].points; if(!p) continue
                    for(var j=0;j<edges.length;j++){
                        c.beginPath()
                        for(var k=0;k<edges[j].length;k++){
                            var v=p[edges[j][k]]
                            if(k)c.lineTo(v[0]*width,v[1]*height); else c.moveTo(v[0]*width,v[1]*height)
                        }
                        c.stroke()
                    }
                    for(var n=0;n<p.length;n++){c.beginPath();c.arc(p[n][0]*width,p[n][1]*height,3,0,Math.PI*2);c.fill()}
                }
            }
        }
        Repeater {
            model: overlay.boxesModel
            delegate: Rectangle {
                id: box
                x: modelData.x * overlay.width
                y: modelData.y * overlay.height
                width: Math.max(0, modelData.w * overlay.width)
                height: Math.max(0, modelData.h * overlay.height)
                color: "transparent"
                border.color: "#5ae3bc"
                border.width: 2
                Rectangle {
                    objectName: "detectionLabel"
                    x: Math.max(-box.x, Math.min(0, overlay.width - box.x - width))
                    y: box.y >= height ? -height : 0
                    width: labelText.implicitWidth + 12
                    height: labelText.implicitHeight + 6
                    color: "#102923"
                    radius: 3
                    Text {
                        id: labelText
                        objectName: "detectionLabelText"
                        anchors.centerIn: parent
                        text: modelData.label
                        textFormat: Text.PlainText
                        color: "#f0fff9"
                        font.family: panel.resultFont
                        font.pixelSize: 16
                    }
                }
            }
        }
    }

    Row {
        id: tabs
        visible: !panel.live
        anchors { top: parent.top; left: parent.left; right: parent.right; margins: 20 }
        spacing: 12
        Repeater {
            model: panel.tasks
            Action {
                objectName: "aiTab" + index
                width: (tabs.width - 24) / 3
                label: modelData
                selected: panel.task === index
                enabled: !aiRunner.busy
                onTapped: {
                    if (panel.task !== index) {
                        panel.task = index
                        aiRunner.clear()
                    }
                    if (index === 2)
                        aiRunner.refreshFiles()
                }
            }
        }
    }

    Rectangle {
        id: controls
        anchors { top: panel.live ? parent.top : tabs.bottom; bottom: parent.bottom; left: parent.left; margins: 16 }
        width: panel.live ? 210 : 265
        color: "#1c2d3b"
        border.color: "#31485a"
        radius: 12

        Column {
            anchors { fill: parent; margins: 16 }
            spacing: 12
            Text {
                color: "#aeccdf"
                font.pixelSize: 18
                text: ["YOLOv8n · NPU", aiRunner.gestureNpu ? "HaGRID · NPU" : "MediaPipe · CPU", "中英自动识别 · CPU"][panel.task]
            }
            Action {
                objectName: "gestureEngine"
                width: parent.width
                visible: panel.task === 1 && !panel.live && aiRunner.gestureNpuAvailable
                label: aiRunner.gestureNpu ? "手部骨架 · CPU" : "手势分类 · NPU"
                enabled: !aiRunner.busy
                onTapped: aiRunner.toggleGestureEngine()
            }
            Action {
                objectName: "aiSample"
                width: parent.width
                visible: !panel.live
                label: "Run sample"
                enabled: !aiRunner.busy
                onTapped: aiRunner.run(panel.task, "")
            }
            Action {
                objectName: "aiCapture"
                width: parent.width
                visible: panel.task !== 2
                label: panel.live ? "Stop live" : "Start live camera"
                enabled: panel.live || !aiRunner.busy
                onTapped: {
                    if (panel.live) {
                        panel.stopLive()
                    } else {
                        panel.live = true
                        if (panel.task === 0) {
                            Qt.callLater(panel.startHardwareYolo)
                        } else {
                            aiRunner.runLive(panel.task)
                            camera.start()
                        }
                    }
                }
            }
            Text {
                width: parent.width
                visible: panel.live
                text: panel.useHardwareYolo
                      ? ("零拷贝 RGA2+NPU · " + (visionPipeline.metrics.npu_ms || 0).toFixed(1)
                         + " ms (" + (visionPipeline.metrics.npu_fps || 0).toFixed(1) + " FPS)\nMPP H.264 "
                         + (visionPipeline.metrics.mpp_ms || 0).toFixed(1) + " ms")
                      : (panel.cameraStatus || aiRunner.status)
                color: "#79d4d5"
                wrapMode: Text.Wrap
                font.family: panel.resultFont
                font.pixelSize: 16
            }
            Text {
                width: parent.width
                visible: panel.live
                text: panel.useHardwareYolo ? visionPipeline.detectionSummary : aiRunner.output
                textFormat: Text.PlainText
                color: "#f0f6fb"
                wrapMode: Text.Wrap
                elide: Text.ElideRight
                maximumLineCount: 10
                font.family: panel.resultFont
                font.pixelSize: 17
            }
            Column {
                width: parent.width
                visible: panel.task === 2
                spacing: 10
                Action {
                    width: parent.width
                    label: "Refresh WAV files"
                    enabled: !aiRunner.busy
                    onTapped: { panel.wavIndex = 0; aiRunner.refreshFiles() }
                }
                Text {
                    width: parent.width
                    text: aiRunner.recordings[panel.wavIndex] || "Copy WAV files to the TF card under /edge-ai/voice"
                    wrapMode: Text.WrapAnywhere
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    font.pixelSize: 17
                    color: "#aeccdf"
                }
                Row {
                    width: parent.width
                    visible: aiRunner.recordings.length > 0
                    spacing: 8
                    Action {
                        width: 68
                        label: "Next"
                        enabled: !aiRunner.busy && aiRunner.recordings.length > 1
                        onTapped: panel.wavIndex = (panel.wavIndex + 1) % aiRunner.recordings.length
                    }
                    Action {
                        objectName: "aiTranscribe"
                        width: parent.width - 76
                        label: "Transcribe"
                        enabled: !aiRunner.busy
                        onTapped: aiRunner.run(2, aiRunner.recordings[panel.wavIndex])
                    }
                }
            }
            Action {
                width: parent.width
                visible: aiRunner.busy && !panel.live
                label: "Cancel"
                onTapped: aiRunner.cancel()
            }
        }
    }

    Rectangle {
        anchors { top: controls.top; bottom: controls.bottom; left: controls.right; right: parent.right; leftMargin: 14; rightMargin: 20 }
        color: "#14212d"
        border.color: "#31485a"
        radius: 12
        visible: !panel.live

        Text {
            id: status
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 16 }
            text: aiRunner.status
            color: "#79d4d5"
            font.pixelSize: 20
            elide: Text.ElideRight
        }
        Image {
            id: resultImage
            anchors { top: status.bottom; left: parent.left; right: parent.right; topMargin: 8; leftMargin: 16; rightMargin: 16 }
            height: source.toString() ? Math.max(0, parent.height * 0.76) : 0
            source: aiRunner.preview
            fillMode: Image.PreserveAspectFit
            cache: false
        }
        DetectionOverlay {
            anchors.centerIn: resultImage
            width: resultImage.paintedWidth
            height: resultImage.paintedHeight
            visible: resultImage.status === Image.Ready
        }
        Flickable {
            readonly property bool remoteScroll: true
            readonly property string remoteLabel: contentHeight > height + 1 ? "识别结果" : ""
            id: resultScroll
            anchors { top: resultImage.bottom; bottom: parent.bottom; left: parent.left; right: parent.right; margins: 16 }
            contentHeight: resultText.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            Text {
                id: resultText
                width: parent.width
                wrapMode: Text.WrapAnywhere
                color: "#f0f6fb"
                font.pixelSize: panel.task === 2 ? 24 : 17
                font.family: panel.resultFont
                textFormat: Text.PlainText
                text: aiRunner.output
            }
            Connections {
                target: aiRunner
                function onChanged() { resultScroll.contentY = 0 }
            }
        }
    }

    Rectangle {
        anchors { top: controls.top; bottom: controls.bottom; left: controls.right; right: parent.right; leftMargin: 12; rightMargin: 16 }
        visible: panel.live
        color: "#080e14"
        radius: 8

        VisionShmPreview {
            id: hwPreview
            objectName: "aiHwLivePreview"
            anchors.fill: parent
            visible: panel.useHardwareYolo
        }
        CameraPreview {
            id: camera
            objectName: "aiLivePreview"
            anchors.fill: parent
            visible: !panel.useHardwareYolo
            fit: true
            onStatusChanged: function(message) {
                panel.cameraStatus = message
                if (message && message !== "Starting camera…")
                    aiRunner.cancel()
            }
        }
        Timer {
            interval: 10000
            running: panel.live && !panel.useHardwareYolo && panel.cameraStatus === "Starting camera…"
            onTriggered: {
                panel.cameraStatus = "No frames from camera."
                camera.stop()
                aiRunner.cancel()
            }
        }
        Timer {
            interval: panel.task === 0 ? 80 : 120
            repeat: true
            running: panel.live && !panel.useHardwareYolo && aiRunner.busy
            onTriggered: aiRunner.submitFrame(camera)
        }
        DetectionOverlay {
            anchors.centerIn: parent
            property real frameScale: Math.min(parent.width / 640, parent.height / 480)
            width: 640 * frameScale
            height: 480 * frameScale
            boxesModel: panel.useHardwareYolo ? visionPipeline.detections : aiRunner.detections
        }
    }
}
