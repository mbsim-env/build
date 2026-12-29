import datetime
import json
import os
import shutil
import sys
import tempfile
import types
import unittest.mock as mock

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

import base.views
import runexamples.models
import service.models
import service.views
from base.tests.factories import (
  attach_file,
  make_build_run,
  make_example,
  make_example_run,
  make_release,
  make_repo,
  make_tool,
)


class TempMediaServiceTestCase(TestCase):
  def setUp(self):
    super().setUp()
    self.media_root = tempfile.mkdtemp(prefix="mbsimenv-test-media-")
    self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
    self.settings_override.enable()
    self.addCleanup(self.settings_override.disable)
    self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)


class HomeAndBadgeTests(TestCase):
  def test_home_and_docu_pages(self):
    service.models.Info.objects.create(
      id="commit-id",
      shortInfo="short info",
      longInfo="long info",
      buildImageID="image-id",
      buildwin64ImageID="win-image-id",
    )
    service.models.Manual.objects.create(
      id="manual-1",
      manualName="Manual One",
      resultOK=True,
      resultOutput="ok",
    )
    for name in ("service:home", "service:docu"):
      response = self.client.get(reverse(name))
      self.assertEqual(response.status_code, 200)
    response = self.client.get(reverse("service:home"))
    self.assertEqual(response.context["info"].id, "commit-id")
    self.assertTrue(any(m.manualName == "Manual One" for m in response.context["manuals"]))
    self.assertIn("manualsSecondary", self.client.get(reverse("service:docu")).context)

  def test_get_color_warning_and_unknown(self):
    self.assertEqual(service.views.getColor("warning"), "#f0ad4e")
    self.assertIsNone(service.views.getColor("unknown"))

  def badge_test_builds(self):
    build_types = ["badge-build-all", "badge-build-failed"]
    for build_type, failed in zip(build_types, (False, True)):
      url_all = reverse("service:current_build_nrall", args=[build_type])
      url_failed = reverse("service:current_build_nrfailed", args=[build_type])

      response = self.client.get(url_all)
      self.assertEqual(response.status_code, 200)
      self.assertContains(response, "n/a")
      response = self.client.get(url_failed)
      self.assertEqual(response.status_code, 200)
      self.assertContains(response, "n/a")

      run = make_build_run(buildType=build_type, endTime=None)
      response = self.client.get(url_all)
      self.assertContains(response, "...")
      response = self.client.get(url_failed)
      self.assertContains(response, "...")

      run.endTime = timezone.now()
      run.save()
      if failed:
        make_tool(run, configureOK=False)
      response = self.client.get(url_all)
      self.assertEqual(response.status_code, 200)
      self.assertNotContains(response, "n/a")
      response = self.client.get(url_failed)
      self.assertEqual(response.status_code, 200)
      self.assertContains(response, "#d9534f" if failed else "#5cb85c")

  def test_build_badges_states(self):
    self.badge_test_builds()

  def test_runexample_badges_states(self):
    build = make_build_run(
      buildType="badge-examples-build",
      fmatvecBranch="master",
      hdf5serieBranch="master",
      openmbvBranch="master",
      mbsimBranch="master",
    )
    build_type = "badge-examples"
    url_all = reverse("service:current_runexample_nrall", args=[build_type])
    url_failed = reverse("service:current_runexample_nrfailed", args=[build_type])
    url_cov = reverse("service:current_runexample_coveragerate", args=[build_type])

    for url in (url_all, url_failed, url_cov):
      response = self.client.get(url)
      self.assertEqual(response.status_code, 200)
      self.assertContains(response, "n/a")

    run = make_example_run(
      build_run=build,
      buildType=build_type,
      endTime=None,
      coverageOK=None,
    )
    for url in (url_all, url_failed, url_cov):
      response = self.client.get(url)
      self.assertContains(response, "...")

    run.endTime = timezone.now()
    run.coverageOK = False
    run.coverageRate = 42.0
    run.save()
    failing_example = make_example(run, runResult=runexamples.models.Example.RunResult.FAILED)
    self.assertIsNotNone(failing_example.id)
    response = self.client.get(url_all)
    self.assertContains(response, ">2<")
    response = self.client.get(url_failed)
    self.assertContains(response, ">2<")
    self.assertContains(response, "#d9534f")
    response = self.client.get(url_cov)
    self.assertContains(response, "ERR")
    self.assertContains(response, "#d9534f")

    run.coverageOK = True
    run.coverageRate = 85.7
    run.save()
    response = self.client.get(url_cov)
    self.assertContains(response, "86%")
    self.assertNotContains(response, "ERR")


