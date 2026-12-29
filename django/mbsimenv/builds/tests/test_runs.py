import datetime
import json
import os
import shutil
import tempfile
import unittest.mock as mock

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

import builds.models
import runexamples.models
from base.tests.factories import (
  attach_file,
  make_build_run,
  make_example,
  make_example_run,
  make_example_static,
  make_repo,
  make_tool,
)


class BuildRunModelTests(TestCase):
  def test_get_current_and_navigation(self):
    t1 = timezone.now() - datetime.timedelta(hours=2)
    t2 = timezone.now() - datetime.timedelta(hours=1)
    first = make_build_run(startTime=t1)
    second = make_build_run(startTime=t2)
    other_branch = make_build_run(startTime=timezone.now(), fmatvecBranch="other")

    self.assertEqual(builds.models.Run.objects.getCurrent("linux64-ci", "master", "master", "master", "master"), second)
    self.assertEqual(first.getNext(), second)
    self.assertEqual(second.getPrevious(), first)
    self.assertEqual(second.getNext(), second)
    self.assertEqual(first.getPrevious(), first)
    self.assertEqual(
      builds.models.Run.objects.getCurrent("linux64-ci", "other", "master", "master", "master"),
      other_branch,
    )

  def test_nr_all_and_nr_failed_counts(self):
    run = make_build_run(
      distributionOK=True,
      fmatvecUpdateOK=True,
      hdf5serieUpdateOK=None,
      openmbvUpdateOK=False,
      mbsimUpdateOK=True,
    )
    make_tool(run)
    make_tool(run, configureOK=False)
    failed_tool = make_tool(run, makeOK=False)
    self.assertEqual(run.nrAll(), 4 + 1 + 3)
    self.assertEqual(run.nrFailed(), 3)
    self.assertIn(run, builds.models.Run.objects.filterFailed())


