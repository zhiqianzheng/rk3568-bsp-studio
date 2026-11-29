import QtQuick 2.15
Column {
    id: check
    spacing: 12
    property bool activeRun: false
    property var samples: []
    property real refX: 0
    property real refY: 0
    property bool relative: false
    property bool calibrating: false
    property string notice: ""
    function stop(message){ activeRun=false; timeout.stop(); notice=message }
    function begin(ref) {
        Qt.inputMethod.hide()
        if (!ref && (!point.value.trim() || !(Number(limit.value)>0 && Number(limit.value)<=45))) { notice="请填写测点名称和 0–45° 的正容差"; return }
        samples=[]; calibrating=ref; notice="保持模块静止…"; activeRun=true; timeout.restart()
    }
    Timer { id: timeout; interval: 7500; onTriggered: check.stop("未取得足够有效样本，请检查模块后重试") }
    onVisibleChanged: if (!visible && activeRun) stop("采样已取消")
    Connections { target: motionSensor
        function onInspectionSample(r) {
            if (!check.activeRun) return
            if (!r.accel) { check.stop("读数中断，请检查接线"); return }
            var a=r.accel, n=Math.sqrt(a[0]*a[0]+a[1]*a[1]+a[2]*a[2])
            if (Math.abs(n-1)>0.12 || r.gyro.some(function(g){return Math.abs(g)>6})) {check.stop("模块在移动，请固定后重测"); return}
            var xy=[0,1].map(function(i){return Math.asin(Math.max(-1,Math.min(1,a[i]/n)))*180/Math.PI})
            check.samples=check.samples.concat([xy])
            if (check.samples.length<12) return
            var mean=[]
            for(var i=0;i<2;i++){
                var v=check.samples.map(function(p){return p[i]})
                if(Math.max.apply(null,v)-Math.min.apply(null,v)>1.5){check.stop("三秒内晃动过大，本次未记录");return}
                mean.push(v.reduce(function(s,x){return s+x},0)/v.length)
            }
            if(check.calibrating){check.refX=mean[0];check.refY=mean[1];check.relative=true;check.stop("已采集参考面，可移动到待测点");return}
            var x=mean[0]-check.refX, y=mean[1]-check.refY
            var ok=Math.max(Math.abs(x),Math.abs(y))<=Number(limit.value)
            var result=(ok?"合格":"超差")+" · "+point.value.trim()+" · X "+x.toFixed(2)+"° / Y "+y.toFixed(2)+"°"
            var saved=workshop.save("align",result+" · 双轴容差 ±"+limit.value+"° · "+(check.relative?"参考面":"水平面")+" · 12 次采样")
            check.stop(result+"   "+saved)
        }
    }
    Row { spacing: 12
        WorkInput { id: point; width: 250; label: "测点名称"; value: "工作台 A"; enabled: !check.activeRun }
        WorkInput { id: limit; label: "双轴容差 ±°"; value: "1.0"; enabled: !check.activeRun }
    }
    Text { text: relative ? "基准：已采集参考面" : "基准：水平面"; color: "#8ed8c1"; font.pixelSize: 22 }
    Text { text: "将传感器同一面、同一朝向贴住参考面和各测点。每次验收采集 12 个静止样本。"; color: "#aac1cf"; font.pixelSize: 17 }
    Row { spacing: 10
        WorkButton { label:"采集参考面"; enabled:!activeRun; onTapped:begin(true) }
        WorkButton { label:"使用水平面"; enabled:relative&&!activeRun; onTapped:{relative=false;refX=0;refY=0;notice=""} }
        WorkButton { label:"开始验收"; enabled:!activeRun; onTapped:begin(false) }
        WorkButton { label:"取消"; enabled:activeRun; onTapped:stop("采样已取消") }
    }
    Text { text: activeRun ? "采样 "+samples.length+" / 12" : notice; color:"#ffce83"; font.pixelSize:22 }
}