class FeedTests(TestCase):
  def test_my_atom_feed_override_time_formats(self):
    class Handler:
      def __init__(self):
        self.calls = []

      def addQuickElement(self, name, contents=None, attrs=None):
        self.calls.append((name, contents, attrs))

    feed = service.views.MyAtom1Feed(title="t", link="/", description="d")
    handler = Handler()
    feed._override(handler)
    handler.addQuickElement("updated", "2024-01-02T03:04:05.123456+01:00")
    handler.addQuickElement("published", "2024-01-02T03:04:05+01:00")
    handler.addQuickElement("other", "unchanged")
    self.assertEqual(handler.calls, [
      ("updated", "2024-01-02T04:04:05Z", None),
      ("published", "2024-01-02T04:04:05Z", None),
      ("other", "unchanged", None),
    ])
    feed._override(handler)
    self.assertEqual(len(handler.calls), 3)

  def test_feed_renders_failed_builds_and_examples(self):
    now = timezone.now()
    build_run = make_build_run(
      buildType="linux64-ci",
      startTime=now - datetime.timedelta(minutes=2),
      endTime=now - datetime.timedelta(minutes=1),
      fmatvecUpdateOK=False,
    )
    make_repo(
      build_run,
      repoName="fmatvec",
      branch="master",
      triggered=True,
      updateAuthor="<author>",
      updateMsg="<message>",
    )
    example_build = make_build_run(
      buildType="linux64-dailydebug",
      startTime=now - datetime.timedelta(minutes=4),
      endTime=now - datetime.timedelta(minutes=3),
    )
    make_repo(
      example_build,
      repoName="mbsim",
      branch="feature",
      triggered=False,
      updateAuthor="bob",
      updateMsg="msg",
    )
    make_example_run(
      build_run=example_build,
      buildType="linux64-dailydebug",
      startTime=now - datetime.timedelta(minutes=4),
      endTime=now - datetime.timedelta(minutes=3),
      coverageOK=False,
      examplesFailed=1,
    )
    make_example_run(
      build_run=None,
      buildType="linux64-ci",
      startTime=now - datetime.timedelta(minutes=3),
      endTime=now - datetime.timedelta(minutes=2),
      coverageOK=False,
      examplesFailed=1,
    )
    with mock.patch.dict(os.environ, {"MBSIMENVSERVERNAME": "testserver"}):
      response = self.client.get(reverse("service:feed"))
    self.assertEqual(response.status_code, 200)
    content = response.content.decode("utf-8")
    self.assertIn("Build failed: linux64-ci", content)
    self.assertIn("Examples failed: linux64-dailydebug", content)
    self.assertIn("Examples failed: linux64-ci", content)
    self.assertIn("&amp;lt;author&amp;gt;", content)
    self.assertIn("&amp;lt;message&amp;gt;", content)
    self.assertIn("octiconpng/gear.png", content)
    self.assertIn("octiconpng/beaker.png", content)

    response = self.client.head(reverse("service:feed"))
    self.assertEqual(response.status_code, 200)
    response = self.client.post(reverse("service:feed"))
    self.assertEqual(response.status_code, 405)

    feed = service.views.Feed()
    self.assertEqual(feed.item_author_name(build_run), "MBSim-Env")
    self.assertIn("linux64-ci", feed.item_title(build_run))
    self.assertEqual(feed.item_pubdate(build_run), build_run.endTime)
    self.assertEqual(feed.item_updateddate(build_run), build_run.endTime)


