import json
import shutil
import tempfile
import types
import unittest.mock as mock

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

import service.models
from base.tests.factories import (
  make_build_run,
  make_client,
  make_example,
  make_example_run,
  make_tool,
  attach_file,
  make_release,
)


class BranchEndpointTests(TestCase):
  def setUp(self):
    self.ci = service.models.CIBranches.objects.create(
      fmatvecBranch="master",
      hdf5serieBranch="master",
      openmbvBranch="master",
      mbsimBranch="master",
    )

  def test_get_branch_combination_returns_json(self):
    response = self.client.get(reverse("service:db_getbranchcombi", args=["CIBranches"]))
    self.assertEqual(response.status_code, 200)
    self.assertEqual(
      response.json(),
      {"data": [{
        "id": self.ci.id,
        "fmatvecBranch": "master",
        "hdf5serieBranch": "master",
        "openmbvBranch": "master",
        "mbsimBranch": "master",
      }]},
    )
    self.assertEqual(
      self.client.post(reverse("service:db_getbranchcombi", args=["CIBranches"])).status_code,
      405,
    )

  def test_add_branch_combination_requires_auth_and_post(self):
    url = reverse("service:db_addbranchcombi", args=["CIBranches"])
    payload = {
      "fmatvecBranch": "f1",
      "hdf5serieBranch": "h1",
      "openmbvBranch": "o1",
      "mbsimBranch": "m1",
    }
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=False):
      self.assertEqual(
        self.client.post(url, data=json.dumps(payload), content_type="application/json").status_code,
        403,
      )
    self.assertEqual(self.client.get(url).status_code, 405)

  def test_add_branch_combination_creates_ci_queue_and_dispatches(self):
    url = reverse("service:db_addbranchcombi", args=["CIBranches"])
    payload = {
      "fmatvecBranch": "f1",
      "hdf5serieBranch": "h1",
      "openmbvBranch": "o1",
      "mbsimBranch": "m1",
    }
    upstream = mock.Mock(status_code=204)
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=True), \
         mock.patch("service.views.requests.post", return_value=upstream) as post, \
         mock.patch("service.views.mbsimenvSecrets.getSecrets", return_value="token"):
      response = self.client.post(url, data=json.dumps(payload), content_type="application/json")
    self.assertEqual(response.status_code, 200)
    self.assertTrue(service.models.CIBranches.objects.filter(**payload).exists())
    self.assertTrue(service.models.CIQueue.objects.filter(**payload).exists())
    post.assert_called_once()

  def test_add_daily_branch_combination_does_not_queue_or_dispatch(self):
    url = reverse("service:db_addbranchcombi", args=["DailyBranches"])
    payload = {
      "fmatvecBranch": "f2",
      "hdf5serieBranch": "h2",
      "openmbvBranch": "o2",
      "mbsimBranch": "m2",
    }
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=True):
      with mock.patch("service.views.requests.post") as post:
        response = self.client.post(url, data=json.dumps(payload), content_type="application/json")
    self.assertEqual(response.status_code, 200)
    self.assertTrue(service.models.DailyBranches.objects.filter(**payload).exists())
    self.assertFalse(service.models.CIQueue.objects.filter(**payload).exists())
    post.assert_not_called()

  def test_add_branch_combination_rejects_empty_branch_and_duplicate(self):
    url = reverse("service:db_addbranchcombi", args=["CIBranches"])
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=True):
      empty = {
        "fmatvecBranch": "",
        "hdf5serieBranch": "h",
        "openmbvBranch": "o",
        "mbsimBranch": "m",
      }
      response = self.client.post(url, data=json.dumps(empty), content_type="application/json")
      self.assertEqual(response.status_code, 400)

      duplicate = {
        "fmatvecBranch": "master",
        "hdf5serieBranch": "master",
        "openmbvBranch": "master",
        "mbsimBranch": "master",
      }
      response = self.client.post(url, data=json.dumps(duplicate), content_type="application/json")
      self.assertEqual(response.status_code, 400)

  def test_add_branch_combination_returns_400_when_dispatch_fails(self):
    url = reverse("service:db_addbranchcombi", args=["CIBranches"])
    payload = {
      "fmatvecBranch": "f9",
      "hdf5serieBranch": "h9",
      "openmbvBranch": "o9",
      "mbsimBranch": "m9",
    }
    upstream = mock.Mock(status_code=500, content=b"dispatch failed")
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=True), \
         mock.patch("service.views.requests.post", return_value=upstream), \
         mock.patch("service.views.mbsimenvSecrets.getSecrets", return_value="token"):
      response = self.client.post(url, data=json.dumps(payload), content_type="application/json")
    self.assertEqual(response.status_code, 400)
    self.assertNotIn(b"dispatch failed", response.content)

  def test_delete_branch_combination(self):
    url = reverse("service:db_deletebranchcombi", args=["CIBranches", self.ci.id])
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=False):
      self.assertEqual(self.client.post(url).status_code, 403)
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=True):
      self.assertEqual(self.client.post(url).status_code, 200)
    self.assertFalse(service.models.CIBranches.objects.filter(id=self.ci.id).exists())
    self.assertEqual(self.client.get(url).status_code, 405)

  def test_edit_branches_datatable_returns_escaped_html(self):
    escaped = service.models.CIBranches.objects.create(
      fmatvecBranch="<script>alert(1)</script>",
      hdf5serieBranch="master",
      openmbvBranch="master",
      mbsimBranch="master",
    )
    payload = {
      "draw": 1,
      "start": 0,
      "length": 10,
      "search": {"value": ""},
      "columns": [
        {"data": "remove"},
        {"data": "fmatvecBranch"},
        {"data": "hdf5serieBranch"},
        {"data": "openmbvBranch"},
        {"data": "mbsimBranch"},
      ],
      "order": [],
    }
    response = self.client.post(
      reverse("service:datatable_editbranches", args=["CIBranches"]),
      data=json.dumps(payload),
      content_type="application/json",
    )
    self.assertEqual(response.status_code, 200)
    body = response.json()
    self.assertEqual(body["recordsTotal"], 2)
    row = next(r for r in body["data"] if "&lt;script&gt;" in r["fmatvecBranch"])
    self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", row["fmatvecBranch"])
    self.assertNotIn("<script>", row["fmatvecBranch"])
    self.assertIn("service/CIBranches: id=%d" % escaped.id, row["remove"])

  def test_edit_branches_page_and_latest_branch_page(self):
    for name, args in [
      ("service:editbranches", ["CIBranches"]),
      ("service:latestbranchcombibuilds", ["CIBranches"]),
    ]:
      with self.subTest(name=name):
        response = self.client.get(reverse(name, args=args))
        self.assertEqual(response.status_code, 200)