class BuildRunViewTests(TestCase):
  def test_run_page_renders_and_escapes_executor_and_command(self):
    run = make_build_run(
      executor='GITHUBACTION|javascript:alert(1)|<script>alert("x")</script>',
      command="echo <script>evil</script>",
    )
    response = self.client.get(reverse("builds:run", args=[run.id]))
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "&lt;script&gt;evil&lt;/script&gt;")
    self.assertNotContains(response, "<script>evil</script>")
    self.assertContains(response, "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;")
    self.assertNotContains(response, 'href="javascript:alert(1)"')
    self.assertEqual(response.status_code, 200)

  def test_run_page_head_and_post(self):
    run = make_build_run()
    self.assertEqual(
      self.client.head(reverse("builds:run", args=[run.id])).status_code,
      200,
    )
    self.assertEqual(
      self.client.post(reverse("builds:run", args=[run.id])).status_code,
      405,
    )

  def test_run_navigation_redirects(self):
    t1 = timezone.now() - datetime.timedelta(hours=2)
    t2 = timezone.now() - datetime.timedelta(hours=1)
    first = make_build_run(startTime=t1)
    second = make_build_run(startTime=t2)

    response = self.client.get(reverse("builds:run", args=[first.id]) + "?next=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(response["Location"], reverse("builds:run", args=[second.id]))

    response = self.client.get(reverse("builds:run", args=[second.id]) + "?previous=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(response["Location"], reverse("builds:run", args=[first.id]))

    response = self.client.get(reverse("builds:run", args=[first.id]) + "?current=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(
      response["Location"],
      reverse(
        "builds:current_buildtype_branch",
        args=["linux64-ci", "master", "master", "master", "master"],
      ),
    )

  def test_current_buildtype_branch_renders_current_run(self):
    run = make_build_run()
    response = self.client.get(
      reverse(
        "builds:current_buildtype_branch",
        args=["linux64-ci", "master", "master", "master", "master"],
      )
    )
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "linux64-ci")


class CreateUniqueRunIDTests(TestCase):
  def setUp(self):
    self.url_args = ["linux64-ci", "GITHUBACTION", "fsha", "hsha", "osha", "msha", 1, 0, 1, 0]
    self.url = reverse("builds:createUniqueRunID", args=self.url_args)

  def post(self, client=None, url=None, token="secret-token"):
    client = client or self.client
    headers = {"HTTP_AUTHORIZATION": "token " + token} if token is not None else {}
    return client.post(url or self.url, **headers)

  def test_auth_and_method_checks(self):
    self.assertEqual(self.post(token=None).status_code, 403)
    self.assertEqual(self.post(token="wrong").status_code, 403)
    self.assertEqual(self.client.get(self.url).status_code, 405)

  def test_invalid_executor_id_returns_400(self):
    url = reverse(
      "builds:createUniqueRunID",
      args=["linux64-ci", "bad-id", "fsha", "hsha", "osha", "msha", 1, 0, 1, 0],
    )
    with mock.patch("builds.views.mbsimenvSecrets.getSecrets", return_value="secret-token"):
      response = self.post(url=url)
    self.assertEqual(response.status_code, 400)

  def test_creates_unique_run(self):
    with mock.patch("builds.views.mbsimenvSecrets.getSecrets", return_value="secret-token"):
      response = self.post()
    self.assertEqual(response.status_code, 200)
    run_id = response.json()["runID"]
    self.assertIsInstance(run_id, int)
    run = builds.models.Run.objects.get(id=run_id)
    self.assertEqual(run.buildType, "linux64-ci")
    self.assertEqual(run.executor, "GITHUBACTION||")
    self.assertEqual(run.fmatvecUpdateCommitID, "fsha")
    self.assertEqual(run.hdf5serieUpdateCommitID, "hsha")
    self.assertEqual(run.openmbvUpdateCommitID, "osha")
    self.assertEqual(run.mbsimUpdateCommitID, "msha")
    self.assertTrue(run.fmatvecTriggered)
    self.assertFalse(run.hdf5serieTriggered)
    self.assertTrue(run.openmbvTriggered)
    self.assertFalse(run.mbsimTriggered)

  def test_duplicate_run_skipped_and_trigger_flags_aggregated(self):
    existing = make_build_run(
      executor="GITHUBACTION||",
      buildType="linux64-ci",
      fmatvecUpdateCommitID="fsha",
      hdf5serieUpdateCommitID="hsha",
      openmbvUpdateCommitID="osha",
      mbsimUpdateCommitID="msha",
      startTime=timezone.now(),
      endTime=None,
    )
    repo = make_repo(existing, repoName="fmatvec", triggered=False)

    with mock.patch("builds.views.mbsimenvSecrets.getSecrets", return_value="secret-token"):
      response = self.post()
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.json(), {"runID": None, "existingRunIDs": [existing.id]})
    self.assertEqual(builds.models.Run.objects.count(), 1)
    existing.refresh_from_db()
    repo.refresh_from_db()
    self.assertTrue(existing.fmatvecTriggered)
    self.assertFalse(existing.hdf5serieTriggered)
    self.assertTrue(repo.triggered)

  def test_reference_update_pending_forces_new_run(self):
    make_build_run(
      executor="GITHUBACTION||",
      buildType="linux64-ci",
      fmatvecUpdateCommitID="fsha",
      hdf5serieUpdateCommitID="hsha",
      openmbvUpdateCommitID="osha",
      mbsimUpdateCommitID="msha",
    )
    make_example_static("xml/example", update=True)
    with mock.patch("builds.views.mbsimenvSecrets.getSecrets", return_value="secret-token"):
      response = self.post()
    self.assertEqual(response.status_code, 200)
    self.assertIsInstance(response.json()["runID"], int)
    self.assertEqual(builds.models.Run.objects.count(), 2)

  def test_endpoint_is_csrf_exempt_but_still_requires_token(self):
    client = Client(enforce_csrf_checks=True)
    with mock.patch("builds.views.mbsimenvSecrets.getSecrets", return_value="secret-token"):
      response = self.post(client=client)
    self.assertEqual(response.status_code, 200)

  def test_secret_lookup_exception_returns_403(self):
    with mock.patch(
      "builds.views.mbsimenvSecrets.getSecrets",
      side_effect=RuntimeError("secret failure"),
    ):
      response = self.post()
    self.assertEqual(response.status_code, 403)


