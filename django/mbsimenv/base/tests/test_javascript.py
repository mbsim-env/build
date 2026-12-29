import shutil
import subprocess
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class JavaScriptLintTests(SimpleTestCase):
  def test_all_project_javascript_passes_eslint(self):
    eslint = shutil.which("eslint")
    if eslint is None:
      self.skipTest("eslint is not installed")

    repo_root = Path(settings.BASE_DIR).parents[1]
    js_files = sorted(Path(settings.BASE_DIR).glob("*/static/**/*.js"))
    self.assertTrue(js_files)

    result = subprocess.run(
      [eslint, "--config", str(repo_root / ".eslintrc.json"), *(str(path) for path in js_files)],
      cwd=repo_root,
      capture_output=True,
      text=True,
    )
    self.assertEqual(
      result.returncode,
      0,
      "eslint failed:\n"
      + (result.stdout or "")
      + (result.stderr or ""),
    )
