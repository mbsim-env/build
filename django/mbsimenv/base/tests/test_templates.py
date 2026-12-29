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
      templates.append((template_name, path))

    self.assertTrue(templates)
    for template_name, path in templates:
      with self.subTest(template=template_name):
        # get_template raises TemplateSyntaxError for invalid template syntax
        # (including unmatched blocks and invalid tags).
        self.assertIsNotNone(get_template(template_name))