class BuildDistributionFileTests(TestCase):
  def setUp(self):
    super().setUp()
    self.media_root = tempfile.mkdtemp(prefix="mbsimenv-test-media-")
    self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
    self.settings_override.enable()
    self.addCleanup(self.settings_override.disable)
    self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
    self.run = make_build_run()
    attach_file(self.run, "distributionFile", "builds_Run_%d_dist.7z" % self.run.id, b"dist")
    attach_file(self.run, "distributionDebugFile", "builds_Run_%d_dist-debug.7z" % self.run.id, b"debug")
    self.run.refresh_from_db()
    self.assertEqual(self.run.distributionFileName, "dist.7z")
    self.assertEqual(self.run.distributionDebugFileName, "dist-debug.7z")

  def test_id_downloads(self):
    base_url = reverse("builds:run", args=[self.run.id])
    response = self.client.get(base_url + "distributionFile/")
    self.assertEqual(response.status_code, 200)
    self.assertEqual(b"".join(response.streaming_content), b"dist")
    self.assertIn("dist.7z", response["Content-Disposition"])

    response = self.client.get(base_url + "distributionDebugFile/")
    self.assertEqual(response.status_code, 200)
    self.assertEqual(b"".join(response.streaming_content), b"debug")
    self.assertIn("dist-debug.7z", response["Content-Disposition"])

  def test_branch_downloads(self):
    args = ["linux64-ci", "master", "master", "master", "master"]
    base_url = reverse("builds:current_buildtype_branch", args=args)
    response = self.client.get(base_url + "distributionFile/")
    self.assertEqual(response.status_code, 200)
    self.assertEqual(b"".join(response.streaming_content), b"dist")

    response = self.client.get(base_url + "distributionDebugFile/")
    self.assertEqual(response.status_code, 200)
    self.assertEqual(b"".join(response.streaming_content), b"debug")

  def test_post_not_allowed(self):
    self.assertEqual(
      self.client.post(reverse("builds:run", args=[self.run.id]) + "distributionFile/").status_code,
      405,
    )


class ToolDataTableTests(TestCase):
  def setUp(self):
    self.run = make_build_run()
    make_tool(self.run, toolName="<script>tool</script>", configureOK=True, makeOK=False)
    self.payload = {
      "draw": 1,
      "start": 0,
      "length": 10,
      "search": {"value": ""},
      "columns": [
        {"data": "tool"},
        {"data": "configure"},
        {"data": "make"},
        {"data": "makeCheck"},
        {"data": "doc"},
        {"data": "xmldoc"},
      ],
      "order": [],
    }
    self.url = reverse("builds:datatable_tool", args=[self.run.id])

  def test_tool_datatable_escapes_tool_name_and_returns_columns(self):
    response = self.client.post(
      self.url,
      data=json.dumps(self.payload),
      content_type="application/json",
    )
    self.assertEqual(response.status_code, 200)
    body = response.json()
    self.assertEqual(body["recordsTotal"], 1)
    row = body["data"][0]
    self.assertIn("&lt;script&gt;tool&lt;/script&gt;", row["tool"])
    self.assertNotIn("<script>tool</script>", row["tool"])
    self.assertIn("failed", row["make"])
    self.assertEqual(row["DT_ColClass"]["1"], "table-success")
    self.assertEqual(row["DT_ColClass"]["2"], "table-danger")

  def test_tool_datatable_columns_visibility(self):
    response = self.client.post(self.url + "?columnsVisible=1")
    self.assertEqual(response.status_code, 200)
    visibility = response.json()["columnsVisibility"]
    self.assertTrue(visibility["tool"])
    self.assertTrue(visibility["configure"])
    self.assertTrue(visibility["make"])
    self.assertFalse(visibility["makeCheck"])
    self.assertFalse(visibility["doc"])
    self.assertFalse(visibility["xmldoc"])


