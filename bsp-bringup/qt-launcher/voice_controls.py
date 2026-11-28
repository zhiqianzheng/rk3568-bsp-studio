"""Codex actions backed by the same controllers as the touchscreen."""
import random

from header_peripherals import RgbStrip


def tool(name, description, properties, required=()):
    return dict(type="function", name=name, description=description,
                inputSchema=dict(type="object", properties=properties, required=list(required),
                                 additionalProperties=False))


def choices(*values):
    return dict(type="string", enum=list(values))


TOOLS = [
    tool("board_admin", "本机管理员命令：针对没有专用接口的系统、文件、驱动、设备节点和其他底层读写。本机管理员语音会话中直接执行，无需用户逐条确认；返回退出码和输出。非交互命令，单次最多35秒。",
         {"command": {"type":"string","maxLength":4096}, "reason":{"type":"string"}}, ["command","reason"]),
    tool("wallpaper", "列出图库或更换壁纸。未指定名字时换另一张，默认桌面。", {
        "target": choices("list", "desktop", "boot"), "name": {"type": "string"}}, ["target"]),
    tool("servo", "控制连续旋转舵机，可提前停止。可指定秒数，默认转动3秒。", {
        "motion": choices("forward", "reverse", "stop"),
        "seconds": {"type": "number", "minimum": 0.1, "maximum": 60}}, ["motion"]),
    tool("rgb", "设置RGB灯带颜色、亮度、动态光效或关灯。黑色表示关灯。", {
        "color": {"type": "array", "minItems": 3, "maxItems": 3,
                  "items": {"type": "integer", "minimum": 0, "maximum": 255}},
        "effect": choices(*RgbStrip.EFFECTS),
        "brightness": {"type": "integer", "minimum": 1, "maximum": 50}}),
    tool("music", "在后台启动落雪、搜索并播放歌名、切歌或退出。", {
        "action": choices("open", "play", "next", "previous", "close"),
        "song": {"type": "string", "maxLength": 200}}, ["action"]),
    tool("volume", "调整板子的音量（百分比）。", {
        "percent": {"type": "integer", "minimum": 0, "maximum": 100}}, ["percent"]),
]


class VoiceControls:
    def __init__(self, wallpapers, servo, strip, audio, player):
        self.wallpapers, self.motor, self.strip = wallpapers, servo, strip
        self.audio, self.player = audio, player
        self.previous = {}

    def execute(self, name, args):
        actions = {"wallpaper": self.wallpaper, "servo": self.servo, "rgb": self.rgb,
                   "music": self.music, "volume": self.volume}
        try:
            return actions[name](**args), True
        except (KeyError, ValueError, TypeError, RuntimeError, OSError) as error:
            return str(error), False

    def wallpaper(self, target, name=""):
        self.wallpapers.refresh_gallery()
        names = list(self.wallpapers.presets)
        if target == "list":
            return names
        if target not in ("desktop", "boot"):
            raise ValueError("未知壁纸目标")
        if not name and names:
            name = random.choice([n for n in names if n != self.previous.get(target)] or names)
        if name not in names and name != "默认":
            raise ValueError("图库中没有该图片：" + "、".join(names))
        self.wallpapers.apply(target == "boot", name)
        if self.wallpapers.note not in ("桌面背景已更新", "开机画面已保存，下次启动生效"):
            raise RuntimeError(self.wallpapers.note)
        self.previous[target] = name
        return [self.wallpapers.note, name]

    def servo(self, motion, seconds=3):
        if motion not in ("stop", "forward", "reverse") or type(seconds) not in (int, float) or not 0.1 <= seconds <= 60:
            raise ValueError("方向无效或时长超出 0.1 至 60 秒")
        self.motor.stop_servo()
        if self.motor.servo_status != "PWM off":
            raise RuntimeError(self.motor.servo_status)
        if motion == "stop":
            return "PWM 已停止"
        self.motor.start_turn(-1 if motion == "reverse" else 1, seconds)
        if not self.motor.servo_on:
            raise RuntimeError(self.motor.servo_status)
        return {"PWM": motion, "自动停止秒数": seconds}

    def rgb(self, color=None, effect=None, brightness=None):
        if color is None and effect is None and brightness is None:
            raise ValueError("请指定颜色、灯效或亮度")
        if effect is not None and (effect not in self.strip.effects or color is not None):
            raise ValueError("请选择一种有效灯效，或单独指定颜色")
        if color is not None and (not isinstance(color,list) or len(color)!=3 or
                                  any(type(v) is not int or not 0 <= v <= 255 for v in color)):
            raise ValueError("RGB 需要三个 0 至 255 的整数")
        if brightness is not None:
            if type(brightness) is not int or not 1 <= brightness <= 50:
                raise ValueError("亮度范围为 1% 至 50%")
            self.strip.set_brightness(brightness)
        if color is not None:
            self.strip.set_color(*color)
            self.strip.changed.emit()
        elif effect is not None:
            self.strip.set_effect(effect)
        if self.strip.message.startswith("发送失败"):
            raise RuntimeError(self.strip.message)
        return self.strip.state

    def volume(self, percent):
        if type(percent) is not int or not 0 <= percent <= 100:
            raise ValueError("音量范围为 0 至 100")
        self.audio.setVolume(percent)
        return {"音量": self.audio.volume}

    def music(self, action, song=""):
        if action == "close":
            self.player.stop()
            return "落雪已关闭"
        if action not in ("open", "play", "next", "previous"):
            raise ValueError("未知播放操作")
        if action == "play" and (not isinstance(song,str) or not 1 <= len(song.strip()) <= 200):
            raise ValueError("需要指定歌名")
        if action == "play":
            self.player.play_song(song.strip())
            return {"歌名": song, "状态": "已提交后台点播，实际播放取决于检索结果和音源"}
        self.player.start("music")
        if not self.player.running:
            raise RuntimeError(self.player.status)
        self.player.foreground(False)
        if action != "open":
            self.player.eventInput("key", "ctrl+Right" if action == "next" else "ctrl+Left")
        return "已向后台落雪发送操作"