class RepoBranchesAndUserTests(TestCase):
  def test_repo_branches_requires_safe_method(self):
    response = self.client.post(reverse("service:github_repobranches"))
    self.assertEqual(response.status_code, 405)

  def test_repo_branches_unauthenticated(self):
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=False):
      response = self.client.get(reverse("service:github_repobranches"))
    self.assertEqual(response.status_code, 200)
    data = response.json()
    self.assertFalse(data["enable"])
    self.assertEqual(data["fmatvecBranch"], ["&lt;not logged in or allowed&gt;"])

  def test_repo_branches_authenticated(self):
    branches = [types.SimpleNamespace(name="master"), types.SimpleNamespace(name="feature")]
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=True), \
         mock.patch("base.helper.GithubCache.getMbsimenvRepoBranches", return_value=branches):
      response = self.client.get(reverse("service:github_repobranches"))
    self.assertEqual(response.status_code, 200)
    data = response.json()
    self.assertTrue(data["enable"])
    self.assertEqual(data["fmatvecBranch"], ["master", "feature"])

  def test_check_valid_user(self):
    url = "/service/checkvaliduser/"
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=False):
      self.assertEqual(self.client.get(url).status_code, 403)
    client, _ = make_client()
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=False):
      self.assertEqual(client.get(url).status_code, 200)
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=True):
      self.assertEqual(self.client.get(url).status_code, 200)
    self.assertEqual(self.client.post(url).status_code, 405)


