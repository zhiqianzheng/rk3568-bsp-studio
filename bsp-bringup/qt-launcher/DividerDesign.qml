import QtQuick 2.15
Column {
    id: form
    spacing: 12
    property string solution: ""
    property string notice: ""
    function invalidate() { solution=""; notice="" }
    Row { spacing: 10
        WorkInput { id: vin; label: "输入电压 V"; value: "5"; onValueChanged: form.invalidate() }
        WorkInput { id: target; label: "目标输出 V"; value: "3.0"; onValueChanged: form.invalidate() }
        WorkInput { id: load; label: "负载 kΩ · 0 为开路"; value: "100"; onValueChanged: form.invalidate() }
        WorkInput { id: budget; label: "最大输入电流 mA"; value: "1"; onValueChanged: form.invalidate() }
    }
    Text { color: "#a3bac8"; font.pixelSize: 17; text: "输入 → 上臂 → 输出节点 → 下臂 → GND；负载与下臂并联。" }
    Row { spacing: 12
        WorkButton { label: "匹配 E24 电阻"; onTapped: {
            Qt.inputMethod.hide(); form.notice=""
            if (![vin.value,target.value,load.value,budget.value].every(function(x){return x.trim()!=="" && isFinite(Number(x))})) {form.notice="请填写四个数值"; return}
            form.solution=workshop.design(Number(vin.value),Number(target.value),Number(load.value),Number(budget.value))
        } }
        WorkButton { label: "保存方案"; enabled: form.solution.indexOf("上臂")===0
            onTapped: form.notice=workshop.save("divider", vin.value+" V → "+target.value+" V · 负载 "+load.value+" kΩ（0 为开路） · 电流上限 "+budget.value+" mA\n"+form.solution) }
    }
    Text { text: form.solution; color: "#ffce84"; font.pixelSize: 23; lineHeight: 1.3 }
    Text { text: form.notice; color: "#b0d9d1"; font.pixelSize: 17 }
}
