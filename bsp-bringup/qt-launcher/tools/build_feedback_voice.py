"""Render the board's fixed Mandarin prompts with a local Kokoro v1.1 Chinese model."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile
import wave
import zipfile

import numpy as np
import sherpa_onnx as so


# These spellings keep the bilingual voice from swallowing letters on the icons.
ICON_PRONUNCIATIONS = {
    "视觉与 AI": "视觉与诶艾", "AI 模型": "AI模型", "AI 生图": "AI生图",
    "RGB 灯带": "R G B，灯带", "USB 手柄": "U S B 手柄", "NFC 读卡": "N F C 读卡",
    "应用 OTA 升级": "应用 O T A 升级", "SATA 硬盘": "赛塔，硬盘",
    "Codex 管理员语音": "科德克斯管理员语音", "日期与时间": "日期，与时间",
}

CONTROL_PRONUNCIATIONS = {
    "Object detection": "目标检测", "Hand gestures": "手势识别", "Speech recognition": "语音识别",
    "Run sample": "运行示例", "Start live camera": "启动实时摄像头", "Stop live camera": "停止实时摄像头",
    "Cancel": "取消", "Ctrl+C": "中断命令", "Esc": "退出键", "Tab": "制表键",
}


def control_titles(folder):
    titles = set()
    for path in folder.glob("*.qml"):
        for line in path.read_text(encoding="utf-8").splitlines():
            match = re.search(r'\b(?:remoteLabel|label):\s*([^;\n}]+)', line)
            if match:
                titles.update(re.findall(r'"([^"]+)"', match[1]))
    titles.update("点动反转 停止 点动正转 按住反转 按住正转 降低亮度 提高亮度 增加 减少 输入歌名 输入消息 持卡人姓名 图片描述 城市名称 配对码 设备名称 返回 刷新 重试 电源 关机 重启 休眠 取消 确认 键盘 空格 退格 收起 大写 小写 符号 字母 数字 光标模式 游戏画面 设备详情 外设读数 天气预报 签到记录 历史记录 摄像头 切换为四环 切换为五环 公网访问 局域网访问".split())
    titles.update(("Wi-Fi 密码", "连接并保存", "播放器画面", "视频画面", "中 / EN"))
    titles.update("安装验收 实时水平仪 分压选型 色环读数 批次计件 分段秒表 星际突围 翻牌配对 熄灯谜阵 井字棋 开启热点（AP） 测试互联网 选择图片 重新扫描 默认 打开补光灯 关闭补光灯 光标上移 光标下移 光标左移 光标右移 完工记录 分段记录 交班记录 识别结果".split())
    titles.update("学习键 " + key for key in [*"0123456789", "OK", "星号", "井号", "向上", "向下", "向左", "向右"])
    return sorted({t for t in titles if t.strip() == t and len(t) > 1 and not t.isascii()}
                  | set(CONTROL_PRONUNCIATIONS) | set("黑棕红橙黄绿蓝紫灰白金银"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--controls", action="store_true", help="write the menu-control voice bank to OUTPUT")
    args = parser.parse_args()
    folder = args.model
    kokoro = so.OfflineTtsKokoroModelConfig(
        model=str(folder/"model.int8.onnx"), voices=str(folder/"voices.bin"),
        tokens=str(folder/"tokens.txt"), data_dir=str(folder/"espeak-ng-data"),
        dict_dir=str(folder/"dict"), lexicon=f"{folder}/lexicon-us-en.txt,{folder}/lexicon-zh.txt")
    engine = so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(kokoro=kokoro, num_threads=3)))
    home = Path(__file__).resolve().parents[1] / "Home.qml"
    titles = re.findall(r'\{\s*title:\s*"([^"]+)"', home.read_text(encoding="utf-8"))
    if not titles:
        parser.error("Home.qml contains no desktop titles")
    prompts = {"card.wav": "已经读到卡片", "unknown.wav": "发现一张新卡，请到签到簿登记姓名",
               "fingerprint.wav": "指纹识别成功", "ir-确认.wav": "确认", "ir-退出.wav": "退出"}
    for title in titles + ["任务管理器", "关闭", "语音播报"]:
        prompts[f"focus-{title}.wav"] = ICON_PRONUNCIATIONS.get(title, title)
    if args.controls:
        prompts = {title: CONTROL_PRONUNCIATIONS.get(title, title) for title in control_titles(home.parent)}
    dest = args.output.parent if args.controls else args.output
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        paths = {}
        for name, phrase in prompts.items():
            speed = 1.02 if args.controls or name.startswith("focus-") else 1.01
            if name == "fingerprint.wav":
                speed = .94
            speaker = 4 if name == "focus-终端.wav" else 3
            audio = engine.generate(phrase + "。", sid=speaker, speed=speed)
            raw = np.asarray(audio.samples, dtype="<f4").tobytes()
            converted = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(audio.sample_rate),
                                        "-ac", "1", "-i", "pipe:0", "-ar", "22050", "-f", "f32le", "pipe:1"],
                                       input=raw, capture_output=True, check=True)
            samples = np.frombuffer(converted.stdout, dtype="<f4")
            peak = np.max(np.abs(samples))
            if peak < .01:
                raise ValueError(f"Empty or quiet TTS output for {phrase}")
            last = np.flatnonzero(np.abs(samples) > .003 * peak)[-1]
            # Keep all of the initial consonant and a short tail after the final vowel.
            samples = samples[:last + 22050 // 8]
            pcm = np.rint(samples * .82 / peak * 32767).clip(-32768, 32767).astype("<i2")
            path = Path(tmp) / (str(len(paths)) + ".wav")
            paths[name] = path
            with wave.open(str(path), "wb") as out:
                out.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
                out.writeframes(pcm.tobytes())
        if args.controls:
            bank = Path(tmp) / "controls.zip"
            with zipfile.ZipFile(bank, "w", zipfile.ZIP_DEFLATED) as archive:
                for title, path in paths.items():
                    archive.write(path, title)
            bank.replace(args.output)
        else:
            for name, path in paths.items():
                path.replace(args.output / name)


if __name__ == "__main__":
    main()
