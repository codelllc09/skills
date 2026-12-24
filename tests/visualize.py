"""Check launcher behavior without downloading packages or starting a browser."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "visualize" / "scripts"))
import run


class Launcher(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.script = self.root / "test plot.py"
        self.script.write_text("import sys; sys.exit(17)")
        self.venv = self.root / ".venv"
        self.python = self.venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        self.python.parent.mkdir(parents=True)
        self.python.touch()

    def test_groups(self):
        cases = [
            (["figure", str(self.script), "--stats"], ["figure"], [str(self.script), "--stats"]),
            (["figure", "--stats", "--parquet", str(self.script)], ["figure", "stats", "parquet"], [str(self.script)]),
            (["png", "a page.html", "out.png", "3"], ["png"], [str(run.EXPORT_PNG), "a page.html", "out.png", "3"]),
            (["setup", "png", "stats"], ["png", "stats"], None),
        ]
        for args, groups, child in cases:
            with self.subTest(args=args), patch.object(run, "ROOT", self.root), \
                    patch.object(sys, "argv", ["run.py", "--offline", *args]), \
                    patch.dict(os.environ, PI_VIS_PY="", UV_PROJECT_ENVIRONMENT="other", PYTHONPATH="external"), \
                    patch("run.shutil.which", return_value="uv"), patch("run.subprocess.run") as call:
                call.return_value.returncode = 0
                self.assertEqual(run.main(), 0)
                sync = call.call_args_list[0]
                cmd = sync.args[0]
                self.assertEqual([cmd[i + 1] for i, a in enumerate(cmd) if a == "--extra"], groups)
                self.assertTrue({"--offline", "--frozen", "--inexact", "--no-build"} <= set(cmd))
                self.assertNotIn("--no-cache", cmd)
                self.assertEqual(sync.kwargs["env"]["UV_PROJECT_ENVIRONMENT"], str(self.venv))
                self.assertNotIn("PYTHONPATH", sync.kwargs["env"])
                self.assertEqual(call.call_count, 2 if child else 1)
                if child:
                    self.assertEqual(call.call_args.args[0], [str(self.python), *child])

    def test_uv_cache_depends_on_install_location(self):
        with patch.object(run, "ROOT", self.root), patch("run.shutil.which", return_value="uv"), \
                patch("run.subprocess.run") as call:
            call.return_value.returncode = 0
            run.prepare(["figure"], False)
            self.assertNotIn("--no-cache", call.call_args.args[0])
        home = self.root / "home"
        root = home / ".agents" / "skills" / "visualize"
        python = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        python.parent.mkdir(parents=True)
        python.touch()
        with patch.dict(os.environ, HOME=str(home), USERPROFILE=str(home)), \
                patch.object(run, "ROOT", root), patch("run.shutil.which", return_value="uv"), \
                patch("run.subprocess.run") as call:
            call.return_value.returncode = 0
            run.prepare(["figure"], False)
            self.assertIn("--no-cache", call.call_args.args[0])

    def test_explicit_interpreter_does_not_sync(self):
        with patch.dict(os.environ, PI_VIS_PY=sys.executable), \
                patch.object(sys, "argv", ["run.py", "figure", str(self.script)]), \
                patch("run.prepare", side_effect=AssertionError("unexpected sync")):
            self.assertEqual(run.main(), 17)


if __name__ == "__main__":
    unittest.main()
