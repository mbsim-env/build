import os
import shutil
import tempfile

from django.core.exceptions import SuspiciousFileOperation
from django.http import Http404
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

import base.views
import service.models
from base.tests.factories import (
  attach_file,
  make_build_run,
  make_client,
  make_user,
)


class TempMediaTestCase(TestCase):
  def setUp(self):
    super().setUp()
    self.media_root = tempfile.mkdtemp(prefix="mbsimenv-test-media-")
    self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
    self.settings_override.enable()
    self.addCleanup(self.settings_override.disable)
    self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)


class RobotsAndBasePageTests(TestCase):
  def test_robots_get(self):
    response = self.client.get("/robots.txt")
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response["Content-Type"], "text/plain")
    self.assertIn("User-agent: *", response.content.decode())

  def test_robots_rejects_post(self):
    response = self.client.post("/robots.txt")
    self.assertEqual(response.status_code, 405)

  def test_impressum_and_octicons_pages(self):
    self.assertEqual(self.client.get(reverse("base:impressum")).status_code, 200)
    self.assertEqual(self.client.get(reverse("base:list_octicons")).status_code, 200)

  def test_user_profile_anonymous(self):
    response = self.client.get("/accounts/profile/")
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "Not logged in")

  def test_user_profile_local_user(self):
    client, _ = make_client()
    response = client.get("/accounts/profile/")
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "Logged in as Local  User")


class TextFieldDownloadTests(TestCase):
  @classmethod
  def setUpTestData(cls):
    cls.build_run = make_build_run(distributionOutput="<b>output</b> & more")

  def test_allowed_text_field_page_escapes_content(self):
    response = self.client.get(
      reverse("base:textFieldFromDB", args=["builds", "Run", self.build_run.id, "distributionOutput"])
    )
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "&lt;b&gt;output&lt;/b&gt;")
    self.assertNotContains(response, "<b>output</b>")

  def test_allowed_text_field_head(self):
    response = self.client.head(
      reverse("base:textFieldFromDB", args=["builds", "Run", self.build_run.id, "distributionOutput"])
    )
    self.assertEqual(response.status_code, 200)

  def test_allowed_text_field_download(self):
    response = self.client.get(
      reverse("base:textFieldFromDBDownload", args=["builds", "Run", self.build_run.id, "distributionOutput"])
    )
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response["Content-Type"], "text/plain")
    self.assertEqual(response.content, b"<b>output</b> & more")
    self.assertIn("attachment;", response["Content-Disposition"])
    self.assertIn("builds_Run_", response["Content-Disposition"])

  def test_text_field_download_rejects_post(self):
    response = self.client.post(
      reverse("base:textFieldFromDBDownload", args=["builds", "Run", self.build_run.id, "distributionOutput"])
    )
    self.assertEqual(response.status_code, 405)

  def test_disallowed_text_field_returns_404(self):
    user = make_user()
    for args in [
      ["auth", "User", user.id, "password"],
      ["service", "Info", "someid", "shortInfo"],
      ["builds", "Run", self.build_run.id, "command"],
      ["doesnotexist", "Run", self.build_run.id, "distributionOutput"],
    ]:
      with self.subTest(args=args):
        url = reverse("base:textFieldFromDBDownload", args=args)
        self.assertEqual(self.client.get(url).status_code, 404)
        page_url = reverse("base:textFieldFromDB", args=args)
        self.assertEqual(self.client.get(page_url).status_code, 404)

  def test_missing_allowed_text_object_returns_404(self):
    url = reverse("base:textFieldFromDBDownload", args=["builds", "Run", 999999999, "distributionOutput"])
    self.assertEqual(self.client.get(url).status_code, 404)
    page_url = reverse("base:textFieldFromDB", args=["builds", "Run", 999999999, "distributionOutput"])
    self.assertEqual(self.client.get(page_url).status_code, 404)


class FileDownloadTests(TempMediaTestCase):
  def test_allowed_file_download(self):
    manual = service.models.Manual.objects.create(
      id="manual1",
      manualName="Manual One",
      resultOK=True,
      resultOutput="ok",
    )
    manual.manualFileName = "manual.pdf"
    attach_file(manual, "manualFile", manual.manualFile.name, b"pdf-data")
    manual.save()
    self.assertEqual(manual.manualFileName, "manual.pdf")

    response = self.client.get(
      reverse("base:fileDownloadFromDB", args=["service", "Manual", manual.id, "manualFile"])
    )
    self.assertEqual(response.status_code, 200)
    self.assertEqual(b"".join(response.streaming_content), b"pdf-data")
    self.assertIn("manual.pdf", response["Content-Disposition"])

  def test_file_download_rejects_post(self):
    response = self.client.post(
      reverse("base:fileDownloadFromDB", args=["service", "Manual", "manual1", "manualFile"])
    )
    self.assertEqual(response.status_code, 405)

  def test_disallowed_file_field_returns_404(self):
    user = make_user()
    responses = []
    for path in [
      reverse("base:fileDownloadFromDB", args=["auth", "User", user.id, "password"]),
      reverse("base:fileDownloadFromDB", args=["builds", "Run", 1, "distributionOutput"]),
      reverse("base:fileDownloadFromDB", args=["service", "Manual", "nope", "manualFile"]),
    ]:
      responses.append(self.client.get(path).status_code)
    self.assertEqual(responses, [404, 404, 404])

  def test_media_download_valid(self):
    os.makedirs(os.path.join(self.media_root, "subdir"), exist_ok=True)
    with open(os.path.join(self.media_root, "subdir", "fixture.txt"), "w") as f:
      f.write("media content")

    response = self.client.get(reverse("base:fileDownloadFromDBMedia", args=["subdir/fixture.txt"]))
    self.assertEqual(response.status_code, 200)
    self.assertEqual(b"".join(response.streaming_content), b"media content")
    self.assertIn("fixture.txt", response["Content-Disposition"])

  def test_media_download_missing_file_returns_404(self):
    response = self.client.get(reverse("base:fileDownloadFromDBMedia", args=["does-not-exist.txt"]))
    self.assertEqual(response.status_code, 404)

  def test_media_download_rejects_post(self):
    response = self.client.post(reverse("base:fileDownloadFromDBMedia", args=["fixture.txt"]))
    self.assertEqual(response.status_code, 405)

  def test_validate_media_name_rejects_unsafe_names(self):
    for name in [
      "",
      "/etc/passwd",
      "../secret",
      "a/../../secret",
      "a//b",
      "./a",
      "a/./b",
      "a\\b",
      "a\x00b",
    ]:
      with self.subTest(name=name):
        with self.assertRaises(SuspiciousFileOperation):
          base.views.validateMediaName(name)

  def test_file_download_from_media_rejects_traversal_directly(self):
    request = RequestFactory().get("/base/fileDownloadFromDBMedia/x")
    with self.assertRaises(Http404):
      base.views.fileDownloadFromDBMedia(request, "../outside.txt")


class LogoutTests(TestCase):
  def test_logout_requires_post(self):
    client, user = make_client()
    response = client.get("/accounts/logout/")
    self.assertEqual(response.status_code, 405)

  def test_logout_post_logs_out_and_redirects(self):
    client, user = make_client()
    response = client.post("/accounts/logout/")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(response["Location"], reverse("base_userprofile"))
    self.assertNotIn("_auth_user_id", client.session)