class FeedURLValidationPortTests(SimpleTestCase):
  class Parts:
    def __init__(self, port):
      self.scheme = "https"
      self.netloc = "github.com"
      self.username = None
      self.password = None
      self.fragment = ""
      self.path = "/organizations/mbsim-env/commits.private.atom"
      self._port = port

    @property
    def port(self):
      if isinstance(self._port, Exception):
        raise self._port
      return self._port

  def test_invalid_port_property_raises_value_error(self):
    with mock.patch(
      "service.views.urllib.parse.urlsplit",
      return_value=self.Parts(ValueError("bad port")),
    ):
      with self.assertRaises(ValueError):
        service.views.validateGithubFeedURL(
          "https://github.com/organizations/mbsim-env/commits.private.atom"
        )

  def test_non_standard_port_raises_value_error(self):
    with mock.patch(
      "service.views.urllib.parse.urlsplit",
      return_value=self.Parts(8443),
    ):
      with self.assertRaises(ValueError):
        service.views.validateGithubFeedURL(
          "https://github.com/organizations/mbsim-env/commits.private.atom"
        )


class ReleaseDebugAndCreateFeedPageTests(TempMediaServiceTestCase):
  def test_release_file_downloads_debug_file(self):
    rel = make_release(platform="linux64", versionMajor=1, versionMinor=2)
    attach_file(
      rel,
      "releaseDebugFile",
      "service_release_%d_debug.7z" % rel.id,
      b"debug-bytes",
    )
    rel.refresh_from_db()
    response = self.client.get(reverse("service:releaseFile", args=[rel.releaseDebugFileName]))
    self.assertEqual(response.status_code, 200)
    self.assertEqual(b"".join(response.streaming_content), b"debug-bytes")

  def test_create_filter_github_feed_page(self):
    with mock.patch.dict(os.environ, {"MBSIMENVSERVERNAME": "myhost"}):
      response = self.client.get(reverse("service:createfiltergithubfeed"))
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.context["hostname"], "myhost")
    self.assertTrue(response.context["navbar"]["buildsystem"])


