import hashlib
import io

from django.test import SimpleTestCase

import base.helper


class ExecutorHelperTests(SimpleTestCase):
  def test_parse_executor_valid(self):
    self.assertEqual(
      base.helper.parseExecutor("GITHUBACTION|https://example.invalid/run/1|Some | text"),
      ("GITHUBACTION", "https://example.invalid/run/1", "Some | text"),
    )

  def test_parse_executor_missing_parts_are_padded(self):
    self.assertEqual(base.helper.parseExecutor("ID"), ("ID", "", ""))
    self.assertEqual(base.helper.parseExecutor("ID|REF"), ("ID", "REF", ""))
    self.assertEqual(base.helper.parseExecutor(""), ("", "", ""))

  def test_parse_executor_none(self):
    self.assertEqual(base.helper.parseExecutor(None), ("", "", ""))

  def test_get_executor_id(self):
    self.assertEqual(base.helper.getExecutorID("GITHUBACTION|https://x.invalid|Text"), "GITHUBACTION")
    self.assertEqual(base.helper.getExecutorID(""), "")

  def test_get_executor_html_renders_safe_link(self):
    html = base.helper.getExecutorHTML(
      "GITHUBACTION|https://example.invalid/run?a=1&b=2|Build <1>"
    )
    self.assertIn('class="MBSIMENV_EXECUTOR_GITHUBACTION"', html)
    self.assertIn('href="https://example.invalid/run?a=1&amp;b=2"', html)
    self.assertIn("Build &lt;1&gt;", html)
    self.assertNotIn("<1>", html)

  def test_get_executor_html_drops_unsafe_reference(self):
    for ref in [
      "javascript:alert(1)",
      "data:text/html,hello",
      "relative/path",
      "https://example.invalid/\nnext",
      "https://example.invalid/\x00value",
    ]:
      with self.subTest(ref=ref):
        html = base.helper.getExecutorHTML("ID|" + ref + "|Text")
        self.assertNotIn(ref.split("\n")[0], html)
        self.assertIn('href=""', html)

  def test_get_executor_html_escapes_executor_id_and_text(self):
    html = base.helper.getExecutorHTML(
      'ID" onclick="evil|https://example.invalid/<x>|<script>alert(1)</script>'
    )
    self.assertNotIn('onclick="evil"', html)
    self.assertNotIn("<script>", html)
    self.assertIn("&lt;script&gt;", html)
    self.assertIn("&lt;x&gt;", html)


class TooltipTests(SimpleTestCase):
  def test_tooltip_escapes_title_and_content(self):
    html = base.helper.tooltip("<b>content</b>", 'title" onclick="evil')
    self.assertIn('title="title&quot; onclick=&quot;evil"', html)
    self.assertIn("&lt;b&gt;content&lt;/b&gt;", html)
    self.assertNotIn("<b>content</b>", html)


class CopyFileTests(SimpleTestCase):
  def test_copy_bytes(self):
    output = io.BytesIO()
    digest = base.helper.copyFile(b"hello world", output, returnSHA1HexDigest=True)
    self.assertEqual(output.getvalue(), b"hello world")
    self.assertEqual(digest, hashlib.sha1(b"hello world").hexdigest())

  def test_copy_stream(self):
    output = io.BytesIO()
    digest = base.helper.copyFile(io.BytesIO(b"a" * 40000), output, returnSHA1HexDigest=True)
    self.assertEqual(output.getvalue(), b"a" * 40000)
    self.assertEqual(digest, hashlib.sha1(b"a" * 40000).hexdigest())


class UtilityTests(SimpleTestCase):
  def test_lcov_color_returns_hex_color(self):
    for rate in [0.0, 0.7, 0.85, 1.0]:
      with self.subTest(rate=rate):
        color = base.helper.lcovColor(rate)
        self.assertRegex(color, r"^#[0-9a-f]{6}$")

  def test_build_type_icon_contains_expected_markers(self):
    self.assertIn("fa-linux", base.helper.buildTypeIcon("linux64-dailydebug"))
    self.assertIn("fa-windows", base.helper.buildTypeIcon("msys2win64-dailyrelease"))
    self.assertIn("fa-building", base.helper.buildTypeIcon("linux64-dailyrelease"))
    self.assertIn("octicon-bug", base.helper.buildTypeIcon("linux64-ci"))
