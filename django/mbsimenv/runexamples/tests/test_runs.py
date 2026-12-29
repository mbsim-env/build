import datetime
import json
import unittest.mock as mock
import urllib.parse

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

import runexamples.models
from base.tests.factories import (
  make_build_run,
  make_client,
  make_example,
  make_example_run,
  make_example_static,
)


class RunExampleModelTests(TestCase):
  def test_run_navigation_with_and_without_build_run(self):
    build_run = make_build_run()
    t1 = timezone.now() - datetime.timedelta(hours=2)
    t2 = timezone.now() - datetime.timedelta(hours=1)
    first = make_example_run(build_run=build_run, startTime=t1)
    second = make_example_run(build_run=build_run, startTime=t2)
    standalone = make_example_run(build_run=None, startTime=timezone.now())

    self.assertEqual(first.getCurrent(), second)
    self.assertEqual(first.getNext(), second)
    self.assertEqual(second.getPrevious(), first)
    self.assertEqual(second.getNext(), second)
    self.assertEqual(standalone.getCurrent(), standalone)

  def test_example_navigation(self):
    t1 = timezone.now() - datetime.timedelta(hours=3)
    t2 = timezone.now() - datetime.timedelta(hours=2)
    t3 = timezone.now() - datetime.timedelta(hours=1)
    build1 = make_build_run()
    build2 = make_build_run(startTime=t2)
    run1 = make_example_run(build_run=build1, startTime=t1)
    run2 = make_example_run(build_run=build2, startTime=t2)
    run3 = make_example_run(build_run=None, startTime=t3, buildType="linux64-ci")
    ex1 = make_example(run1, exampleName="xml/nav")
    ex2 = make_example(run2, exampleName="xml/nav")
    ex3 = make_example(run3, exampleName="xml/nav", runResult=runexamples.models.Example.RunResult.FAILED)
    make_example(run1, exampleName="xml/other")

    self.assertEqual(ex1.getCurrent(), ex2)
    self.assertEqual(ex1.getNext(), ex2)
    self.assertEqual(ex2.getPrevious(), ex1)
    self.assertEqual(ex2.getNext(), ex2)
    self.assertEqual(ex1.getPrevious(), ex1)
    self.assertEqual(ex3.getCurrent(), ex3)
    self.assertEqual(ex1.getNext().exampleName, "xml/nav")


class RunExampleViewTests(TestCase):
  def test_run_page_escapes_executor_and_command(self):
    run = make_example_run(
      executor='GITHUBACTION|javascript:alert(1)|<script>alert("x")</script>',
      command="cmd <script>evil</script>",
    )
    response = self.client.get(reverse("runexamples:run", args=[run.id]))
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "&lt;script&gt;evil&lt;/script&gt;")
    self.assertNotContains(response, "<script>evil</script>")
    self.assertNotContains(response, 'href="javascript:alert(1)"')
    self.assertContains(response, "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;")

  def test_run_page_methods(self):
    run = make_example_run()
    self.assertEqual(self.client.head(reverse("runexamples:run", args=[run.id])).status_code, 200)
    self.assertEqual(self.client.post(reverse("runexamples:run", args=[run.id])).status_code, 405)

  def test_run_navigation_redirects(self):
    t1 = timezone.now() - datetime.timedelta(hours=2)
    t2 = timezone.now() - datetime.timedelta(hours=1)
    first = make_example_run(startTime=t1)
    second = make_example_run(startTime=t2)

    response = self.client.get(reverse("runexamples:run", args=[first.id]) + "?next=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(response["Location"], reverse("runexamples:run", args=[second.id]))

    response = self.client.get(reverse("runexamples:run", args=[second.id]) + "?previous=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(response["Location"], reverse("runexamples:run", args=[first.id]))

    response = self.client.get(reverse("runexamples:run", args=[first.id]) + "?current=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(
      response["Location"],
      reverse("runexamples:current_buildtype", args=["linux64-dailydebug"]),
    )

  def test_run_navigation_current_with_build_run(self):
    build_run = make_build_run()
    t1 = timezone.now() - datetime.timedelta(hours=2)
    t2 = timezone.now() - datetime.timedelta(hours=1)
    first = make_example_run(build_run=build_run, startTime=t1)
    make_example_run(build_run=build_run, startTime=t2)
    response = self.client.get(reverse("runexamples:run", args=[first.id]) + "?current=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(
      response["Location"],
      reverse(
        "runexamples:current_buildtype_branch",
        args=["linux64-dailydebug", "master", "master", "master", "master"],
      ),
    )

  def test_current_runexample_views(self):
    build_run = make_build_run()
    run = make_example_run(build_run=build_run)
    response = self.client.get(reverse("runexamples:current_buildtype", args=["linux64-dailydebug"]))
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "linux64-dailydebug")

    response = self.client.get(
      reverse(
        "runexamples:current_buildtype_branch",
        args=["linux64-dailydebug", "master", "master", "master", "master"],
      )
    )
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "linux64-dailydebug")


