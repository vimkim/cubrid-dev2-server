import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_SKILLS = (
    "dev2-containers",
    "dev2-cpu-governor",
    "dev2-host-triage",
    "dev2-member-lifecycle",
    "dev2-network",
    "dev2-nvme",
)


class SyncSkillsTests(unittest.TestCase):
    def isolated_env(self, home: Path) -> dict[str, str]:
        env = os.environ.copy()
        env["HOME"] = str(home)
        for key in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "GEMINI_CONFIG_DIR"):
            env.pop(key, None)
        return env

    def test_dry_run_does_not_modify_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            proc = subprocess.run(
                ["just", "sync-skills", "--dry-run"],
                cwd=ROOT,
                env=self.isolated_env(home),
                stdin=subprocess.DEVNULL,
                text=True,
                capture_output=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            for skill in EXPECTED_SKILLS:
                self.assertIn(skill, proc.stdout)
            self.assertEqual(list(home.iterdir()), [])

    def test_sync_skills_installs_and_links_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = self.isolated_env(home)
            for _ in range(2):
                proc = subprocess.run(
                    ["just", "sync-skills"],
                    cwd=ROOT,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)

            agents_dir = home / ".agents" / "skills"
            claude_dir = home / ".claude" / "skills"
            codex_dir = home / ".codex" / "skills"
            agy_dir = home / ".gemini" / "config" / "skills"

            for skill in EXPECTED_SKILLS:
                installed = agents_dir / skill
                self.assertTrue((installed / "SKILL.md").is_file(), f"missing {installed / 'SKILL.md'}")

                claude_link = claude_dir / skill
                self.assertTrue(claude_link.is_symlink(), f"missing symlink {claude_link}")
                self.assertEqual(os.readlink(claude_link), f"../../.agents/skills/{skill}")
                self.assertEqual(claude_link.resolve(), installed.resolve())

                for link_dir in (codex_dir, agy_dir):
                    link_path = link_dir / skill
                    self.assertTrue(link_path.is_symlink(), f"missing symlink {link_path}")
                    self.assertEqual(os.readlink(link_path), str(installed))
                    self.assertEqual(link_path.resolve(), installed.resolve())

    def test_unknown_flag_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            proc = subprocess.run(
                [str(ROOT / "utils" / "sync-skills.sh"), "--bogus"],
                cwd=ROOT,
                env=self.isolated_env(home),
                stdin=subprocess.DEVNULL,
                text=True,
                capture_output=True,
            )
            self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
