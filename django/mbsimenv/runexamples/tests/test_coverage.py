import io
import shutil
import tempfile
import unittest.mock as mock
import urllib.parse

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

import runexamples.views
from base.tests.factories import (
  attach_file,
  make_build_run,
  make_example_run,
  make_repo,
)


class ReadLCovTests(SimpleTestCase):
  lcov = (
    b"SF:/mbsim-env/mbsim/a.cpp\n"
    b"DA:1,1\n"
    b"DA:2,0\n"
    b"SF:/mbsim-env/mbsim/b.cpp\n"
    b"DA:1,5\n"
    b"end_of_record\n"
  )

  def test_reads_multiple_files(self):
    data = runexamples.views.readLCov(io.BytesIO(self.lcov))
    self.assertEqual(len(data), 2)
    self.assertEqual(data[0][0], "/mbsim-env/mbsim/a.cpp")
    self.assertEqual(data[0][1][runexamples.views.readLCov.LINECOVERAGE], [(1, 1), (2, 0)])
    self.assertEqual(data[1][0], "/mbsim-env/mbsim/b.cpp")
    self.assertEqual(data[1][1][runexamples.views.readLCov.LINECOVERAGE], [(1, 5)])

  def test_stop_after_file(self):
    data = runexamples.views.readLCov(
      io.BytesIO(self.lcov),
      stopAfterFile="/mbsim-env/mbsim/a.cpp",
    )
    self.assertEqual(len(data), 1)
    self.assertEqual(data[0][0], "/mbsim-env/mbsim/a.cpp")

  def test_empty_input(self):
    self.assertEqual(runexamples.views.readLCov(io.BytesIO(b"")), [])


class CoverageViewTests(TestCase):
  def setUp(self):
    super().setUp()
    self.media_root = tempfile.mkdtemp(prefix="mbsimenv-test-media-")
    self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
    self.settings_override.enable()
    self.addCleanup(self.settings_override.disable)
    self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)

    self.build_run = make_build_run()
    make_repo(
      self.build_run,
      repoName="mbsim",
      updateCommitID="abc123",
      sourcefileURL="https://raw.example/{sha}/{repofile}",
    )
    self.run = make_example_run(build_run=self.build_run, sourceDir="/mbsim-env")
    lcov = (
      b"SF:/mbsim-env/mbsim/foo.cpp\n"
      b"DA:1,1\n"
      b"DA:2,0\n"
      b"SF:/mbsim-env/other/bar.cpp\n"
      b"DA:1,3\n"
    )
    attach_file(self.run, "coverageFile", "coverage.info", lcov)

  def test_dir_file_coverage_page(self):
    response = self.client.get(reverse("runexamples:dirfilecoverage", args=[self.run.id]))
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "foo.cpp")
    self.assertContains(response, "bar.cpp")
    self.assertContains(response, "50.0%")

  def test_file_coverage_page_fetches_source_and_highlights_lines(self):
    absfile = "/mbsim-env/mbsim/foo.cpp"
    url = reverse(
      "runexamples:filecoverage",
      args=[self.run.id, 2, urllib.parse.quote(absfile, safe="")],
    )
    upstream = mock.Mock(status_code=200, content=b"int a;\nint b;\n")
    with mock.patch("runexamples.views.requests.get", return_value=upstream) as get:
      response = self.client.get(url)
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "int a;")
    self.assertContains(response, "int b;")
    self.assertContains(response, "50.0%")
    self.assertContains(response, "https://raw.example/abc123/foo.cpp")
    get.assert_called_once_with("https://raw.example/abc123/foo.cpp")

  def test_file_coverage_upstream_error_is_displayed(self):
    absfile = "/mbsim-env/mbsim/foo.cpp"
    url = reverse(
      "runexamples:filecoverage",
      args=[self.run.id, 2, urllib.parse.quote(absfile, safe="")],
    )
    upstream = mock.Mock(status_code=404, content=b"not found")
    with mock.patch("runexamples.views.requests.get", return_value=upstream) as get:
      response = self.client.get(url)
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "Cannot get raw file content.")
    self.assertNotContains(response, "not found")
    get.assert_called_once_with("https://raw.example/abc123/foo.cpp")

    with mock.patch("runexamples.views.requests.get", return_value=upstream):
      response = self.client.head(url)
    self.assertEqual(response.status_code, 200)


