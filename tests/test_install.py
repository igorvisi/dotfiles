import os
import runpy
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class InstallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        status = subprocess.check_output(
            ["git", "submodule", "status", "--recursive"], cwd=ROOT, text=True
        ).splitlines()
        if not status or any(not line.startswith(" ") for line in status):
            raise RuntimeError("Initialize the pinned submodules before running the tests.")

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="dotfiles-test-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)

    def install(self, *args, home=None):
        home = home or self.home
        env = {
            **os.environ,
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "GIT_ALLOW_PROTOCOL": "",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        return subprocess.run(
            [str(ROOT / "install"), *map(str, args)],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def create_file(self, relative_path, contents):
        path = self.home / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)
        return path

    def assert_success(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assert_link_to(self, relative_path, source, home=None):
        path = (home or self.home) / relative_path
        self.assertTrue(path.is_symlink(), path)
        self.assertEqual(path.resolve(), ROOT / source)

    def backups_for(self, path):
        return list(path.parent.glob(f"{path.name}.dotbot-backup.*"))

    def test_default_leaves_existing_ssh_file_untouched(self):
        ssh = self.create_file(".ssh/config", "# original SSH configuration\n")
        self.assertNotEqual(self.install("install.linux.yaml").returncode, 0)
        self.assertFalse(ssh.is_symlink())
        self.assertEqual(ssh.read_text(), "# original SSH configuration\n")
        self.assertEqual(self.backups_for(ssh), [])

    def test_default_leaves_existing_neovim_directory_untouched(self):
        marker = self.create_file(".config/nvim/local.lua", "-- original file\n")
        self.assertNotEqual(self.install("install.server.yaml").returncode, 0)
        self.assertFalse(marker.parent.is_symlink())
        self.assertEqual(marker.read_text(), "-- original file\n")
        self.assertEqual(self.backups_for(marker.parent), [])

    def test_replaces_only_requested_file_and_keeps_backup(self):
        ssh = self.create_file(".ssh/config", "# original SSH configuration\n")
        niri = self.create_file(".config/niri/local.kdl", "// unrelated file\n")
        command = ("--replace", ssh, "install.linux.yaml")
        self.assert_success(self.install(*command))
        self.assert_link_to(".ssh/config", "apps/ssh/linux.config")
        self.assertEqual(niri.read_text(), "// unrelated file\n")
        self.assertFalse((self.home / ".config/hypr").exists())
        self.assert_success(self.install(*command))
        backups = self.backups_for(ssh)
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), "# original SSH configuration\n")

    def test_replaces_nonempty_directory_with_backup(self):
        marker = self.create_file(".config/nvim/local.lua", "-- original file\n")
        self.assert_success(self.install("--replace", "~/.config/nvim", "install.server.yaml"))
        self.assert_link_to(".config/nvim", "apps/neovim")
        backups = self.backups_for(marker.parent)
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "local.lua").read_text(), "-- original file\n")

    def test_wrong_or_broken_symlink_is_preserved(self):
        for target in ("local-ssh", "missing"):
            with self.subTest(target=target):
                self.create_file(".ssh/local-ssh", "# unmanaged configuration\n")
                ssh = self.home / ".ssh/config"
                ssh.symlink_to(target)
                try:
                    self.assertNotEqual(self.install("install.linux.yaml").returncode, 0)
                    self.assertNotEqual(self.install("--replace", ssh, "install.linux.yaml").returncode, 0)
                    self.assertEqual(os.readlink(ssh), target)
                    self.assertEqual(self.backups_for(ssh), [])
                finally:
                    ssh.unlink()

    def test_refuses_unlisted_destination(self):
        other = self.create_file(".ssh/other", "# not in the manifest\n")
        self.assertNotEqual(self.install("--replace", other, "install.linux.yaml").returncode, 0)
        self.assertEqual(other.read_text(), "# not in the manifest\n")
        self.assertEqual(list((self.home / ".ssh").iterdir()), [other])
        self.assertFalse((self.home / ".config").exists())

    def test_refuses_to_replace_when_an_older_backup_exists(self):
        ssh = self.create_file(".ssh/config", "# new original\n")
        backup = self.create_file(".ssh/config.dotbot-backup.20000101-000000", "# older original\n")
        self.assertNotEqual(self.install("--replace", ssh, "install.linux.yaml").returncode, 0)
        self.assertFalse(ssh.is_symlink())
        self.assertEqual(ssh.read_text(), "# new original\n")
        self.assertEqual(backup.read_text(), "# older original\n")

    def test_refuses_nonregular_destination(self):
        ssh = self.home / ".ssh/config"
        ssh.parent.mkdir()
        os.mkfifo(ssh)
        self.assertNotEqual(self.install("--replace", ssh, "install.linux.yaml").returncode, 0)
        self.assertTrue(ssh.is_fifo())
        self.assertEqual(self.backups_for(ssh), [])

    def test_refuses_parent_symlink_into_the_repository(self):
        repo = self.home / "repository"
        fixture_script = repo / "script/replace-dotfile.py"
        fixture_script.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "script/replace-dotfile.py", fixture_script)
        validate = runpy.run_path(str(fixture_script))["validate_destination"]
        source = self.create_file("repository/config", "repository original\n")
        parent = self.home / "alias"
        parent.symlink_to(repo, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "resolves into"):
            validate(parent / "config", source)
        self.assertEqual(source.read_text(), "repository original\n")

    def test_profiles_link_into_an_empty_home_and_run_twice(self):
        for overlays, target, source in (
            (["install.yaml", "install.linux.yaml"], ".ssh/config", "apps/ssh/linux.config"),
            (["install.yaml", "install.macos.yaml"], ".ssh/config", "apps/ssh/mac.config"),
            (["install.yaml", "install.wsl.yaml"], ".config/nvim", "apps/neovim"),
            (["install.server.yaml"], ".config/nvim", "apps/neovim"),
        ):
            with self.subTest(profiles=overlays):
                profile_home = self.home / overlays[-1]
                profile_home.mkdir()
                for _ in range(2):
                    for manifest in overlays:
                        self.assert_success(self.install(manifest, home=profile_home))
                    self.assert_link_to(target, source, home=profile_home)
