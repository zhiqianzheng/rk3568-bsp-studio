import QtQuick 2.15
import Board 1.0

Item {
    id: panel
    property string typeface: Qt.application.font.family

    function startWithViewport() {
        var pw = preview.width > 0 ? preview.width : 685
        var ph = preview.height > 0 ? preview.height : 504
        var sc = Math.min(pw / 640, ph / 480)
        var dw = 640 * sc, dh = 480 * sc
        var pt = preview.mapToItem(null, (pw - dw) / 2, (ph - dh) / 2)
        var ux = screenSettings.panelInverted ? (1.0 - pt.x / 1024.0) : (pt.x / 1024.0)
        var uy = screenSettings.panelInverted ? (1.0 - pt.y / 600.0) : (pt.y / 600.0)
        visionPipeline.startMode("pipeline", true, ux, uy, dw / 1024.0, dh / 600.0)
        preview.start()
    }

    Component.onCompleted: {
        if (visible)
            Qt.callLater(startWithViewport)
    }

    Component.onDestruction: {
        preview.stop()
        visionPipeline.stop()
    }

    onVisibleChanged: {
        if (visible) {
            Qt.callLater(startWithViewport)
        } else {
            preview.stop()
            visionPipeline.stop()
        }
    }

    component ActionBtn: Rectangle {
        id: btn
        property string label
        property string remoteLabel: label
        property bool active: false
        property bool danger: false
        signal tapped()
        height: 44
        radius: 8
        color: !enabled ? "#22303c"
             : danger ? (touch.pressed ? "#8c3535" : "#6b2929")
             : (touch.pressed || active ? "#2d6f67" : "#243b4d")
        border.color: active ? "#5ce0c5" : "#355166"
        border.width: 1
        Text {
            anchors.centerIn: parent
            text: btn.label
            color: btn.enabled ? "#f0f7fb" : "#8098a8"
            font.family: panel.typeface
            font.pixelSize: 16
        }
        MouseArea {
            id: touch
            anchors.fill: parent
            onClicked: btn.tapped()
        }
    }

    // Left Control & Telemetry Column
    Rectangle {
        id: sidebar
        anchors { top: parent.top; bottom: parent.bottom; left: parent.left; margins: 12 }
        width: 315
        radius: 12
        color: "#182734"
        border.color: "#2e4659"

        Column {
            anchors { fill: parent; margins: 12 }
            spacing: 8

            Text {
                width: parent.width
                text: "零拷贝硬件视觉管线"
                color: "#76e4cf"
                font.family: panel.typeface
                font.pixelSize: 19
                font.bold: true
            }

            Text {
                width: parent.width
                text: "V4L2 DMA-BUF → RGA2 → RKNN + MPP H.264"
                color: "#9bc0d6"
                font.pixelSize: 12
                elide: Text.ElideRight
            }

            Row {
                width: parent.width
                spacing: 8
                ActionBtn {
                    objectName: "visionToggleBtn"
                    width: (parent.width - 8) / 2
                    label: visionPipeline.running ? "停止管线" : "启动管线"
                    danger: visionPipeline.running
                    onTapped: {
                        if (visionPipeline.running) {
                            preview.stop()
                            visionPipeline.stop()
                        } else {
                            panel.startWithViewport()
                        }
                    }
                }
                ActionBtn {
                    objectName: "visionAutoBtn"
                    width: (parent.width - 8) / 2
                    label: visionPipeline.metrics.auto_trigger ? "AI自动触发:开" : "AI自动触发:关"
                    active: !!visionPipeline.metrics.auto_trigger
                    enabled: visionPipeline.running
                    onTapped: visionPipeline.toggleAutoTrigger()
                }
            }

            ActionBtn {
                objectName: "visionTriggerBtn"
                width: parent.width
                label: visionPipeline.metrics.recording_post ? "正在录制后段 5s…" : "触发取证录像 (前10s+后5s → SD)"
                active: !!visionPipeline.metrics.recording_post
                enabled: visionPipeline.running && !visionPipeline.metrics.recording_post
                onTapped: visionPipeline.triggerClip()
            }

            // Hardware telemetry grid
            Rectangle {
                width: parent.width
                height: 186
                radius: 8
                color: "#111e29"
                border.color: "#273e50"

                Column {
                    anchors { fill: parent; margins: 10 }
                    spacing: 5
                    property var m: visionPipeline.metrics

                    Text {
                        width: parent.width
                        color: "#7ee0d4"
                        font.family: panel.typeface
                        font.pixelSize: 14
                        text: "采集/编码: " + (parent.m.cap_fps || 0).toFixed(1) + " FPS · "
                              + (parent.m.width || 640) + "×" + (parent.m.height || 480)
                    }
                    Text {
                        width: parent.width
                        color: "#e6f2fa"
                        font.family: panel.typeface
                        font.pixelSize: 14
                        text: "NPU 推理: " + (parent.m.npu_ms || 0).toFixed(1) + " ms ("
                              + (parent.m.npu_fps || 0).toFixed(1) + " FPS)"
                    }
                    Text {
                        width: parent.width
                        color: "#b7d6e8"
                        font.family: panel.typeface
                        font.pixelSize: 13
                        text: "RGA2 预处理: " + (parent.m.rga_npu_ms || 0).toFixed(2)
                              + " ms | 预览: " + (parent.m.rga_prev_ms || 0).toFixed(2) + " ms"
                    }
                    Text {
                        width: parent.width
                        color: "#b7d6e8"
                        font.family: panel.typeface
                        font.pixelSize: 13
                        text: "MPP H.264: " + (parent.m.mpp_ms || 0).toFixed(2)
                              + " ms (" + Math.round(parent.m.bitrate_kbps || 0) + " kbps)"
                    }
                    Text {
                        width: parent.width
                        color: "#ffd08a"
                        font.family: panel.typeface
                        font.pixelSize: 13
                        text: "30s 环形缓冲: " + (parent.m.ring_sec || 0).toFixed(1) + " s ("
                              + ((parent.m.ring_bytes || 0) / 1048576.0).toFixed(2) + " MB)"
                    }
                    Text {
                        width: parent.width
                        color: "#98c8e2"
                        font.family: panel.typeface
                        font.pixelSize: 13
                        text: "存储: " + (parent.m.sd_card ? "SD 卡已挂载" : "eMMC 回退")
                              + " · 已存 " + visionPipeline.clips.length + " 段 MP4"
                    }
                    Text {
                        width: parent.width
                        color: "#98c8e2"
                        font.family: panel.typeface
                        font.pixelSize: 12
                        elide: Text.ElideRight
                        text: "公网流: /rk3568/vision/ · RTSP:" + (parent.m.rtsp_clients || 0)
                              + " Web:" + (parent.m.http_clients || 0)
                    }
                }
            }

            Text {
                width: parent.width
                visible: visionPipeline.lastClipMessage.length > 0
                text: visionPipeline.lastClipMessage
                color: "#7ef0bd"
                font.family: panel.typeface
                font.pixelSize: 13
                wrapMode: Text.Wrap
                maximumLineCount: 2
            }

            // Recent SD card clips
            Rectangle {
                width: parent.width
                height: Math.max(60, sidebar.height - 418)
                radius: 8
                color: "#111e29"
                border.color: "#273e50"
                clip: true

                Column {
                    anchors { fill: parent; margins: 8 }
                    spacing: 3
                    Text {
                        text: "SD 卡取证录像 (" + (visionPipeline.metrics.clip_dir || "/mnt/vision-sd/rk3568-clips") + ")"
                        color: "#8eb5cc"
                        font.family: panel.typeface
                        font.pixelSize: 12
                        width: parent.width
                        elide: Text.ElideMiddle
                    }
                    Repeater {
                        model: visionPipeline.clips.slice(0, 4)
                        Text {
                            width: parent.width
                            text: "• " + modelData
                            color: "#dcebf5"
                            font.pixelSize: 12
                            elide: Text.ElideRight
                        }
                    }
                    Text {
                        visible: visionPipeline.clips.length === 0
                        text: "暂无录像，点击上方按钮或开启 AI 自动触发"
                        color: "#6d889c"
                        font.family: panel.typeface
                        font.pixelSize: 12
                    }
                }
            }
        }
    }

    // Right Live Preview + Detection Box Overlay
    Rectangle {
        anchors { top: parent.top; bottom: parent.bottom; left: sidebar.right; right: parent.right; margins: 12; leftMargin: 0 }
        radius: 12
        color: "#091017"
        border.color: "#2e4659"
        clip: true

        VisionShmPreview {
            id: preview
            objectName: "visionShmPreview"
            anchors.fill: parent
        }

        Item {
            id: overlay
            anchors.centerIn: parent
            property real frameScale: Math.min(parent.width / 640, parent.height / 480)
            width: 640 * frameScale
            height: 480 * frameScale
            clip: true

            Repeater {
                model: visionPipeline.detections
                delegate: Rectangle {
                    id: box
                    x: modelData.x * overlay.width
                    y: modelData.y * overlay.height
                    width: Math.max(0, modelData.w * overlay.width)
                    height: Math.max(0, modelData.h * overlay.height)
                    color: "transparent"
                    border.color: "#4bf2be"
                    border.width: 2
                    Rectangle {
                        x: Math.max(-box.x, Math.min(0, overlay.width - box.x - width))
                        y: box.y >= height ? -height : 0
                        width: lbl.implicitWidth + 10
                        height: lbl.implicitHeight + 4
                        color: "#cc0e2620"
                        radius: 3
                        Text {
                            id: lbl
                            anchors.centerIn: parent
                            text: modelData.label
                            color: "#f0fff9"
                            font.family: panel.typeface
                            font.pixelSize: 15
                        }
                    }
                }
            }
        }

        // Top HUD badge inside preview
        Rectangle {
            anchors { top: parent.top; left: parent.left; margins: 10 }
            width: hudText.implicitWidth + 18
            height: 28
            radius: 6
            color: "#bb0c1924"
            border.color: "#386075"
            Text {
                id: hudText
                anchors.centerIn: parent
                text: visionPipeline.status
                color: "#8ff2dc"
                font.family: panel.typeface
                font.pixelSize: 13
            }
        }
    }
}
