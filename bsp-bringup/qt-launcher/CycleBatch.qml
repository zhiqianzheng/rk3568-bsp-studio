import QtQuick 2.15
Item {
    id: panel
    property var job: ({})
    property real start: -1
    property real held: 0
    property real display: 0
    property string notice: ""
    property bool confirming: false
    function elapsed(){return held+(start>=0?(benchClock.milliseconds()-start)/1000:0)}
    function refresh(){job=workshop.batch()}
    Component.onCompleted: refresh()
    onVisibleChanged: if(visible){refresh();display=elapsed()}
    Timer { interval:120; repeat:true; running:panel.visible && panel.start>=0; onTriggered:panel.display=panel.elapsed() }
    Column { width: parent.width; spacing:10
        Row { visible: !job.id; spacing:12
            WorkInput { id: station; label:"工序名称"; value:"装配复检"; width:220 }
            WorkInput { id: goal; label:"目标秒数 / 件"; value:"30" }
            WorkButton { label:"建立批次"; onTapped:{
                Qt.inputMethod.hide()
                if (!/^\d+$/.test(goal.value) || Number(goal.value)>86400) {notice="请输入 1–86400 的整数秒";return}
                notice=workshop.startBatch(station.value,Number(goal.value)); refresh()
            } }
        }
        Text { visible:!!job.id; text:"#"+job.id+"  "+job.station+"    目标 "+job.target+" 秒 / 件"; color:"#a7cedf";font.pixelSize:23 }
        Text { visible:!!job.id; text:"本件 "+display.toFixed(1)+" s     已完成 "+job.count+" 件     平均 "+Number(job.mean||0).toFixed(1)+" s     超时 "+job.over+" 件";color:"white";font.pixelSize:25 }
        Row { visible:!!job.id&&!confirming;spacing:10
            WorkButton { label:start>=0?"暂停":held>0?"继续本件":"开始计件";onTapped:{
                if(start>=0){held=elapsed();start=-1;display=held}else start=benchClock.milliseconds()
            } }
            WorkButton { label:"完成一件";enabled:start>=0;onTapped:{
                var now=benchClock.milliseconds()
                notice=workshop.piece(job.id,held+(now-start)/1000)
                if(!notice){held=0;display=0;start=now}
                refresh()
            } }
            WorkButton { label:"结束批次";onTapped:{if(start>=0){held=elapsed();start=-1;display=held};confirming=true} }
        }
        Row {visible:confirming;spacing:10
            Text { anchors.verticalCenter:parent.verticalCenter;text:"本件未提交用时将舍弃。";color:"#ffca82";font.pixelSize:17 }
            WorkButton { label:"确认归档";onTapped:{
                notice=workshop.finishBatch(job.id)
                if(!notice){held=0;display=0;start=-1;notice="批次已归档"}
                confirming=false;refresh()
            } }
            WorkButton {label:"返回批次";onTapped:confirming=false}
        }
        Text { visible: !!(notice||job.error);text:notice||job.error||"";color:"#f3c684";font.pixelSize:17 }
        Text { visible:!!job.id;text:"最近完工记录";color:"#a4bdca";font.pixelSize:18 }
        ListView {
            readonly property bool remoteScroll: true
            readonly property string remoteLabel: contentHeight > height + 1 ? "完工记录" : ""
            width:parent.width;height:Math.max(80,panel.height-y-12);clip:true;spacing:4;model:job.times||[]
            delegate:Rectangle {width:parent.width;height:36;color:"#1e3341";radius:6
                Text { x:12;anchors.verticalCenter:parent.verticalCenter;text:"第 "+(job.count-index)+" 件     "+Number(modelData).toFixed(2)+" 秒     "+(modelData>job.target?"超过目标":"达标");color:modelData>job.target?"#f7be86":"#96d7c3";font.pixelSize:17 }
            }
        }
    }
}
