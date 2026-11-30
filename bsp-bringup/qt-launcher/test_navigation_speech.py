from pathlib import Path
import re
import unittest
from unittest.mock import Mock
import wave

from PyQt5.QtCore import QCoreApplication

from announcements import Announcements


class NavigationSpeechTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.voice = Announcements(*([None] * 12), lambda: -1, None)
        self.addCleanup(self.voice.temp.cleanup)
        self.addCleanup(self.voice.shutdown)
        self.voice.next_phrase = Mock()

    def test_only_confirm_and_exit_have_key_prompts(self):
        for key in [*'0123456789↑↓←→*', 'OK', '#']:
            self.voice.infrared_key(key)
        self.assertEqual(list(self.voice.queue), [('infrared', '确认'), ('infrared', '退出')])

    def test_latest_move_discards_stale_navigation_and_keeps_other_reports(self):
        self.voice.submit('system', ['系统状态'])
        self.voice.desktop_focus('视觉与 AI')
        self.voice.desktop_focus('外设与环境')
        self.voice.infrared_key('OK')
        self.voice.desktop_focus('环境值守')
        self.voice.desktop_focus('红外遥控')
        self.voice.submit('card', ['签到成功'])
        self.assertEqual(list(self.voice.queue), [('card', '签到成功'), ('focus', '红外遥控'), ('system', '系统状态')])

    def test_focus_interrupts_playback_and_destination_respects_confirm(self):
        self.voice.stage = 'playback'
        self.voice.current_kind, self.voice.current_phrase = 'focus', '外设与环境'
        self.voice.desktop_focus('系统工具')
        self.voice.desktop_focus('外设与环境')
        self.assertEqual(self.voice.stage, '')
        self.assertEqual(list(self.voice.queue), [('focus', '外设与环境')])
        self.voice.infrared_key('#')
        self.voice.desktop_focus('环境值守', False)
        self.assertEqual(list(self.voice.queue), [('infrared', '退出'), ('focus', '环境值守')])
        self.voice.submit('card', ['签到成功'])
        self.voice.stop_infrared()
        self.assertEqual(list(self.voice.queue), [('card', '签到成功')])
        self.assertEqual(self.voice.stage, '')

    def test_mute_during_card_playback(self):
        self.voice.stage = 'playback'
        self.voice.current_kind = 'card'
        self.voice.desktop_focus('环境值守')
        self.voice.stop_infrared()
        self.assertEqual(self.voice.stage, 'playback')
        self.assertFalse(self.voice.queue)

    def test_fixed_prompts_are_available_with_native_audio_format(self):
        home = Path(__file__).with_name('Home.qml').read_text(encoding='utf-8')
        titles = re.findall(r'\{\s*title:\s*"([^"]+)"', home)
        self.assertIn('外设与环境', titles)
        jobs = [('focus', t) for t in titles + ['任务管理器', '关闭', '语音播报']]
        for job in jobs + [('infrared', '确认'), ('infrared', '退出')]:
            with self.subTest(job=job):
                path = self.voice.recorded(job)
                self.assertIsNotNone(path)
                with wave.open(path) as clip:
                    self.assertEqual((clip.getnchannels(), clip.getsampwidth(), clip.getframerate()), (1, 2, 22050))
                    self.assertGreater(clip.getnframes(), 0)
        self.assertIsNone(self.voice.recorded(('focus', '/tmp/command')))


if __name__ == '__main__':
    unittest.main()