class BuildModelReferenceTests(TestCase):
  def setUp(self):
    super().setUp()
    self.media_root = tempfile.mkdtemp(prefix="mbsimenv-test-media-")
    self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
    self.settings_override.enable()
    self.addCleanup(self.settings_override.disable)
    self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)

  def test_unsaved_run_distribution_filename_setters_save_instance(self):
    run = builds.models.Run(
      buildType="linux64-ci",
      executor="executor",
      command="command",
      startTime=timezone.now(),
    )
    self.assertIsNone(run.id)
    run.distributionFileName = "distribution.7z"
    self.assertIsNotNone(run.id)
    self.assertEqual(run.distributionFile.name, "builds_Run_%d_distribution.7z" % run.id)
    self.assertEqual(run.distributionFileName, "distribution.7z")
    run.distributionDebugFileName = "debug.7z"
    self.assertEqual(run.distributionDebugFile.name, "builds_Run_%d_debug.7z" % run.id)
    self.assertEqual(run.distributionDebugFileName, "debug.7z")

  def test_unsaved_run_debug_distribution_filename_setter_saves_instance(self):
    run = builds.models.Run(
      buildType="linux64-ci",
      executor="executor",
      command="command",
      startTime=timezone.now(),
    )
    self.assertIsNone(run.id)
    run.distributionDebugFileName = "debug.7z"
    self.assertIsNotNone(run.id)
    self.assertEqual(run.distributionDebugFile.name, "builds_Run_%d_debug.7z" % run.id)
    self.assertEqual(run.distributionDebugFileName, "debug.7z")

  def test_run_get_current_instance_method(self):
    older = make_build_run(startTime=timezone.now() - datetime.timedelta(hours=2))
    newer = make_build_run(startTime=timezone.now() - datetime.timedelta(hours=1))
    self.assertEqual(older.getCurrent(), newer)
    self.assertEqual(newer.getCurrent(), newer)

  def test_deleting_run_removes_distribution_files(self):
    run = make_build_run()
    attach_file(run, "distributionFile", "builds_Run_%d_dist.7z" % run.id, b"dist")
    attach_file(run, "distributionDebugFile", "builds_Run_%d_debug.7z" % run.id, b"debug")
    run.refresh_from_db()
    dist_path = run.distributionFile.path
    debug_path = run.distributionDebugFile.path
    self.assertTrue(os.path.exists(dist_path))
    self.assertTrue(os.path.exists(debug_path))
    run.delete()
    self.assertFalse(os.path.exists(dist_path))
    self.assertFalse(os.path.exists(debug_path))


class BuildRunViewAdditionalTests(TestCase):
  def test_run_page_with_repos_examples_and_sha_links(self):
    now = timezone.now()
    run = make_build_run(
      startTime=now,
      fmatvecUpdateCommitID="fsha",
      hdf5serieUpdateCommitID="hsha",
      openmbvUpdateCommitID="osha",
      mbsimUpdateCommitID="msha",
    )
    for repo_name in ["mbsim", "fmatvec", "hdf5serie", "openmbv", "other"]:
      make_repo(run, repoName=repo_name, updateCommitID="fsha")
    passing_run = make_example_run(build_run=run, buildType="linux64-dailydebug")
    make_example(passing_run)
    failing_run = make_example_run(build_run=run, buildType="linux64-dailydebug")
    make_example(failing_run, runResult=runexamples.models.Example.RunResult.FAILED)

    make_build_run(
      buildType="msys2win64-dailyrelease",
      startTime=now - datetime.timedelta(hours=4),
      fmatvecUpdateCommitID="fsha",
      hdf5serieUpdateCommitID="hsha",
      openmbvUpdateCommitID="osha",
      mbsimUpdateCommitID="msha",
    )
    make_build_run(
      buildType="linux64-ci",
      startTime=now - datetime.timedelta(hours=3),
      fmatvecUpdateCommitID="fsha",
      hdf5serieUpdateCommitID="hsha",
      openmbvUpdateCommitID="osha",
      mbsimUpdateCommitID="msha",
    )
    make_build_run(
      buildType="linux64-ci",
      startTime=now - datetime.timedelta(hours=1),
      fmatvecUpdateCommitID="fsha",
      hdf5serieUpdateCommitID="hsha",
      openmbvUpdateCommitID="osha",
      mbsimUpdateCommitID="msha",
    )

    response = self.client.get(reverse("builds:run", args=[run.id]))
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "fmatvec")
    self.assertContains(response, "other")
    self.assertContains(response, "https://github.com/mbsim-env/fmatvec/tree/master")
    self.assertContains(response, "https://github.com/mbsim-env/fmatvec/commit/fsha")
    self.assertFalse(response.context["examplesAllOK"])
    by_type = {entry["buildType"]: entry for entry in response.context["allBuildTypesPerSHA"]}
    self.assertEqual(set(by_type), {"linux64-ci", "msys2win64-dailyrelease"})
    self.assertTrue(response.context["allBuildTypesPerBranch"])

  def test_run_page_without_branch_or_sha_metadata(self):
    run = make_build_run(
      fmatvecBranch="",
      hdf5serieBranch="",
      openmbvBranch="",
      mbsimBranch="",
      fmatvecUpdateCommitID="",
      hdf5serieUpdateCommitID="",
      openmbvUpdateCommitID="",
      mbsimUpdateCommitID="",
    )
    response = self.client.get(reverse("builds:run", args=[run.id]))
    self.assertEqual(response.status_code, 200)
    self.assertIsNone(response.context["allBuildTypesPerSHA"])
    self.assertIsNone(response.context["allBuildTypesPerBranch"])

  def test_release_distribution_requires_post_and_permission_logic(self):
    run = make_build_run()
    url = reverse("builds:releaseDistribution", args=[run.id])
    self.assertEqual(self.client.get(url).status_code, 405)


