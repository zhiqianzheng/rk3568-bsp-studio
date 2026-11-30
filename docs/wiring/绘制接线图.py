from PIL import Image, ImageDraw, ImageFont
from pathlib import Path

W, H = 1832, 1845
S = 2
im = Image.new("RGB", (W*S, H*S), "#EEF3F8")
d = ImageDraw.Draw(im)
INK, MUTED, BLUE = "#152940", "#425A70", "#185587"
PWR, GND, SHIFT = "#AD3029", "#334658", "#9A4A10"
REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

def bounds(x, y, w, h):
    return (x*S, y*S, (x+w)*S, (y+h)*S)

def box(x, y, w, h, fill, radius=12):
    d.rounded_rectangle(bounds(x,y,w,h), radius*S, fill=fill)

def text(x, y, value, size=21, color=INK, bold=False, anchor="lt"):
    font = ImageFont.truetype(BOLD if bold else REG, size*S, index=2)
    d.text((x*S, y*S), value, fill=color, font=font, anchor=anchor)

def arrow(x1,x2,y,direction,color):
    d.line((x1*S,y*S,x2*S,y*S), fill=color, width=3*S)
    for at,sign in [(x1,1),(x2,-1)]:
        if direction == ("left" if sign == 1 else "right"):
            d.polygon([(at*S,y*S),((at+10*sign)*S,(y-5)*S),((at+10*sign)*S,(y+5)*S)],fill=color)

def card(x,y,title,rows,notes=(),h=237):
    box(x,y,643,h,"#FFFFFF")
    text(x+20,y+16,title,25,bold=True)
    for i,(left,right,flow,key) in enumerate(rows):
        yy=y+56+i*28
        color={"signal":BLUE,"power":PWR,"ground":GND,"shift":SHIFT,"spk":"#664787"}[key]
        text(x+21,yy,left,19,color,bold=True)
        arrow(x+204,x+380,yy+11,flow,color)
        if key=="shift":
            label="3.3 V → 5 V" if flow=="right" else "5 V → 3.3 V"
            box(x+228,yy-1,128,24,"#FFF0D9",5)
            text(x+292,yy+2,label,15,color,bold=True,anchor="mt")
        text(x+400,yy,right,19,color)
    for i,line in enumerate(notes):
        text(x+21,y+56+len(rows)*28+9+i*23,line,17,MUTED)

box(0,-30,W,157,"#122941",0)
text(33,27,"LubanCat 2N · RK3568 外设接线图",43,"#FFFFFF",True)
text(34,86,"V3R0 复核版 · 含 USB 手柄、DP-628 和 SATA SSD · J14 40Pin 物理脚号   /   左侧是板端或电源，右侧是模块   /   箭头表示信号方向",22,"#CFE4F5")
box(28,148,455,1018,"#FFFFFF")
text(48,167,"J14 排针 · 1 至 40",28,bold=True)
text(48,207,"按板上 Pin 1 标记定位，再沿排针数脚",18,MUTED)
text(141,245,"奇数列",17,MUTED,anchor="mt")
text(371,245,"偶数列",17,MUTED,anchor="mt")
pins = {
1:("3.3 V","p"),2:("5 V","p"),3:("颜色 SDA","e"),4:("5 V","p"),
5:("颜色 SCL","e"),6:("GND","g"),7:("霍尔 D0","n"),8:("指纹 · 板 TX","n"),
9:("GND","g"),10:("指纹 · 板 RX","n"),11:("颜色 INT","e"),12:("超声波 Trig","n"),
13:("颜色 LED","e"),14:("GND","g"),15:("DHT11 DATA","e"),16:("北斗 · 板 TX","n"),
17:("3.3 V","p"),18:("北斗 · 板 RX","n"),19:("RGB DIN","n"),20:("GND","g"),
21:("打印 · 板 TX","n"),23:("红外发射 PWM","n"),24:("打印 · 板 RX","n"),25:("GND","g"),27:("六轴 SDA","e"),28:("六轴 SCL","e"),30:("GND","g"),
31:("红外接收 S","n"),32:("超声波 Echo","n"),33:("舵机 PWM","e"),34:("GND","g"),35:("NFC · 板 TX","n"),37:("NFC · 板 RX","n"),39:("GND","g"),
}
palette={"p":("#FBEAE6",PWR),"g":("#EAF0F4",GND),"e":("#E2EFE6","#236247"),
         "n":("#E3EFF9",BLUE),"none":("#F1F4F6","#556678")}
