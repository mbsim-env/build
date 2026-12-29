import shutil
import subprocess
from pathlib import Path

from django.conf import settings
from django.template.loader import get_template
from django.test import SimpleTestCase


class TemplateCompilationTests(SimpleTestCase):
  def test_all_project_templates_compile(self):
    templates = []
    for path in sorted(Path(settings.BASE_DIR).glob("*/templates/**/*.html")):
      parts = path.parts
      template_name = Path(*parts[parts.index("templates") + 1:]).as_posix()
      templates.append(template_name)

    self.assertTrue(templates)
    for template_name in templates:
      with self.subTest(template=template_name):
        # get_template raises TemplateSyntaxError for invalid template syntax
        # (including unmatched blocks and invalid tags).
        self.assertIsNotNone(get_template(template_name))

  def test_all_project_templates_pass_djlint(self):
    djlint = shutil.which("djlint")
    if djlint is None:
      self.skipTest("djlint is not installed")

    repo_root = Path(settings.BASE_DIR).parents[1]
    template_dirs = sorted(
      path for path in Path(settings.BASE_DIR).glob("*/templates") if path.is_dir()
    )
    self.assertTrue(template_dirs)

    result = subprocess.run(
      [djlint, *(str(path) for path in template_dirs), "--lint"],
      cwd=repo_root,
      capture_output=True,
      text=True,
    )
    self.assertEqual(
      result.returncode,
      0,
      "djlint failed:\n"
      + (result.stdout or "")
      + (result.stderr or ""),
    )
