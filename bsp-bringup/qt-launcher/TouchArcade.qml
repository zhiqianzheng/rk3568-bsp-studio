import QtQuick 2.15

Rectangle {
    id: game
    property string title
    property string typeface
    signal closeGame()
    property var cells: []
    property var matched: []
    property int first: -1
    property int second: -1
    property int moves: 0
    property bool finished: false
    property string status: ""
    readonly property bool memory: title === "翻牌配对"
    readonly property bool lights: title === "熄灯谜阵"
    readonly property int side: memory || lights ? 4 : 3
    readonly property var symbols: ["★","♥","●","◆","▲","☀","☂","♬"]
    color: "#142431"

    function toggle(list, i) {
        var offsets = [[0,0],[1,0],[-1,0],[0,1],[0,-1]]
        for (var k=0;k<5;k++) {
            var x=i%4+offsets[k][0], y=Math.floor(i/4)+offsets[k][1]
            if (x>=0 && x<4 && y>=0 && y<4) list[y*4+x]=!list[y*4+x]
        }
    }
    function reset() {
        delay.stop()
        var layoutMemory=title==="翻牌配对", layoutLights=title==="熄灯谜阵"
        var count=layoutMemory || layoutLights ? 16 : 9
        var a=[], m=[]
        for (var i=0;i<count;i++) { a.push(layoutMemory ? i%8 : layoutLights ? false : ""); m.push(false) }
        if (layoutMemory) {
            for (var j=15;j>0;j--) { var k=Math.floor(Math.random()*(j+1)); var t=a[j]; a[j]=a[k]; a[k]=t }
        } else if (layoutLights) {
            for (var p=0;p<16;p++) if (Math.random()<0.45) toggle(a,p)
            if (a.indexOf(true)<0) toggle(a,5)
        }
        moves=0; first=-1; second=-1; finished=false; cells=a; matched=m
        status=layoutMemory ? "翻出两个相同的符号" : layoutLights ? "点一下翻转本格和上下左右，熄灭所有灯" : "你执 ×，连成三个获胜"
    }
    function won(a, mark) {
        var lines=[[0,1,2],[3,4,5],[6,7,8],[0,3,6],[1,4,7],[2,5,8],[0,4,8],[2,4,6]]
        return lines.some(function(l){return l.every(function(i){return a[i]===mark})})
    }
    function check(a,mark) {
        if (won(a,mark)) {finished=true;status=mark==="×"?"你赢了":"电脑获胜"}
        else if (a.indexOf("")<0) {finished=true;status="平局"}
        return finished
    }
    function play(i) {
        if (finished || delay.running) return
        var a=cells.slice()
        if (memory) {
            if (matched[i] || first===i) return
            if (first<0) {first=i;return}
            second=i; moves++
            if (a[first]===a[i]) {
                var m=matched.slice();m[first]=true;m[i]=true;matched=m;first=-1;second=-1
                if (m.indexOf(false)<0) {status="全部配对成功";finished=true}
            } else delay.start()
        } else if (lights) {
            toggle(a,i);cells=a;moves++
            if (a.indexOf(true)<0) {finished=true;status="全部熄灭，过关！"}
        } else {
            if (a[i]!=="") return
            a[i]="×"; moves++
            if (!check(a,"×")) {
                var order=[4,0,2,6,8,1,3,5,7], choice=-1
                for (var j=0;j<2 && choice<0;j++) {
                    var mark=j===0?"○":"×"
                    for (var k=0;k<order.length;k++) {
                        var p=order[k]; if (a[p]!=="") continue
                        a[p]=mark;var win=won(a,mark);a[p]="";if(win){choice=p;break}
                    }
                }
                if(choice<0) choice=order.filter(function(n){return a[n]===""})[0]
                a[choice]="○";check(a,"○")
            }
            cells=a
        }
    }
    Timer { id: delay; interval: 750; onTriggered: {game.first=-1;game.second=-1} }
    onTitleChanged: reset()
    MouseArea { anchors.fill: parent }
    Row {
        anchors.centerIn: parent; spacing: 34
        Grid {
            columns: game.side; spacing: 7
            Repeater {
                model: game.cells.length
                Rectangle {
                    width: Math.min(82,(game.height-52)/game.side-7); height: width; radius: 10
                    readonly property bool revealed: game.matched[index] || game.first===index || game.second===index
                    color: game.lights ? (game.cells[index] ? "#f2c668":"#304454") :
                           game.memory && revealed ? "#28756c":"#31536a"
                    Text { anchors.centerIn: parent; font.pixelSize: parent.width*.43; color: "white"
                        text: game.memory ? (parent.revealed ? game.symbols[game.cells[index]] || "" : "?") : game.lights ? "" : game.cells[index] || "" }
                    RemoteHit { remoteLabel: "第" + (index+1) + "格"; anchors.fill: parent; onClicked: game.play(index) }
                }
            }
        }
        Column {
            width: 250; spacing: 16
            Text { text: game.title; color: "white"; font.family: game.typeface; font.pixelSize: 30 }
            Text { text: game.status; width: parent.width; wrapMode: Text.Wrap; color: "#cfdfed"; font.family: game.typeface; font.pixelSize: 20 }
            Text { text: "步数  "+game.moves; color: "#a8c8dc"; font.family: game.typeface; font.pixelSize: 18 }
            Repeater {
                model: ["重新开始","返回游戏库"]
                Rectangle { width: 180; height: 46; radius: 8; color: "#305366"
                    Text { anchors.centerIn: parent; text: modelData; color:"white";font.family:game.typeface;font.pixelSize:18 }
                    RemoteHit { remoteLabel: modelData; anchors.fill:parent; onClicked: index===0 ? game.reset() : game.closeGame() }
                }
            }
        }
    }
}