for row in range(20):
    for col in range(2):
        pin=2*row+col+1
        label,kind=pins.get(pin,("—","none"))
        fill,color=palette[kind]
        x,y=47+col*217,271+row*38
        box(x,y,198,33,fill,6)
        text(x+11,y+7,f"{pin:02}",17,color,True)
        text(x+48,y+7,label,17,color)
text(49,1045,"绿色  已有功能       蓝色  本次新增",18,MUTED)
text(49,1076,"3.3 V：1 / 17     5 V：2 / 4",16,MUTED)
text(49,1107,"箭头旁的橙色框表示要加电平转换。",17,SHIFT)
text(49,1135,"空白位置只表示本图未分配。",16,MUTED)

box(28,1184,455,237,"#FFFFFF")
text(48,1200,"HX1838 黑板 · 红外接收",25,bold=True)
text(49,1240,"J14 17   3.3 V       →   中脚  +",21,PWR)
text(49,1272,"J14 30   GND         ─   右脚  −",21,GND)
text(49,1304,"J14 31   红外输入   ←   左脚  S",21,BLUE)
text(49,1347,"元件面朝自己、排针朝上，按丝印确认。",17,MUTED)
text(49,1376,"5 V 供电时，S 先降至 3.3 V 再接 31。",17,SHIFT)

A,B=503,1165
Y=[148,407,666,925]
card(A,Y[0],"AS608 指纹 · UART3",[
("J14 17 · 3.3 V","红 Vi ＋ 绿 Vt","none","power"),("J14 GND","黑 GND","none","ground"),
("J14 10 · RX","黄 TX","left","signal"),("J14 8 · TX","白 RX","right","signal")],
["蓝 WAK 留空 · 57600 8N1 · 电源用 3.3 V"])
card(B,Y[0],"AT6668B 北斗 · UART8",[
("5 V 电源","VCC","none","power"),("J14 GND","GND","none","ground"),
("J14 18 · RX","TXD","left","signal"),("J14 16 · TX","RXD（可选）","right","signal")],
["先接 TXD 读定位 · 115200 8N1", "ON/OFF、1PPS 初测留空 · 串口为 3.3 V"])
card(A,Y[1],"3144E 霍尔 · 数字输入",[
("5 V 电源","VCC","none","power"),("J14 GND","GND","none","ground"),
("J14 7 · GPIO 输入","D0","left","shift")],
["A0 留空 · 磁铁触发时 D0 为低电平"])
card(B,Y[1],"HC-SR04 超声波 · 触发与回波",[
("5 V 电源","VCC","none","power"),("J14 GND","GND","none","ground"),
("J14 12 · GPIO 输出","Trig","right","signal"),
("J14 32 · GPIO 输入","Echo","left","shift")],
["Echo 必须先降到 3.3 V 再接第 32 脚", "Trig 先接 3.3 V，模块不响应时再加升压"])
card(A,Y[2],"PN532 NFC · UART7（实物四针口）",[
("3.3 V 电源","VCC","none","power"),("J14 GND","GND","none","ground"),
("J14 37 · RX","SDA · 模块 TX","left","signal"),
("J14 35 · TX","SCL · 模块 RX","right","signal")],
["断电拨码：HSU = 0 / 0（两位均 OFF）", "使用侧面四针口，上方八针留空"])
card(B,Y[2],"三线 RGB 灯带 · SPI3 MOSI",[
("独立 5 V 电源","红 VCC","none","power"),("独立电源地 ＋ 板地","黑 GND","none","ground"),
("J14 19 · MOSI","黄 DIN（输入端）","right","shift")],
["74AHCT125 用 5 V 供电，OE 低电平使能",
 "接 DIN 输入端 · 灯珠时序到货时核对"])
