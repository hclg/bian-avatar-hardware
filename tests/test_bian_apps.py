"""Use temporary installation directories only. No real programs are started."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import bian_apps
import bian_session


class TestAppLaunch(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(os.environ, {"ProgramFiles(x86)": folder.name, "ProgramFiles": ""})
        env.start()
        self.addCleanup(env.stop)
        start = patch.object(os, "startfile", create=True)
        self.startfile = start.start()
        self.addCleanup(start.stop)

    def install(self, relative):
        p = self.root / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.touch()
        return p

    def test_only_fixed_apps(self):
        for text in ("cmd", "powershell", "WeGame.exe", "../QQMusic", "QQ音乐安装包", "WeGame /unsafe"):
            self.assertIsNone(bian_apps.app_id(text))
        self.install("Tencent/QQMusic/QQMusic-unrelated/QQMusic.exe")
        self.assertEqual(bian_apps.launch("qqmusic")[1]["error"], "app_not_found")
        self.startfile.assert_not_called()

    def test_numeric_version_selection_and_feedback(self):
        self.install("Tencent/QQMusic/QQMusic9.9/QQMusic.exe")
        newest = self.install("Tencent/QQMusic/QQMusic10.1/QQMusic.exe")
        with patch.object(bian_apps, "_running", return_value=True):
            result = bian_apps.launch("qqmusic")[1]
        self.startfile.assert_called_once_with(str(newest), cwd=str(newest.parent))
        self.assertIn("正在运行", bian_apps.report("qqmusic", result))

    def test_no_false_confirmation(self):
        self.install("WeGame/wegame.exe")
        with patch.object(bian_apps, "_running", return_value=False), \
                patch.object(bian_apps.time, "monotonic", side_effect=[1, 4]):
            result = bian_apps.launch("wegame")[1]
        self.assertIn("还没确认", bian_apps.report("wegame", result))
        self.startfile.side_effect = PermissionError()
        self.assertEqual(bian_apps.launch("wegame")[1]["error"], "launch_failed")

    def test_desktop_and_voice_share_targets(self):
        for text, target in (("请帮我打开 QQ 音乐。", "qqmusic"), ("打开WeGame", "wegame")):
            pc = Mock(return_value=(404, {"ok": False, "error": "app_not_found"}))
            reply = bian_session.action(text, pc, None)
            pc.assert_called_once_with({"action": "open_app", "app": target})
            self.assertFalse(reply["ok"])
            self.assertIn("没找到", reply["reply"])