class LatestBranchCombiBuildsTests(TestCase):
  def setUp(self):
    self.now = timezone.now()
    humanize_patch = mock.patch.dict(
      sys.modules,
      {"humanize": types.SimpleNamespace(naturaldelta=lambda delta: "2 hours")},
    )
    humanize_patch.start()
    self.addCleanup(humanize_patch.stop)
    self.ci_run = make_build_run(
      buildType="linux64-ci",
      startTime=self.now - datetime.timedelta(hours=2),
      endTime=self.now - datetime.timedelta(hours=1),
      fmatvecBranch="feature/x",
      fmatvecUpdateCommitID="abcdef1234567890",
      fmatvecUpdateAuthor="alice",
      fmatvecUpdateMsg="commit message",
      fmatvecUpdateDate=self.now - datetime.timedelta(hours=3),
      fmatvecTriggered=True,
      hdf5serieBranch="hdf",
      openmbvBranch="ombv",
      mbsimBranch="mbsim",
    )
    make_example_run(
      build_run=self.ci_run,
      buildType="linux64-ci",
      startTime=self.now - datetime.timedelta(minutes=50),
      endTime=self.now - datetime.timedelta(minutes=40),
      coverageOK=False,
      examplesFailed=1,
    )
    make_example_run(
      build_run=self.ci_run,
      buildType="linux64-ci",
      startTime=self.now - datetime.timedelta(minutes=30),
      endTime=None,
      coverageOK=True,
      examplesFailed=0,
    )
    self.open_run = make_build_run(
      buildType="linux64-ci",
      startTime=self.now - datetime.timedelta(minutes=20),
      endTime=None,
    )
    self.daily_run = make_build_run(
      buildType="linux64-dailydebug",
      startTime=self.now - datetime.timedelta(minutes=15),
      endTime=self.now - datetime.timedelta(minutes=10),
    )
    make_example_run(
      build_run=self.daily_run,
      buildType="linux64-dailydebug",
      startTime=self.now - datetime.timedelta(minutes=14),
      endTime=self.now - datetime.timedelta(minutes=11),
      coverageOK=True,
      examplesFailed=0,
    )

  def payload(self, columns, order=None, search=""):
    return {
      "draw": 1,
      "start": 0,
      "length": 100,
      "search": {"value": search},
      "columns": [{"data": column} for column in columns],
      "order": order or [],
    }

  def test_latest_branch_page(self):
    response = self.client.get(reverse("service:latestbranchcombibuilds", args=["CIBranches"]))
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.context["modelHuman"], "continuous integration")
    response = self.client.get(reverse("service:latestbranchcombibuilds", args=["DailyBranches"]))
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.context["modelHuman"], "daily")

  def test_latest_branch_datatables_all_columns_and_sorting(self):
    columns = [
      "timedate_buildType_executor",
      "fmatvecBranch",
      "hdf5serieBranch",
      "openmbvBranch",
      "mbsimBranch",
      "buildStatus_exampleStatus",
    ]
    for model, expected_count in [("CIBranches", 2), ("DailyBranches", 1)]:
      url = reverse("service:datatable_latestbranchcombibuilds", args=[model])
      for idx in range(len(columns)):
        response = self.client.post(
          url,
          data=json.dumps(self.payload(columns, [{"column": idx, "dir": "desc"}])),
          content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["recordsTotal"], expected_count)
        self.assertEqual(len(body["data"]), expected_count)
        for row in body["data"]:
          self.assertIn("github.com/mbsim-env/fmatvec/tree/", row["fmatvecBranch"])
          self.assertIn("github.com/mbsim-env/fmatvec/commit/", row["fmatvecBranch"])
          self.assertIn("GitHub Actions", row["timedate_buildType_executor"])
          self.assertIn("/builds/run/", row["buildStatus_exampleStatus"])
      response = self.client.post(
        url,
        data=json.dumps(self.payload(
          columns,
          search="linux64-ci" if model == "CIBranches" else "dailydebug",
        )),
        content_type="application/json",
      )
      self.assertEqual(response.status_code, 200)
      self.assertIn("DT_ColClass", response.json()["data"][0])
      self.assertIn("buildStatus_exampleStatus", response.json()["data"][0])

    url = reverse("service:datatable_latestbranchcombibuilds", args=["CIBranches"])
    response = self.client.post(
      url,
      data=json.dumps(self.payload(columns, [{"column": 0, "dir": "asc"}])),
      content_type="application/json",
    )
    rows = response.json()["data"]
    self.assertEqual(len(rows), 2)
    classes = [row["DT_ColClass"]["5"] for row in rows]
    self.assertIn("table-danger", classes)
    self.assertIn("table-wanring", classes)

    url = reverse("service:datatable_latestbranchcombibuilds", args=["DailyBranches"])
    response = self.client.post(
      url,
      data=json.dumps(self.payload(columns, [{"column": 0, "dir": "asc"}])),
      content_type="application/json",
    )
    row = response.json()["data"][0]
    self.assertIn("runexamples/run/", row["buildStatus_exampleStatus"])
    self.assertEqual(row["DT_ColClass"]["5"], "table-success")

  def test_latest_branch_datatable_unknown_model_returns_error_table(self):
    url = reverse("service:datatable_latestbranchcombibuilds", args=["Unknown"])
    response = self.client.post(
      url,
      data=json.dumps(self.payload(["timedate_buildType_executor"])),
      content_type="application/json",
    )
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.json()["data"][0]["DT_RowClass"], "table-danger")
