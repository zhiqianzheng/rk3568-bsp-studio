"""按本次采样值拼接本地普通话语音；词库存放 16 位单声道 PCM。"""
from functools import lru_cache
from pathlib import Path
import re
import wave
import zipfile

RATE = 22050
BANK = Path(__file__).with_name("sensor-voice.zip")
INTRO = ("我来看看外设。刷卡器已经就绪，正在读取其他传感器。",
         "我来看看外设。刷卡器还没有应答，正在读取其他传感器。")
DIGITS = "零一二三四五六七八九"
PARTS = re.compile(r"(-?\d+(?:\.\d+)?|[，。、])")


def small(n):
    if n < 10:
        return DIGITS[n]
    tens, ones = divmod(n, 10)
    return (DIGITS[tens] if tens > 1 else "") + "十" + (DIGITS[ones] if ones else "")


def integer(n):
    if n < 100:
        return [small(n)]
    for scale, word in ((100000000, "亿"), (10000, "万"), (1000, "千"), (100, "百")):
        if n >= scale:
            lead, rest = divmod(n, scale)
            tail = (["零"] if rest < scale // 10 else []) + integer(rest) if rest else []
            if 10 <= rest < 20:
                tail.insert(len(tail)-1, "一")
            return integer(lead) + [word] + tail


def tokens(text):
    for part in filter(None, PARTS.split(text)):
        if part[0] in "-0123456789":
            if part.startswith("-"):
                yield "负"
            whole, _, fraction = part.lstrip("-").partition(".")
            yield from integer(int(whole))
            if fraction:
                yield "点"
                yield from (DIGITS[int(d)] for d in fraction)
        else:
            yield part


@lru_cache(maxsize=1)
def bank():
    return zipfile.ZipFile(BANK)


@lru_cache(maxsize=64)
def pcm(token):
    pauses = {"，": 150, "。": 270, "、": 90}
    if token in pauses:
        return bytes(2 * (RATE * pauses[token] // 1000))
    return bank().read(token)


def spoken(text):
    """把小数、负数和整数写成普通话，保留测量精度及小数点后的零。"""
    return "".join(tokens(text))


def numeric(text):
    return bool(re.search(r"[0-9]", text))


def available(text):
    if numeric(text):
        return spoken(text) in bank().NameToInfo
    return all(part in "，。、" or part in bank().NameToInfo for part in tokens(text))


def render(text, target):
    # 数值和单位在同一句中合成，禁止回退到逐字拼接数字音频。
    data = pcm(spoken(text)) if numeric(text) else b"".join(map(pcm, tokens(text)))
    with wave.open(str(target), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        wav.writeframes(data)
