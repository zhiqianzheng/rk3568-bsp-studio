"""用现有小雅模型在开发机生成外设播报词库。参数为模型目录。"""
from pathlib import Path
import sys
import tempfile
import zipfile
import numpy as np
import sherpa_onnx as so

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sensor_speech import BANK, INTRO, RATE, spoken, tokens
from speech_onset import mark_sentences, write_lexicon

examples = list(INTRO) + [
    "当前温度23度，相对湿度百分之45。六轴模块测到的合加速度约为1.03倍重力，角速度约每秒23度。",
    "霍尔输入现在为低电平，折算转速约每分钟15转。霍尔输入现在为高电平，采样期间没有测出转速。",
    "北斗已经定位，纬度1，经度2。北斗正在搜星，本次报文有5颗卫星参与定位。",
    "最近一次超声波测距是20厘米。指纹库里有1枚指纹。",
    "这次没有有效读数的项目是，温湿度、颜色、六轴、霍尔、北斗、超声波、指纹。",
    "舵机正在驱动。舵机已停止驱动。已发现打印接口。未发现打印接口。",
    "摄像头驱动已就绪。摄像头驱动未就绪。系统识别到了游戏手柄。目前没有识别到游戏手柄。",
    "已识别到板载硬盘接口上的硬盘。目前没有识别到板载硬盘接口上的硬盘。",
    "总光强读数为23。音量百分之80。",
]
examples.extend("颜色传感器检测到" + v for v in
                ("当前没有测到明显的光", "红光分量最高", "绿光分量最高", "蓝光分量最高", "最强的两个颜色分量很接近"))
examples.extend("灯带当前指令为" + v for v in
                ("关灯", "常亮", "彩虹流动", "蓝色呼吸", "流星拖尾", "往返扫描", "剧院追逐", "星光闪烁", "颜色轮转"))
examples.extend("音频输出为" + v for v in
                ("蓝牙", "板载扬声器", "耳机", "检测中", "耳机检测异常", "蓝牙连接中…", "蓝牙未连接，请点蓝牙重试", "蓝牙输出失败，请点蓝牙重试"))
vocab = {t for line in examples for t in tokens(line)} - set("。、，")
# 高频量程预先按整句合成；其他读数由板端使用相同文本即时生成。
common = [f"气温是{n}摄氏度。" for n in range(-5, 46)]
common += [f"相对湿度是百分之{n}。" for n in range(101)]
common += [f"加速度约为{n / 100:.2f}倍标准重力。" for n in range(95, 106)]
common += [f"角速度约为每秒{n}度。" for n in range(16)]
common += [f"音量百分之{n}。" for n in range(0, 101, 5)]
vocab.update(map(spoken, common))
model = Path(sys.argv[1])
lexicon_dir = tempfile.TemporaryDirectory()
lexicon = Path(lexicon_dir.name) / "lexicon.txt"
write_lexicon(model/"lexicon.txt", lexicon)
vits = so.OfflineTtsVitsModelConfig(model=str(next(model.glob("*.onnx"))),
                                   lexicon=str(lexicon), tokens=str(model/"tokens.txt"))
tts = so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(vits=vits,num_threads=2)))
with zipfile.ZipFile(BANK.with_suffix(".tmp"), "w", compression=zipfile.ZIP_DEFLATED) as out:
    for word in sorted(vocab):
        text = mark_sentences(word)
        audio = tts.generate(text, speed=0.90 if word.startswith("加速度约为") else 0.93)
        assert audio.sample_rate == RATE, audio.sample_rate
        samples = np.asarray(audio.samples)
        if len(word) == 1:
            candidates = [samples] + [np.asarray(tts.generate(text, speed=0.93).samples) for _ in range(5)]
            samples = max(candidates, key=lambda a: np.sum(a*a))
            peak = np.max(np.abs(samples))
            samples = samples * min(12, .32 / max(.001, peak))
        voiced = np.flatnonzero(np.abs(samples) > .004)
        assert len(voiced), word
        # 保留完整起音，轻声辅音可能远低于检测阈值。
        samples = samples[:voiced[-1] + RATE // 25]
        out.writestr(word, (samples.clip(-1,1)*32767).astype("<i2").tobytes())
BANK.with_suffix(".tmp").replace(BANK)
lexicon_dir.cleanup()
