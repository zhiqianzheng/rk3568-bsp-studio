import QtQuick 2.15

Rectangle {
    id: panel
    property string typeface
    property var readings: environmentWatch.state
    color: "#101a27"
    Component.onCompleted: environmentWatch.refresh()
    Timer { interval: 3000; repeat: true; running: panel.visible; onTriggered: environmentWatch.refresh() }
    component Label: Text {
        color: "#d9e7ee"
        font.family: panel.typeface
        font.pixelSize: 17
        elide: Text.ElideRight
    }
    component Action: Rectangle {
        id: action
        property string label
        property string remoteLabel: label
        signal tapped()
        width: caption.implicitWidth + 24
        height: 38
        radius: 6
        color: hit.pressed ? "#456879" : "#294252"
        Label { id: caption; anchors.centerIn: parent; text: action.label; font.pixelSize: 16 }
        MouseArea { id: hit; anchors.fill: parent; onClicked: action.tapped() }
    }
    Column {
        id: body
        anchors.fill: parent
        anchors.margins: 18
        spacing: 10
        Row {
            spacing: 16
            Label { text: panel.readings.status || "正在读取"; color: panel.readings.status==="采集中" ? "#79dec4" : "#ffb482"; font.bold:true }
            Label { text: "最近采样　"+(panel.readings.last || "—") }
            Label { text: "持续异常　"+(panel.readings.active || 0); color: panel.readings.active ? "#ffa477" : "#a9bbca" }
        }
        Row {
            spacing: 12
            Repeater {
                model: [{k:"当前温度",v:panel.readings.temp},{k:"相对湿度",v:panel.readings.rh},
                        {k:"近 24 小时范围",v:panel.readings.ranges},{k:"有效 / 总采样",v:panel.readings.samples}]
                Rectangle {
                    width: (body.width-36)*[0.19,0.19,0.40,0.22][index]
                    height: 72; radius: 8; color:"#1c3040"
                    Column {
                        x:14; y:8; spacing:3
                        Label { text:modelData.k; color:"#9bb3bf"; font.pixelSize:15 }
                        Label { text:modelData.v || "—"; font.pixelSize:22; font.bold:true }
                    }
                }
            }
        }
        Rectangle {
            width: parent.width; height: 116; radius:8; color:"#182937"
            Label { x:12; y:6; text:"24 小时趋势　·　15 分钟均值"; font.pixelSize:15 }
            Label { anchors.right:parent.right; anchors.rightMargin:12; y:6; text:"温度 0–50 °C"; color:"#ffbd78"; font.pixelSize:15 }
            Label { anchors.right:parent.right; anchors.rightMargin:155; y:6; text:"湿度 0–100 %RH"; color:"#6cdec5"; font.pixelSize:15 }
            Canvas {
                id: graph
                anchors { fill:parent; leftMargin:14; rightMargin:14; topMargin:34; bottomMargin:12 }
                property var points: panel.readings.trend || []
                onPointsChanged: requestPaint()
                onPaint: {
                    var c=getContext("2d"); c.clearRect(0,0,width,height)
                    c.strokeStyle="#3a4b59"; c.lineWidth=1
                    for(var j=0;j<=2;j++){var y=2+(height-4)*j/2;c.beginPath();c.moveTo(0,y);c.lineTo(width,y);c.stroke()}
                    for(var k=0;k<2;k++){
                        var color=k?"#6cdec5":"#ffbd78",last=-10,px=0,py=0
                        c.strokeStyle=color;c.fillStyle=color;c.lineWidth=2
                        for(var i=0;i<points.length;i++){
                            var p=points[i], x=3+p.x*(width-6)/96
                            var v=k?p.rh:p.temp*2
                            var yy=3+(height-6)*(1-Math.max(0,Math.min(100,v))/100)
                            if(last===p.x-1){c.beginPath();c.moveTo(px,py);c.lineTo(x,yy);c.stroke()}
                            c.fillRect(x-2,yy-2,4,4);last=p.x;px=x;py=yy
                        }
                    }
                }
            }
        }
        Row {
            spacing:10
            Label { anchors.verticalCenter:parent.verticalCenter; text:(panel.readings.profile || "")+"　"+(panel.readings.limits || "") }
            Action { label:panel.readings.profile==="工作间"?"切换至干燥柜观察":"切换至工作间"; onTapped:environmentWatch.profile(panel.readings.profile==="工作间"?"干燥柜观察":"工作间") }
            Action { label:"导出 24 小时 CSV"; onTapped:environmentWatch.export() }
        }
        Label { width:parent.width; text:panel.readings.message || "最近 100 条交班记录　·　持续异常优先"; color:"#90cbcf"; font.pixelSize:16 }
        ListView {
            id: history;
            readonly property bool remoteScroll: true
            readonly property string remoteLabel: contentHeight > height + 1 ? "交班记录" : ""
            width:parent.width; height:Math.max(60,body.height-y); clip:true;spacing:4
            model:panel.readings.events || []
            Label { visible:history.count===0; text:"暂无事件"; color:"#97aaba" }
            delegate: Rectangle {
                width:history.width;height:54;radius:6;color:"#1b2c3a"
                Label { x:10;y:4;text:modelData.kind+"　"+modelData.status; color:modelData.status==="持续中"?"#ffb482":"#cbddd9" }
                Label { x:10;y:29;font.pixelSize:14;text:modelData.timing+"　"+modelData.note }
                Action { anchors.right:parent.right; anchors.rightMargin:10; anchors.verticalCenter:parent.verticalCenter
                    label:modelData.ack?"已确认":"确认已阅"; enabled:!modelData.ack; opacity:enabled?1:0.6
                    onTapped:environmentWatch.acknowledge(modelData.key) }
            }
        }
    }
}
