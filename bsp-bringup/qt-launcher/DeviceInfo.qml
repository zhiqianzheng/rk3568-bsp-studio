import QtQuick 2.15

Item {
    id: panel

    onVisibleChanged: { if (visible) boardInfo.refresh() }

    Rectangle {
        id: toolbar
        anchors { top: parent.top; left: parent.left; right: parent.right }
        height: 56
        color: "#101923"

        Text {
            anchors { left: parent.left; leftMargin: 24; verticalCenter: parent.verticalCenter }
            text: boardInfo.updated ? "Updated " + boardInfo.updated : ""
            color: "#aeccdf"
            font.pixelSize: 18
        }
        Rectangle {
            objectName: "refreshInfo"
            width: 124
            height: 42
            radius: 8
            anchors { right: parent.right; rightMargin: 24; verticalCenter: parent.verticalCenter }
            color: refresh.pressed ? "#395d75" : "#293e51"
            Text { anchors.centerIn: parent; text: "Refresh"; color: "white"; font.pixelSize: 19 }
            RemoteHit { remoteLabel: "刷新"; id: refresh; anchors.fill: parent; onClicked: boardInfo.refresh() }
        }
    }

    Flickable {
        id: scroll
        readonly property bool remoteScroll: true
        readonly property string remoteLabel: contentHeight > height + 1 ? "设备详情" : ""
        anchors { top: toolbar.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
        clip: true
        contentHeight: groups.height + 16
        boundsBehavior: Flickable.StopAtBounds

        Column {
            id: groups
            x: 24
            width: scroll.width - 48
            spacing: 12
            Repeater {
                model: boardInfo.groups
                delegate: Rectangle {
                    width: groups.width
                    height: details.implicitHeight + 26
                    radius: 12
                    color: "#1c2d3b"
                    border.color: "#31485a"

                    Column {
                        id: details
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 13 }
                        spacing: 8
                        Text { text: modelData.title; color: "#79d4d5"; font.pixelSize: 21; font.bold: true }
                        Repeater {
                            model: modelData.rows
                            delegate: Row {
                                width: details.width
                                spacing: 16
                                Text {
                                    id: rowLabel
                                    width: Math.min(260, parent.width * 0.32)
                                    text: modelData.name
                                    color: "#aeccdf"
                                    wrapMode: Text.Wrap
                                    font.pixelSize: 17
                                }
                                Text {
                                    width: parent.width - rowLabel.width - 16
                                    text: modelData.value
                                    textFormat: Text.PlainText
                                    color: "#f0f6fb"
                                    wrapMode: Text.WrapAnywhere
                                    font.pixelSize: 17
                                }
                            }
                        }
                    }
                }
            }
        }
        Rectangle {
            width: 4
            visible: scroll.visibleArea.heightRatio < 1
            height: Math.max(24, scroll.visibleArea.heightRatio * scroll.height)
            x: scroll.width - 10
            y: scroll.contentY + scroll.visibleArea.yPosition * scroll.height
            radius: 2
            color: "#557990"
        }
    }

    MouseArea {
        anchors.fill: scroll
        acceptedButtons: Qt.NoButton
        onWheel: function(event) {
            var distance = event.pixelDelta.y || event.angleDelta.y * 0.4
            if (!distance)
                return
            scroll.cancelFlick()
            var maximum = Math.max(0, scroll.contentHeight - scroll.height)
            scroll.contentY = Math.max(0, Math.min(maximum, scroll.contentY - distance))
            event.accepted = true
        }
    }
}
