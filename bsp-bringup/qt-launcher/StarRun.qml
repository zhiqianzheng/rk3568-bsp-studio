import QtQuick 2.15

Rectangle {
    id: arena
    color: "#071025"
    signal leave()
    readonly property bool remoteModal: true
    function remoteBack() { leave() }
    function remoteKey(key) {
        if (shields <= 0 || key === "OK") return false
        if (key === "←" || key === "→") targetX = Math.max(.04, Math.min(.96, targetX + (key === "←" ? -.08 : .08)))
        else targetY = Math.max(.06, Math.min(.94, targetY + (key === "↑" ? -.09 : .09)))
        return true
    }
    property int score: 0
    property int shields: 3
    property real shipX: 0.16
    property real shipY: 0.56
    property real targetX: shipX
    property real targetY: shipY
    property real age: 0
    property real grace: 0
    property real nextWave: 0
    property real nextShot: 0
    property var enemies: []
    property var shots: []
    property var bolts: []
    property var sparks: []
    property double previous: 0

    function start() {
        score = 0; shields = 3; age = 0; grace = 0
        enemies = []; shots = []; bolts = []; sparks = []
        shipX = targetX = 0.16; shipY = targetY = 0.56
        nextWave = 0; nextShot = 0; previous = Date.now()
        field.requestPaint()
    }
    function burst(x, y, color) {
        for (var i = 0; i < 18; i++) {
            var a = Math.random() * Math.PI * 2, v = 0.04 + Math.random() * 0.24
            sparks.push({x:x, y:y, vx:v*Math.cos(a), vy:1.7*v*Math.sin(a), life:0.45+Math.random()*0.35, c:color})
        }
    }
    function hitShip() {
        if (grace > 0) return
        shields--; grace = 1.6; burst(shipX, shipY, "#55edfa")
    }
    function tick() {
        var now = Date.now(), dt = Math.min((now-previous)/1000, 0.09)
        previous = now; age += dt; grace -= dt; nextWave -= dt; nextShot -= dt
        shipX += (targetX-shipX)*Math.min(1,dt*12)
        shipY += (targetY-shipY)*Math.min(1,dt*12)
        if (nextWave <= 0) {
            var base = 0.35 + 0.34*Math.sin(age*1.13)
            for (var k=0;k<3;k++) enemies.push({x:1.04+k*0.09, base:0.16+base*0.75+k*0.065,
                y:0.5, phase:k*0.6, fired:false, tint:k===1?"#ffae54":"#ff588d"})
            nextWave = Math.max(0.95,2.5-age*0.008)
        }
        if (nextShot <= 0) { shots.push({x:shipX+0.035,y:shipY}); nextShot=0.17 }
        var i,j,p,e
        for (i=enemies.length-1;i>=0;i--) {
            e=enemies[i]; e.x-=dt*0.18; e.y=e.base+Math.sin(age*2.8+e.phase)*0.085
            if (!e.fired && e.x<0.79) {
                e.fired=true
                bolts.push({x:e.x,y:e.y,vy:Math.max(-0.32,Math.min(0.32,(shipY-e.y)*0.55))})
            }
            if (Math.abs(e.x-shipX)<0.039 && Math.abs(e.y-shipY)<0.048) {
                hitShip(); enemies.splice(i,1)
            } else if(e.x < -0.05) enemies.splice(i,1)
        }
        for (i=shots.length-1;i>=0;i--) {
            p=shots[i]; p.x+=dt*0.91
            if(p.x>1.05){shots.splice(i,1);continue}
            for(j=enemies.length-1;j>=0;j--) {
                e=enemies[j]
                if(Math.abs(p.x-e.x)<0.047 && Math.abs(p.y-e.y)<0.045){
                    burst(e.x,e.y,e.tint); enemies.splice(j,1); shots.splice(i,1); score+=100; break
                }
            }
        }
        for(i=bolts.length-1;i>=0;i--){
            p=bolts[i];p.x-=dt*0.38;p.y+=p.vy*dt
            if(Math.abs(p.x-shipX)<0.031 && Math.abs(p.y-shipY)<0.038){hitShip();bolts.splice(i,1)}
            else if(p.x < 0 || p.y<0 || p.y>1) bolts.splice(i,1)
        }
        for(i=sparks.length-1;i>=0;i--){
            p=sparks[i];p.x+=p.vx*dt;p.y+=p.vy*dt;p.life-=dt
            if(p.life<=0)sparks.splice(i,1)
        }
        field.requestPaint()
    }
    Component.onCompleted: start()
    Timer { interval: 32; running: arena.visible && shields>0; repeat: true; onTriggered: tick() }
    Canvas {
        id: field
        anchors.fill: parent
        onPaint: {
            var c=getContext("2d"), w=width, h=height
            c.save();c.scale(w/1000,h/500)
            var bg=c.createLinearGradient(0,0,0,500)
            bg.addColorStop(0,"#060e26");bg.addColorStop(0.65,"#28204e");bg.addColorStop(1,"#091728")
            c.fillStyle=bg;c.fillRect(0,0,1000,500)
            function disc(x,y,r,color){c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fill()}
            function hull(x,y,points,fill,edge){
                c.beginPath();c.moveTo(x+points[0],y+points[1])
                for(var n=2;n<points.length;n+=2)c.lineTo(x+points[n],y+points[n+1])
                c.closePath();c.fillStyle=fill;c.fill();c.strokeStyle=edge;c.lineWidth=1.5;c.stroke()
            }
            for(var i=0;i<105;i++){
                var layer=i%3, sx=((i*197-age*(14+layer*32))%1010+1010)%1010
                c.fillStyle=["#787699","#a4a3c3","#bdeaff"][layer]
                c.fillRect(sx,(i*i*17+31*i)%464,1.5+layer*1.7,1+layer*0.5)
            }
            var planet=c.createLinearGradient(0,90,0,238)
            planet.addColorStop(0,"#ffd398");planet.addColorStop(.5,"#ec768f");planet.addColorStop(1,"#733c84")
            disc(748,164,72,planet)
            c.save();c.translate(748,164);c.rotate(-0.28);c.scale(1,.20)
            c.strokeStyle="#e7afbf";c.lineWidth=6;c.beginPath();c.arc(0,0,105,0,2*Math.PI);c.stroke();c.restore()
            for(var l=0;l<2;l++){
                c.beginPath();c.moveTo(0,500)
                for(var x=0;x<=1010;x+=8){
                    var u=x+age*(20+l*24)
                    c.lineTo(x,425+l*36-27*Math.sin(u*.01)-16*Math.sin(u*.028+l))
                }
                c.lineTo(1010,500);c.closePath();c.fillStyle=l?"#0b1730":"#372d55";c.fill()
            }
            var x0=shipX*1000,y0=shipY*500
            if(grace<=0 || Math.floor(age*12)%2===0) {
                hull(x0,y0,[-18,-7,-40-9*Math.sin(age*35),0,-18,7],"#ff905e","#ffd081")
                hull(x0,y0,[34,0,-19,-17,-11,-4,-26,0,-11,4,-19,17],"#257895","#82f9ff")
                hull(x0,y0,[22,0,-12,-5,-6,0,-12,5],"#d6ffff","#ffffff")
            }
            for(i=0;i<enemies.length;i++){
                var e=enemies[i],ex=e.x*1000,ey=e.y*500
                hull(ex,ey,[-23,0,4,-8,16,-18,12,-2,20,0,12,2,16,18,4,8],"#672b58",e.tint)
                disc(ex-9,ey,3,"#fff3bb")
            }
            for(i=0;i<shots.length;i++){var s=shots[i];c.fillStyle="#318694";c.fillRect(s.x*1000-20,s.y*500-3,20,6);c.fillStyle="#bcffff";c.fillRect(s.x*1000-13,s.y*500-1,17,2)}
            for(i=0;i<bolts.length;i++){var b=bolts[i];disc(b.x*1000,b.y*500,5,"#ff567a");disc(b.x*1000,b.y*500,2,"#fff5ae")}
            for(i=0;i<sparks.length;i++){var p=sparks[i];c.globalAlpha=Math.min(1,p.life*3);disc(p.x*1000,p.y*500,2+p.life*3,p.c)}
            c.restore()
        }
    }
    MouseArea {
        anchors.fill: parent
        function steer(x,y){targetX=Math.max(.05,Math.min(.86,x/width));targetY=Math.max(.1,Math.min(.92,y/height))}
        onPressed: steer(mouse.x,mouse.y)
        onPositionChanged: if(pressed) steer(mouse.x,mouse.y)
    }
    Text { x:20; y:12; color:"#baf9ff"; font.pixelSize:20; text:"星际突围　　得分 "+score+"　　护盾 "+shields }
    Text { anchors { bottom:parent.bottom; left:parent.left; margins:14 }
        color:"#bdc9da"; font.pixelSize:16; text:"拖动飞船移动 · 自动射击" }
    Rectangle {
        anchors { right:parent.right; top:parent.top; margins:10 }
        width:95;height:40;radius:8;color:"#263952"
        Text { anchors.centerIn:parent; color:"white";font.pixelSize:16;text:"返回游戏库" }
        RemoteHit { remoteLabel: "返回游戏库"; anchors.fill:parent;onClicked:arena.leave() }
    }
    Rectangle {
        anchors.centerIn:parent;width:230;height:100;radius:12;color:"#263952";visible:shields<=0
        Text { anchors.centerIn:parent;horizontalAlignment:Text.AlignHCenter;color:"white";font.pixelSize:20;text:"本次得分 "+score+"\n点击再次出击" }
        RemoteHit { remoteLabel: "再次出击"; anchors.fill:parent;onClicked:start() }
    }
}