card(A,Y[3],"4014 喇叭 · J16 SPK",[
("J16 1 · SPKP_OUT","扬声器 ＋","none","spk"),("J16 2 · SPKN_OUT","扬声器 −","none","spk")],
["建议 8 Ω / 2 W · 两端均不要接地",
 "板端 PH 2.0 mm 两针，喇叭线 2.54 mm，需转接"])
card(B,Y[3],"现有外设 · 保留原接线",[
("J14 3 / 5","颜色 SDA / SCL","none","signal"),
("J14 11 / 13","颜色 INT / LED","none","signal"),
("J14 15","DHT11 DATA","none","signal"),
("J14 33","舵机 PWM 信号","right","signal")],
["舵机按实物额定电压独立供电，接板地共地", "DHT11 与 I²C 信号上拉使用 3.3 V"])

card(A,1184,"MPU-6050 / 6500 六轴 · I²C5",[
("J14 27 · SDA","模块 SDA","none","signal"),("J14 28 · SCL","模块 SCL","none","signal"),
("3.3 V","模块 VCC","none","power"),("J14 GND","模块 GND","none","ground")],
["AD0 默认下拉为 0x68 · INT / XDA / XCL 初测留空",
 "SDA / SCL 上拉到 3.3 V，颜色传感器独用 I²C3"])
card(B,1184,"DP-628 热敏打印 · UART9_M1",[
("外部稳压 5 V","TTL 座 VH","none","power"),
("电源负极 ＋ J14 6","TTL 座 GND","none","ground"),
("J14 21 · 板 TX","TTL 座 RX","right","signal"),
("J14 24 · 板 RX","TTL 座 TX","left","signal")],
["空闲 TX 实测 3.3 V · 9600 8N1 · 留空 DTR 和 USB",
 "电源额定至少 3 A · USB 替代接法见接线复核说明"])
box(28,1449,1776,136,"#DCEAF6")
text(49,1466,"电源接法",24,bold=True)
text(49,1503,"小模块的 5 V 可从一组有余量的电源分接。用外部 5 V 时，地线与开发板相连，外部 5 V 正端和 J14 的 5 V 正端保持分开。",20)
text(49,1539,"断电接线。地脚可用 6 / 9 / 14 / 20 / 25 / 30 / 34 / 39。电源轨和地可分接，两组 I²C 信号按图分别接线。",20)
box(28,1604,455,208,"#FFFFFF")
text(48,1620,"两脚红外发射管 · 2N3904 驱动",23,bold=True)
text(49,1660,"J14 17（3.3 V）→ 330 Ω → 灯长脚 A",19,PWR)
text(49,1691,"灯短脚 K → 三极管 C（集电极）",19)
text(49,1722,"J14 23 → 2.2 kΩ → 三极管 B（基极）",19,BLUE)
text(49,1753,"三极管 E（发射极）→ J14 30（地）",19,GND)
text(49,1785,"剪过脚用二极管档确认正负极。",16,MUTED)
card(A,1604,"铭瑄 2.5 英寸 SATA SSD",[
("板端 SATA 7 针","SSD 窄口 · 数据","none","signal"),
("板端 J4 · 转接线","SSD 宽口 · 15 针电源","none","power")],
["J4：1 为 5 V，2 / 3 为 GND，4 为 12 V（按板端脚号）",
 "此盘额定 5 V / 1 A，通电前核对转接线的 5 V 和地",
 "12 V 不得接入硬盘的 5 V 触点"],h=208)
card(B,1604,"2.4 GHz USB 无线手柄",[
("板端 USB Host","手柄配套 USB 接收器","none","signal")],
["接收器插 USB，手柄与接收器配对",
 "Qt 游戏 → FC 游戏库，选择支持双人的游戏",
 "两个独立手柄输入设备分别进入 P1、P2"],h=208)
out = Path(__file__).with_name("项目接线图.png")
im.save(out, optimize=True)
