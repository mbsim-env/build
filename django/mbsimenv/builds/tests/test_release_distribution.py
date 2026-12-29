import importlib.machinery
import json
import shutil
import sys
import tempfile
import types
import unittest.mock as mock

from django.test import TestCase, override_settings
from django.urls import reverse

import service.models
from base.tests.factories import (
  attach_file,
  make_build_run,
  make_client,
)


class ReleaseDistributionTests(TestCase):
  def setUp(self):
    self.media_root = tempfile.mkdtemp(prefix="mbsimenv-test-media-")
    self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
    self.settings_override.enable()
    self.addCleanup(self.settings_override.disable)
    self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)

    github_stub = types.ModuleType("github")
    github_stub.__spec__ = importlib.machinery.ModuleSpec("github", None)
    github_stub.InputGitAuthor = mock.Mock()
    github_stub.GithubException = type("GithubException", (Exception,), {})
    github_modules = mock.patch.dict(sys.modules, {"github": github_stub})
    github_modules.start()
    self.addCleanup(github_modules.stop)

    self.client, self.user = make_client()
    self.run = make_build_run(buildType="linux64-dailyrelease")
    attach_file(self.run, "distributionFile", "builds_Run_%d_dist.7z" % self.run.id, b"dist")
    attach_file(self.run, "distributionDebugFile", "builds_Run_%d_debug.7z" % self.run.id, b"debug")
    self.url = reverse("builds:releaseDistribution", args=[self.run.id])
    self.secrets = mock.patch("builds.views.mbsimenvSecrets.getSecrets", return_value="")
    self.secrets.start()
    self.addCleanup(self.secrets.stop)

  def post_release(self, version="1.2", url=None):
    return self.client.post(
      url or self.url,
      data=json.dumps({"releaseVersion": version}),
      content_type="application/json",
    )

  def test_requires_post_and_login(self):
    self.assertEqual(self.client.get(self.url).status_code, 405)
    self.client.logout()
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=False):
      self.assertEqual(self.post_release().status_code, 403)

  def test_creates_release_and_copies_files(self):
    response = self.post_release("1.2")
    self.assertEqual(response.status_code, 200)
    release = service.models.Release.objects.get()
    self.assertEqual(release.platform, "linux64")
    self.assertEqual(release.versionMajor, 1)
    self.assertEqual(release.versionMinor, 2)
    self.assertEqual(release.releaseFileName, "mbsim-env-release-1.2-linux64.7z")
    self.assertEqual(release.releaseDebugFileName, "mbsim-env-release-1.2-linux64-debug.7z")
    with release.releaseFile.open("rb") as f:
      self.assertEqual(f.read(), b"dist")
    with release.releaseDebugFile.open("rb") as f:
      self.assertEqual(f.read(), b"debug")

  def test_windows_build_uses_win64_platform(self):
    run = make_build_run(buildType="msys2win64-dailyrelease")
    attach_file(run, "distributionFile", "builds_Run_%d_dist.7z" % run.id, b"windist")
    attach_file(run, "distributionDebugFile", "builds_Run_%d_debug.7z" % run.id, b"windebug")
    response = self.post_release("2.3", reverse("builds:releaseDistribution", args=[run.id]))
    self.assertEqual(response.status_code, 200)
    release = service.models.Release.objects.get()
    self.assertEqual(release.platform, "win64")
    self.assertEqual(release.releaseFileName, "mbsim-env-release-2.3-win64.7z")

  def test_validation_errors(self):
    invalid_version_responses = [self.post_release(v).status_code for v in ["1", "1.2.3", "a.b", ""]]
    self.assertEqual(invalid_version_responses, [400, 400, 400, 400])

    bad_type_run = make_build_run(buildType="linux64-ci")
    attach_file(bad_type_run, "distributionFile", "builds_Run_%d_dist.7z" % bad_type_run.id, b"d")
    attach_file(bad_type_run, "distributionDebugFile", "builds_Run_%d_debug.7z" % bad_type_run.id, b"d")
    response = self.post_release("1.2", reverse("builds:releaseDistribution", args=[bad_type_run.id]))
    self.assertEqual(response.status_code, 400)

    missing_file_run = make_build_run(buildType="linux64-dailyrelease")
    response = self.post_release("1.2", reverse("builds:releaseDistribution", args=[missing_file_run.id]))
    self.assertEqual(response.status_code, 400)

    service.models.Release.objects.create(
      platform="linux64",
      createDate="2026-01-01",
      versionMajor=1,
      versionMinor=2,
    )
    self.assertEqual(self.post_release("1.2").status_code, 400)
