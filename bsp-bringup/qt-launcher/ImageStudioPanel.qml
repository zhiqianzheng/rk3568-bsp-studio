import QtQuick 2.15

Item {
    id: panel
    property string typeface
    readonly property var studio: imageStudio.state
    readonly property var mic: imageDictation.state
    onVisibleChanged: {
        imageDictation.set_active(visible)
        if (!visible) prompt.focus=false
    }
    Connections { target: imageDictation; function onRecognized(text) { prompt.text=text } }
    Row {
        anchors { fill: parent; margins: 20 } spacing: 16
        Column {
            id: form
            width: Math.min(340,parent.width*.39); spacing: 8
            Text { text: "画面描述"; color: "#d1e0ed"; font.family:panel.typeface; font.pixelSize:18 }
            Rectangle {
                width: parent.width; height: Math.min(116,Math.max(50,panel.height-208)); radius:8; color:"#20384b"; clip:true
                Text { anchors { fill: parent; margins:10 } visible: !prompt.text; text:"例如：清晨云海中的山城";color:"#9bb1c1";font.family:panel.typeface }
                TextEdit { id: prompt; property string remoteLabel: "图片描述"; anchors { fill:parent; margins:10 } color:"white"; font.family:panel.typeface; font.pixelSize:18; wrapMode:TextEdit.Wrap; selectByMouse:true }
            }
            Row {
                spacing: 8
                Button {
                    label: mic.phase==="recording" ? "松开转文字" : mic.phase==="recognizing" ? "正在识别…" : "按住描述"
                    enabled: !panel.studio.busy && (mic.phase==="idle" || mic.phase==="recording")
                    function remoteBegin() { pressed() }
                    function remoteEnd(cancel) { if (cancel) cancelled(); else released() }
                    onPressed: {prompt.focus=false; Qt.inputMethod.hide(); imageDictation.start_recording()}
                    onReleased: imageDictation.finish_recording()
                    onCancelled: imageDictation.stop_audio()
                }
                Button { label: "生成图片"; enabled: !panel.studio.busy && mic.phase==="idle" && !!prompt.text.trim()
                    onTapped: {prompt.focus=false; Qt.inputMethod.hide();imageStudio.generate(prompt.text,false)} }
            }
            Row {
                spacing: 8
                Button { label: "随机生成"; enabled: !panel.studio.busy && mic.phase==="idle"
                    onTapped: {prompt.focus=false;Qt.inputMethod.hide();imageStudio.generate("",true);prompt.text=imageStudio.state.prompt} }
                Button { objectName: "printCurrentImage"; label: "打印此图"
                    enabled: !panel.studio.busy && preview.status === Image.Ready && !usbPrinter.state.busy && usbPrinter.state.selected >= 0
                    onTapped: usbPrinter.print_image() }
            }
            Text { width: parent.width; visible: !!panel.studio.image
                text: usbPrinter.state.selected < 0 && usbPrinter.state.labels.length ? "请到热敏打印机菜单选择接口" : usbPrinter.state.message
                wrapMode: Text.Wrap; color: "#c5d8e6"; font.family: panel.typeface; font.pixelSize: 15 }
            Text { width:parent.width;text: mic.phase!=="idle" || (!panel.studio.status && mic.status!=="按住说话，松开发送。") ? mic.status : panel.studio.status
                wrapMode:Text.Wrap;color:"#8bd7c3";font.family:panel.typeface;font.pixelSize:16 }
        }
        Rectangle {
            width: parent.width-form.width-parent.spacing;height:parent.height;radius:12;color:"#142432"
            Image { id: preview; anchors {fill:parent;margins:6} source:panel.studio.image;fillMode:Image.PreserveAspectFit;asynchronous:true }
            Text { visible: !panel.studio.image;anchors.centerIn:parent;text:"图片预览";color:"#8fa7b9";font.family:panel.typeface;font.pixelSize:23 }
        }
    }
    component Button: Rectangle {
        id: button
        property string label
        property string remoteLabel: label
        signal tapped();signal pressed();signal released();signal cancelled()
        width:135;height:44;radius:8;opacity:enabled?1:0.45;color:hit.pressed?"#43746f":"#284a53"
        Text { anchors.centerIn:parent;text:button.label;color:"white";font.family:panel.typeface;font.pixelSize:17 }
        MouseArea {id:hit;anchors.fill:parent;onPressed:button.pressed();onReleased:button.released();onClicked:button.tapped();onCanceled:button.cancelled()}
    }
}