class RefUpdateTests(TestCase):
  def setUp(self):
    self.example_name = "example name"
    self.url = reverse("runexamples:ref_update", args=[self.example_name])

  def test_requires_post_and_permission(self):
    self.assertEqual(self.client.get(self.url).status_code, 405)
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=False):
      response = self.client.post(
        self.url,
        data=json.dumps({"update": True}),
        content_type="application/json",
      )
    self.assertEqual(response.status_code, 403)

  def test_creates_and_updates_example_static(self):
    client, _ = make_client()
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=False):
      response = client.post(
        self.url,
        data=json.dumps({"update": True}),
        content_type="application/json",
      )
    self.assertEqual(response.status_code, 200)
    static = runexamples.models.ExampleStatic.objects.get(exampleName=self.example_name)
    self.assertTrue(static.update)

    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=False):
      response = client.post(
        self.url,
        data=json.dumps({"update": False}),
        content_type="application/json",
      )
    self.assertEqual(response.status_code, 200)
    static.refresh_from_db()
    self.assertFalse(static.update)
    self.assertEqual(runexamples.models.ExampleStatic.objects.count(), 1)

  def test_quoted_example_name_is_unquoted(self):
    client, _ = make_client()
    url = "/runexamples/db/refUpdate/" + urllib.parse.quote("quoted name", safe="") + "/"
    with mock.patch("base.helper.GithubCache.getUserInMbsimenvOrg", return_value=False):
      response = client.post(
        url,
        data=json.dumps({"update": True}),
        content_type="application/json",
      )
    self.assertEqual(response.status_code, 200)
    self.assertTrue(
      runexamples.models.ExampleStatic.objects.filter(exampleName="quoted name", update=True).exists()
    )


class ExampleDataTableTests(TestCase):
  def setUp(self):
    self.run = make_example_run()
    make_example_static("<b>special</b>", refTime=datetime.timedelta(seconds=10))
    self.example = make_example(
      self.run,
      exampleName="<b>special</b>",
      time=datetime.timedelta(seconds=12),
    )
    self.url = reverse("runexamples:datatable_example", args=[self.run.id])
    self.payload = {
      "draw": 1,
      "start": 0,
      "length": 10,
      "search": {"value": ""},
      "columns": [
        {"data": "example"},
        {"data": "run"},
        {"data": "time"},
        {"data": "refTime"},
        {"data": "guiTest"},
        {"data": "ref"},
        {"data": "webApp"},
        {"data": "dep"},
        {"data": "xmlOut"},
      ],
      "order": [],
    }

  def test_example_datatable_escapes_example_name(self):
    response = self.client.post(
      self.url,
      data=json.dumps(self.payload),
      content_type="application/json",
    )
    self.assertEqual(response.status_code, 200)
    body = response.json()
    self.assertEqual(body["recordsTotal"], 1)
    row = body["data"][0]
    self.assertIn("&lt;b&gt;special&lt;/b&gt;", row["example"])
    self.assertNotIn("<b>special</b>", row["example"])
    self.assertIn("passed", row["run"])
    self.assertIn("no reference", row["ref"])
    self.assertEqual(row["time"], "0:00:12")
    self.assertEqual(row["refTime"], "0:00:10")
    self.assertEqual(row["webApp"], "")

  def test_example_datatable_filters_by_search(self):
    make_example(self.run, exampleName="xml/other")
    payload = dict(self.payload, search={"value": "special"})
    response = self.client.post(self.url, data=json.dumps(payload), content_type="application/json")
    body = response.json()
    self.assertEqual(body["recordsTotal"], 2)
    self.assertEqual(body["recordsFiltered"], 1)
    self.assertEqual(len(body["data"]), 1)

  def test_example_datatable_columns_visibility(self):
    response = self.client.post(self.url + "?columnsVisible=1")
    self.assertEqual(response.status_code, 200)
    vis = response.json()["columnsVisibility"]
    self.assertTrue(vis["example"])
    self.assertTrue(vis["run"])
    self.assertTrue(vis["time"])
    self.assertTrue(vis["refTime"])
    self.assertFalse(vis["webApp"])
