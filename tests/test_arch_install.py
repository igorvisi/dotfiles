import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_COMMAND = """#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

command = Path(sys.argv[0]).name
args = sys.argv[1:]
node_status = int(os.environ["MOCK_NODE_STATUS"])

with open(os.environ["MOCK_PACKAGE_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps([command, *args]) + "\\n")

if command == "jq":
    assert args[:2] == ["-r", "--arg"]
    manifest = json.loads(Path(args[-1]).read_text())
    for package in manifest[args[3]].get(args[6], []):
        print(package)
elif command == "pacman":
    assert args == ["-T", "nodejs"]
    if node_status == 127:
        print("nodejs")
    elif node_status != 0:
        print("fixture: package database unavailable", file=sys.stderr)
    sys.exit(node_status)
elif command == "sudo":
    assert args[:4] == ["pacman", "-S", "--needed", "--noconfirm"]
    if node_status == 0 and "nodejs" in args[4:]:
        sys.exit("fixture: nodejs and nodejs-lts-jod are in conflict")
else:
    sys.exit(f"unexpected command: {command}")
"""


class ArchInstallTest(unittest.TestCase):
    def run_installer(self, node_status):
        with tempfile.TemporaryDirectory(prefix="dotfiles-arch-test-") as temporary:
            home = Path(temporary)
            tools = home / "bin"
            tools.mkdir()
            fixture = tools / "package-command"
            fixture.write_text(PACKAGE_COMMAND, encoding="utf-8")
            fixture.chmod(0o700)
            for command in ("sudo", "pacman", "jq", "yay", "git", "curl", "makepkg"):
                (tools / command).symlink_to(fixture.name)
            log = home / "packages.jsonl"
            env = {
                **os.environ,
                "HOME": str(home),
                "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
                "DOTFILES_CLI_ONLY": "1",
                "MOCK_NODE_STATUS": str(node_status),
                "MOCK_PACKAGE_LOG": str(log),
            }
            env.pop("BASH_ENV", None)
            result = subprocess.run(
                ["bash", str(ROOT / "script/install.arch.sh")],
                cwd=ROOT,
                env=env,
                input="n\n" * 50,
                capture_output=True,
                text=True,
                timeout=15,
            )
            calls = [json.loads(line) for line in log.read_text().splitlines()]
            transactions = [call[5:] for call in calls if call[:3] == ["sudo", "pacman", "-S"]]
            return result, calls, transactions

    def test_keeps_an_existing_node_provider(self):
        result, calls, transactions = self.run_installer(node_status=0)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(["pacman", "-T", "nodejs"], calls)
        self.assertIn("npm", transactions[1])
        self.assertNotIn("nodejs", transactions[1])

    def test_installs_node_when_no_package_provides_it(self):
        result, calls, transactions = self.run_installer(node_status=127)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(["pacman", "-T", "nodejs"], calls)
        self.assertIn("nodejs", transactions[1])
        self.assertIn("npm", transactions[1])

    def test_aborts_when_provider_check_fails(self):
        result, calls, transactions = self.run_installer(node_status=1)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(["pacman", "-T", "nodejs"], calls)
        self.assertEqual(transactions, [["git", "jq"]])