class ReleaseAndBadgeTests(TestCase):
  def setUp(self):
    super().setUp()
    self.media_root = tempfile.mkdtemp(prefix="mbsimenv-test-media-")
    self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
    self.settings_override.enable()
    self.addCleanup(self.settings_override.disable)
    self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)

  def test_release_file_download_and_missing(self):
    r = make_release(platform="linux64", versionMajor=1, versionMinor=2)
    attach_file(r, "releaseFile", "service_release_%d_mbsim-env-1.2-linux64.7z" % r.id, b"release-bytes")
    r.refresh_from_db()
    self.assertEqual(r.releaseFileName, "mbsim-env-1.2-linux64.7z")

    response = self.client.get(reverse("service:releaseFile", args=[r.releaseFileName]))
    self.assertEqual(response.status_code, 200)
    self.assertEqual(b"".join(response.streaming_content), b"release-bytes")
    self.assertIn("mbsim-env-1.2-linux64.7z", response["Content-Disposition"])

    response = self.client.get(reverse("service:releaseFile", args=["missing.7z"]))
    self.assertEqual(response.status_code, 400)

  def test_current_release_file_and_debug_select_newest_version(self):
    old = make_release(platform="linux64", versionMajor=1, versionMinor=0)
    attach_file(old, "releaseFile", "service_release_%d_old.7z" % old.id, b"old")
    new = make_release(platform="linux64", versionMajor=2, versionMinor=1)
    attach_file(new, "releaseFile", "service_release_%d_new.7z" % new.id, b"new")
    attach_file(new, "releaseDebugFile", "service_release_%d_debug.7z" % new.id, b"debug")

    response = self.client.get(reverse("service:currentReleaseFile", args=["linux64"]))
    self.assertEqual(response.status_code, 200)
    self.assertEqual(b"".join(response.streaming_content), b"new")
    self.assertIn("new.7z", response["Content-Disposition"])

    response = self.client.get(reverse("service:currentReleaseDebugFile", args=["linux64"]))
    self.assertEqual(response.status_code, 200)
    self.assertEqual(b"".join(response.streaming_content), b"debug")
    self.assertIn("debug.7z", response["Content-Disposition"])

  def test_release_page_renders_current_and_older(self):
    r1 = make_release(platform="linux64", versionMajor=1, versionMinor=0)
    attach_file(r1, "releaseFile", "service_release_%d_old.7z" % r1.id, b"old")
    r2 = make_release(platform="linux64", versionMajor=2, versionMinor=0)
    attach_file(r2, "releaseFile", "service_release_%d_new.7z" % r2.id, b"new")
    response = self.client.get(reverse("service:releases"))
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "2.0")
    self.assertContains(response, "1.0")

  def test_build_and_runexample_badges(self):
    url = reverse("service:current_build_nrall", args=["linux64-ci"])
    response = self.client.get(url)
    self.assertEqual(response.status_code, 200)
    self.assertIn("n/a", response.content.decode())

    run = make_build_run(
      buildType="linux64-ci",
      distributionOK=True,
    )
    run.endTime = run.startTime
    run.save()
    make_tool(run)
    make_tool(run)
    response = self.client.get(url)
    self.assertContains(response, ">7<", html=False)

    failed = self.client.get(reverse("service:current_build_nrfailed", args=["linux64-ci"]))
    self.assertContains(failed, "#5cb85c")

    run.fmatvecUpdateOK = False
    run.save()
    failed = self.client.get(reverse("service:current_build_nrfailed", args=["linux64-ci"]))
    self.assertContains(failed, ">1<", html=False)
    self.assertContains(failed, "#d9534f")

    example_run = make_example_run(
      buildType="linux64-ci",
      build_run=run,
      endTime=None,
      coverageOK=True,
      coverageRate=87.6,
    )
    example_run.endTime = example_run.startTime
    example_run.save()
    make_example(example_run)
    all_resp = self.client.get(reverse("service:current_runexample_nrall", args=["linux64-ci"]))
    self.assertContains(all_resp, ">2<", html=False)

    cov = self.client.get(reverse("service:current_runexample_coveragerate", args=["linux64-ci"]))
    self.assertContains(cov, "88%")

    example_run.coverageOK = False
    example_run.save()
    cov = self.client.get(reverse("service:current_runexample_coveragerate", args=["linux64-ci"]))
    self.assertContains(cov, "ERR")

  def test_manual_badges(self):
    service.models.Manual.objects.create(
      id="manual-a", manualName="A", resultOK=True, resultOutput=""
    )
    service.models.Manual.objects.create(
      id="manual-b", manualName="B", resultOK=False, resultOutput=""
    )
    all_resp = self.client.get(reverse("service:manuals_nrall"))
    self.assertContains(all_resp, ">2<", html=False)
    failed = self.client.get(reverse("service:manuals_nrfailed"))
    self.assertContains(failed, ">1<", html=False)


class WebappTests(TestCase):
  def test_webapp_renders_query_token(self):
    response = self.client.get(
      reverse("service:webapp"),
      {"prog": "openmbv", "buildRunID": "12", "exampleName": "xml/example"},
    )
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "openmbv")
    self.assertContains(response, "xml/example")
    self.assertIn("token", response.context)
    self.assertTrue(response.context["token"])

  def test_webapp_post_not_allowed(self):
    response = self.client.post(reverse("service:webapp"))
    self.assertEqual(response.status_code, 405)