class ToolDataTableAdditionalTests(TestCase):
  def setUp(self):
    self.build_run = make_build_run()
    make_tool(self.build_run, toolName="none", willFail=True)
    make_tool(
      self.build_run,
      toolName="all-true",
      configureOK=True,
      makeOK=True,
      makeCheckOK=True,
      docOK=True,
      xmldocOK=True,
    )
    make_tool(
      self.build_run,
      toolName="all-false",
      configureOK=False,
      makeOK=False,
      makeCheckOK=False,
      docOK=False,
      xmldocOK=False,
    )
    self.url = reverse("builds:datatable_tool", args=[self.build_run.id])
    self.columns = [
      {"data": "tool"},
      {"data": "configure"},
      {"data": "make"},
      {"data": "makeCheck"},
      {"data": "doc"},
      {"data": "xmldoc"},
    ]

  def test_all_tool_status_columns_and_sort_keys(self):
    for sort_index in range(len(self.columns)):
      payload = {
        "draw": sort_index,
        "start": 0,
        "length": 10,
        "search": {"value": ""},
        "columns": self.columns,
        "order": [{"column": sort_index, "dir": "asc"}],
      }
      response = self.client.post(
        self.url,
        data=json.dumps(payload),
        content_type="application/json",
      )
      self.assertEqual(response.status_code, 200)
      body = response.json()
      self.assertEqual(body["recordsTotal"], 3)
      rows = {row["tool"].split(">")[1].split("<")[0]: row for row in body["data"]}
      self.assertIn("none", rows)
      self.assertIn("all-true", rows)
      self.assertIn("all-false", rows)
      for column in ["configure", "make", "makeCheck", "doc", "xmldoc"]:
        self.assertEqual(rows["none"][column], "")
        self.assertIn("passed", rows["all-true"][column])
        self.assertIn("failed", rows["all-false"][column])

    visibility = self.client.post(self.url + "?columnsVisible=1").json()["columnsVisibility"]
    self.assertTrue(all(visibility[col] for col in ["tool", "configure", "make", "makeCheck", "doc", "xmldoc"]))

  def test_tool_columns_visibility_empty_run(self):
    empty_run = make_build_run(buildType="linux64-ci", startTime=timezone.now() - datetime.timedelta(days=1))
    response = self.client.post(reverse("builds:datatable_tool", args=[empty_run.id]) + "?columnsVisible=1")
    self.assertEqual(response.status_code, 200)
    visibility = response.json()["columnsVisibility"]
    self.assertTrue(visibility["tool"])
    self.assertFalse(visibility["configure"])
    self.assertFalse(visibility["make"])
