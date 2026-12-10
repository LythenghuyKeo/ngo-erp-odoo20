"""Exercise stacked-PR documentation checks against real disposable Git histories."""

import contextlib
import importlib.util
import io
import pathlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "check_docs", pathlib.Path(__file__).resolve().parents[1] / "check_docs.py"
)
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)


class TestStackedDocs(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = pathlib.Path(self.directory.name)
        self.patch_root = patch.object(checker, "ROOT", self.root)
        self.patch_root.start()
        self.addCleanup(self.patch_root.stop)
        self.git("init", "-q")
        self.git("config", "user.name", "Test User")
        self.git("config", "user.email", "test@example.invalid")
        self.write("addons/example/old.py", "old = True\n")
        self.write("addons/example/new.py", "new = False\n")
        self.write("addons/example/unrelated.py", "unrelated = True\n")
        self.log_path = "docs/daily/test/2026-11-22.md"
        self.write(self.log_path, self.log(["addons/example/old.py"]))
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.root, check=True, capture_output=True, text=True
        ).stdout

    def write(self, name, text):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def log(self, paths):
        entries = "\n".join(f"- M `{path}` +1/-0" for path in paths)
        return f"{checker.START}\n### Changed files\n{entries}\n{checker.END}\n"

    def check(self):
        output = io.StringIO()
        with patch("sys.argv", ["check_docs", "--base", self.base]):
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                result = checker.main()
        return result, output.getvalue()

    def test_daily_log_when_entries_inherited_from_base_accepts_history(self):
        self.write("addons/example/new.py", "new = True\n")
        self.write(self.log_path, self.log(["addons/example/old.py", "addons/example/new.py"]))
        self.assertEqual(self.check()[0], 0)

    def test_daily_log_when_new_entry_unrelated_to_diff_rejects(self):
        self.write(
            self.log_path, self.log(["addons/example/old.py", "addons/example/unrelated.py"])
        )
        result, message = self.check()
        self.assertEqual(result, 1)
        self.assertIn("unrelated.py`, which is not changed here", message)

    def test_daily_log_when_new_file_lists_unchanged_path_rejects(self):
        self.write("docs/daily/test/2026-11-23.md", self.log(["addons/example/old.py"]))
        result, message = self.check()
        self.assertEqual(result, 1)
        self.assertIn("old.py`, which is not changed here", message)

    def test_code_when_changed_without_documentation_rejects(self):
        self.write("addons/example/new.py", "new = True\n")
        result, message = self.check()
        self.assertEqual(result, 1)
        self.assertIn("new.py` changed but no daily log or task record mentions it", message)


if __name__ == "__main__":
    unittest.main()
