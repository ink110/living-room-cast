"""只在临时 HOME 运行安装程序，原生入口调用测试替身，无需启动浏览器。"""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = "local.ink.livingroomcast"
EXTENSION = "hmgbeocpmccioljppjpblplaepnpjfeo"
SERVICES = (
    "native_host",
    "main",
    "renderer",
    "smartshare",
    "encoder_params",
    "stream",
    "kodi_stream",
)


class Installer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name).resolve()
        self.home = self.temp / "模拟 HOME"
        self.home.mkdir()
        self.env = {
            "HOME": str(self.home),
            "PATH": "/usr/bin:/bin",
            "LC_ALL": "en_US.UTF-8",
        }
        self.app = self.home / "Applications/客厅投屏助手"
        self.chrome = self.home / "Library/Application Support/Google/Chrome"
        self.register = self.chrome / "NativeMessagingHosts" / (HOST + ".json")
        self.source = self.temp / "解压目录 1"
        self.command = self.source / "scripts/install-chrome.command"
        self.command.parent.mkdir(parents=True)
        shutil.copy2(ROOT / "scripts" / self.command.name, self.command)
        self.ext = self.source / "chrome"
        shutil.copytree(ROOT / "chrome", self.ext)
        self.manifest = self.ext / "manifest.json"
        manifest = json.loads(self.manifest.read_bytes())
        self.worker = manifest["background"]["service_worker"]
        (self.ext / self.worker).write_text("// v1")
        (self.ext / ".DS_Store").write_bytes(b"skip")
        (self.ext / "assets").mkdir()
        (self.ext / "assets/icon.png").write_bytes(b"fake icon")
        src = self.source / "src"
        src.mkdir()
        for name in SERVICES:
            (src / (name + ".py")).write_text("# mock\n")
        (src / "native_host.py").write_text(
            "import json, os, sys\n"
            "print(json.dumps([os.getcwd(), sys.argv[1:], "
            "sys.flags.ignore_environment, sys.flags.no_user_site, "
            "sys.dont_write_bytecode]))\n"
        )
        (src / "unrelated.py").touch()
        (src / "receiver.json").write_text('{"device": "local-only"}')

    def run_command(self, *args, success=True):
        result = subprocess.run(
            [str(self.command), *args],
            check=False,
            cwd=self.temp,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(
            result.returncode == 0, success, result.stderr or result.stdout
        )
        return result

    def test_install_run_repeat_uninstall(self):
        self.chrome.mkdir(parents=True)
        prefs = self.chrome / "Preferences"
        prefs.write_bytes(b"keep")
        self.run_command()
        entry = self.app / "服务/start.sh"
        manifest = json.loads(self.register.read_bytes())
        self.assertEqual(manifest["name"], HOST)
        self.assertEqual(manifest["type"], "stdio")
        self.assertEqual(manifest["path"], str(entry))
        origin = f"chrome-extension://{EXTENSION}/"
        self.assertEqual(manifest["allowed_origins"], [origin])
        self.assertEqual(
            {p.name for p in entry.parent.iterdir()},
            {"start.sh"} | {f"{name}.py" for name in SERVICES},
        )
        self.assertFalse((self.app / "扩展/.DS_Store").exists())
        self.assertTrue((self.app / "扩展/assets/icon.png").is_file())
        self.assertEqual(
            json.loads(
                subprocess.check_output(
                    [str(entry), origin, "额外 参数"],
                    cwd=self.temp,
                    env=self.env,
                    timeout=15,
                )
            ),
            [str(entry.parent), [origin, "额外 参数"], 1, 1, True],
        )
        before = self.register.stat().st_mtime_ns
        self.run_command()
        self.assertEqual(before, self.register.stat().st_mtime_ns)
        self.run_command("--uninstall")
        self.run_command("--uninstall")
        self.assertFalse(self.app.exists())
        self.assertFalse(self.register.exists())
        self.assertEqual(prefs.read_bytes(), b"keep")

    def test_download_layout(self):
        wrapper = self.temp / "下载 解压"
        wrapper.mkdir()
        shutil.move(self.command, wrapper / "安装一键投屏.command")
        self.command = wrapper / "安装一键投屏.command"
        self.source.rename(wrapper / "组件")
        self.run_command()
        self.assertTrue((self.app / "扩展/studio.js").is_file())
        self.assertTrue((self.app / "服务/smartshare.py").is_file())
        self.assertFalse((self.app / "服务/receiver.json").exists())
        self.assertNotIn(b"receiver.json", (self.app / ".install.json").read_bytes())
        self.run_command("--uninstall")
        self.assertFalse(self.register.exists())

    def test_incomplete_upgrade_leaves_working_version_in_place(self):
        self.run_command()
        (self.ext / self.worker).write_text("// v2")
        for name in (
            "studio.js",
            "player.js",
            "settings.css",
            "studio.html",
            "settings.js",
        ):
            path = self.ext / name
            original = path.read_bytes()
            path.unlink()
            self.run_command(success=False)
            self.assertEqual((self.app / "扩展" / name).read_bytes(), original)
            self.assertEqual((self.app / "扩展" / self.worker).read_text(), "// v1")
            path.write_bytes(original)
        for name in ("smartshare.py", "native_host.py"):
            src = self.source / "src" / name
            original = src.read_bytes()
            src.unlink()
            self.run_command(success=False)
            src.write_bytes(b"")
            self.run_command(success=False)
            self.assertEqual((self.app / "服务" / name).read_bytes(), original)
            self.assertEqual((self.app / "扩展" / self.worker).read_text(), "// v1")
            src.write_bytes(original)

    def test_upgrade_and_rollback(self):
        self.run_command()
        self.run_command("--rollback", success=False)
        (self.ext / self.worker).write_text("// v2")
        (self.source / "src/smartshare.py").write_text("# v2")
        (self.ext / "assets/icon.png").unlink()
        (self.ext / "new.js").touch()
        self.run_command()
        self.run_command()
        installed = self.app / "扩展"
        self.assertEqual((self.app / "服务/smartshare.py").read_text(), "# v2")
        self.assertEqual((installed / self.worker).read_text(), "// v2")
        self.assertFalse((installed / "assets/icon.png").exists())
        self.run_command("--rollback")
        self.assertEqual((self.app / "服务/smartshare.py").read_text(), "# mock\n")
        self.assertEqual((installed / self.worker).read_text(), "// v1")
        self.assertTrue((installed / "assets/icon.png").is_file())
        self.assertFalse((installed / "new.js").exists())

    def test_rollback_to_version_before_smartshare(self):
        self.run_command()
        # 模拟旧版安装记录和文件，旧版尚未提供 smartshare 模块。
        state_path = self.app / ".install.json"
        state = json.loads(state_path.read_bytes())
        del state["files"]["服务/smartshare.py"]
        state_path.write_text(json.dumps(state))
        module = self.app / "服务/smartshare.py"
        module.unlink()
        config = self.home / "Library/Application Support/LivingRoomCast/receiver.json"
        config.parent.mkdir(parents=True)
        config.write_bytes(b"keep")
        (self.ext / self.worker).write_text("// v2")
        self.run_command()
        self.assertTrue(module.is_file())
        self.run_command("--rollback")
        self.assertFalse(module.exists())
        self.assertEqual((self.app / "扩展" / self.worker).read_text(), "// v1")
        self.run_command("--rollback")
        self.assertTrue(module.is_file())
        self.run_command("--uninstall")
        self.assertFalse(module.exists())
        self.assertEqual(config.read_bytes(), b"keep")

    def test_leave_unowned_files_and_edits_alone(self):
        self.run_command()
        added = self.app / "扩展/自己的笔记.txt"
        added.write_text("保留")
        edited = self.app / "服务/main.py"
        edited.write_text("本地修改")
        (self.ext / self.worker).write_text("// v2")
        self.run_command(success=False)
        self.assertEqual((self.app / "扩展" / self.worker).read_text(), "// v1")
        self.run_command("--uninstall")
        self.assertEqual(edited.read_text(), "本地修改")
        self.assertEqual(added.read_text(), "保留")
        self.assertFalse(self.register.exists())

    def test_do_not_replace_another_registration(self):
        self.register.parent.mkdir(parents=True)
        self.register.write_text("existing")
        self.run_command(success=False)
        self.run_command("--uninstall")
        self.assertEqual(self.register.read_text(), "existing")
        self.assertFalse(self.app.exists())

    def test_missing_source_leaves_installed_version_intact(self):
        self.run_command()
        registration = self.register.read_bytes()
        (self.ext / self.worker).unlink()
        self.run_command(success=False)
        self.assertEqual(self.register.read_bytes(), registration)
        self.assertEqual((self.app / "扩展" / self.worker).read_text(), "// v1")

    def test_reject_link_and_wrong_id(self):
        self.app.mkdir(parents=True)
        link = self.app / "扩展"
        link.symlink_to(self.temp, target_is_directory=True)
        self.run_command(success=False)
        self.assertFalse((self.temp / "manifest.json").exists())
        self.assertFalse(self.register.exists())
        link.unlink()
        data = json.loads(self.manifest.read_bytes())
        data["key"] = "AQID"
        self.manifest.write_text(json.dumps(data))
        self.run_command(success=False)
        self.assertFalse(self.register.exists())


if __name__ == "__main__":
    unittest.main()
