import datetime
import io
import json
import shutil
import tempfile
import unittest.mock as mock

import h5py
import numpy
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

import runexamples.models
from base.tests.factories import (
  attach_file,
  make_build_run,
  make_compare_result,
  make_compare_result_file,
  make_example,
  make_example_run,
  make_example_static,
  make_repo,
  make_valgrind,
  make_xml_output,
)


def h5_numeric_bytes(dataset="group/dataset", labels=("time", "value"), times=(0.0, 1.0), values=(1.0, 2.0)):
  buf = io.BytesIO()
  with h5py.File(buf, "w") as f:
    data = numpy.column_stack([numpy.array(times, dtype=float), numpy.array(values, dtype=float)])
    d = f.create_dataset(dataset, data=data)
    d.attrs["Column Label"] = numpy.array([label.encode() for label in labels], dtype="S")
  return buf.getvalue()


class TempMediaResultTestCase(TestCase):
  def setUp(self):
    super().setUp()
    self.media_root = tempfile.mkdtemp(prefix="mbsimenv-test-media-")
    self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
    self.settings_override.enable()
    self.addCleanup(self.settings_override.disable)
    self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)


class ResultPageTests(TempMediaResultTestCase):
  def setUp(self):
    super().setUp()
    self.run = make_example_run()
    self.example = make_example(self.run)
    self.valgrind = make_valgrind(self.example)
    self.xml_output = make_xml_output(self.example)
    self.crf = make_compare_result_file(self.example)
    self.compare = make_compare_result(self.crf)

  def test_pages_return_200_and_get_only(self):
    cases = [
      ("runexamples:valgrind", [self.valgrind.id]),
      ("runexamples:xmloutput", [self.example.id]),
      ("runexamples:compareresult", [self.example.id]),
      ("runexamples:differenceplot", [self.compare.id]),
    ]
    for name, args in cases:
      with self.subTest(name=name):
        url = reverse(name, args=args)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.head(url).status_code, 200)
        self.assertEqual(self.client.post(url).status_code, 405)

  def test_xml_and_compare_navigation_redirects(self):
    t1 = timezone.now() - datetime.timedelta(hours=2)
    t2 = timezone.now() - datetime.timedelta(hours=1)
    run1 = make_example_run(startTime=t1)
    run2 = make_example_run(startTime=t2)
    ex1 = make_example(run1, exampleName="xml/nav")
    ex2 = make_example(run2, exampleName="xml/nav")

    response = self.client.get(reverse("runexamples:xmloutput", args=[ex1.id]) + "?next=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(response["Location"], reverse("runexamples:xmloutput", args=[ex2.id]))

    response = self.client.get(reverse("runexamples:xmloutput", args=[ex1.id]) + "?current=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(response["Location"], reverse("runexamples:xmloutput", args=[ex2.id]))

    response = self.client.get(reverse("runexamples:xmloutput", args=[ex2.id]) + "?previous=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(response["Location"], reverse("runexamples:xmloutput", args=[ex1.id]))

    response = self.client.get(reverse("runexamples:compareresult", args=[ex1.id]) + "?next=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(response["Location"], reverse("runexamples:compareresult", args=[ex2.id]))

    response = self.client.get(reverse("runexamples:compareresult", args=[ex1.id]) + "?current=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(response["Location"], reverse("runexamples:compareresult", args=[ex2.id]))

    response = self.client.get(reverse("runexamples:compareresult", args=[ex2.id]) + "?previous=1")
    self.assertEqual(response.status_code, 302)
    self.assertEqual(response["Location"], reverse("runexamples:compareresult", args=[ex1.id]))


class CompareResultModelTests(TestCase):
  def test_compare_result_navigation(self):
    t1 = timezone.now() - datetime.timedelta(hours=3)
    t2 = timezone.now() - datetime.timedelta(hours=2)
    t3 = timezone.now() - datetime.timedelta(hours=1)
    build1 = make_build_run(startTime=t1)
    build2 = make_build_run(startTime=t2)
    run1 = make_example_run(build_run=build1, startTime=t1)
    run2 = make_example_run(build_run=build2, startTime=t2)
    run3 = make_example_run(build_run=None, startTime=t3, buildType="linux64-ci")
    ex1 = make_example(run1, exampleName="xml/cmp")
    ex2 = make_example(run2, exampleName="xml/cmp")
    ex3 = make_example(run3, exampleName="xml/cmp")
    crf1 = make_compare_result_file(ex1, h5Filename="same.h5")
    crf2 = make_compare_result_file(ex2, h5Filename="same.h5")
    crf3 = make_compare_result_file(ex3, h5Filename="same.h5")
    c1 = make_compare_result(crf1, dataset="d", label="l")
    c2 = make_compare_result(crf2, dataset="d", label="l")
    c3 = make_compare_result(crf3, dataset="d", label="l")

    self.assertEqual(c1.getCurrent(), c2)
    self.assertEqual(c1.getNext(), c2)
    self.assertEqual(c2.getPrevious(), c1)
    self.assertEqual(c2.getNext(), c2)
    self.assertEqual(c3.getCurrent(), c3)


class ValgrindDataTableTests(TempMediaResultTestCase):
  def setUp(self):
    super().setUp()
    self.run = make_example_run()
    self.example = make_example(self.run)
    self.valgrind = make_valgrind(self.example)
    self.error = runexamples.models.ValgrindError.objects.create(
      valgrind=self.valgrind,
      kind="<script>bad kind</script>",
      suppressionRawText="<suppression>",
    )
    self.what = runexamples.models.ValgrindWhatAndStack.objects.create(
      valgrindError=self.error,
      nr=1,
      what="invalid read",
    )
    self.frame = runexamples.models.ValgrindFrame.objects.create(
      whatAndStack=self.what,
      nr=1,
      obj="<script>library</script>",
      fn="<b>function</b>",
      dir="/mbsim-env/mbsim/src",
      file="file.cpp",
      line=12,
    )

  def test_valgrind_error_datatable_escapes_input(self):
    url = reverse("runexamples:datatable_valgrinderror", args=[self.valgrind.id])
    payload = {
      "draw": 1,
      "start": 0,
      "length": 10,
      "search": {"value": ""},
      "columns": [{"data": "kind"}, {"data": "detail"}],
      "order": [],
    }
    response = self.client.post(url, data=json.dumps(payload), content_type="application/json")
    self.assertEqual(response.status_code, 200)
    row = response.json()["data"][0]
    self.assertIn("&lt;script&gt;bad kind&lt;/script&gt;", row["kind"])
    self.assertIn("&lt;suppression&gt;", row["kind"])
    self.assertNotIn("<script>bad kind</script>", row["kind"])
    self.assertIn("invalid read", row["detail"])
    self.assertIn("valgrindStackTable_%d" % self.what.id, row["detail"])

  def test_valgrind_stack_datatable_escapes_input(self):
    url = reverse("runexamples:datatable_valgrindstack", args=[self.what.id])
    payload = {
      "draw": 1,
      "start": 0,
      "length": 10,
      "search": {"value": ""},
      "columns": [{"data": "fileLine"}, {"data": "function"}, {"data": "library"}],
      "order": [],
    }
    response = self.client.post(url, data=json.dumps(payload), content_type="application/json")
    self.assertEqual(response.status_code, 200)
    row = response.json()["data"][0]
    self.assertIn("file.cpp:12", row["fileLine"])
    self.assertIn("&lt;b&gt;function&lt;/b&gt;", row["function"])
    self.assertIn("&lt;script&gt;library&lt;/script&gt;", row["library"])
    self.assertNotIn("<script>library</script>", row["library"])


class XMLAndCompareDataTableTests(TempMediaResultTestCase):
  def test_xml_output_datatable(self):
    run = make_example_run()
    example = make_example(run)
    make_xml_output(example, filename="<script>file.xml</script>", resultOK=True)
    make_xml_output(example, filename="failed.xml", resultOK=False)
    url = reverse("runexamples:datatable_xmloutput", args=[example.id])
    payload = {
      "draw": 1,
      "start": 0,
      "length": 10,
      "search": {"value": ""},
      "columns": [{"data": "file"}, {"data": "result"}],
      "order": [],
    }
    response = self.client.post(url, data=json.dumps(payload), content_type="application/json")
    self.assertEqual(response.status_code, 200)
    rows = response.json()["data"]
    self.assertEqual(len(rows), 2)
    self.assertIn("&lt;script&gt;file.xml&lt;/script&gt;", rows[0]["file"])
    self.assertNotIn("<script>file.xml</script>", rows[0]["file"])
    self.assertTrue(all("passed" in row["result"] or "failed" in row["result"] for row in rows))

  def test_compare_result_datatable_escapes_and_handles_special_results(self):
    run = make_example_run()
    example = make_example(run)
    crf = make_compare_result_file(example)
    make_compare_result(
      crf,
      dataset="<script>dataset</script>",
      label="<b>label</b>",
      result=runexamples.models.CompareResult.Result.PASSED,
    )
    make_compare_result(
      crf,
      dataset="missing",
      label="missing-label",
      result=runexamples.models.CompareResult.Result.FILENOTINCUR,
    )
    url = reverse("runexamples:datatable_compareresult", args=[example.id])
    payload = {
      "draw": 1,
      "start": 0,
      "length": 10,
      "search": {"value": ""},
      "columns": [
        {"data": "h5file"},
        {"data": "dataset"},
        {"data": "label"},
        {"data": "result"},
      ],
      "order": [],
    }
    response = self.client.post(url, data=json.dumps(payload), content_type="application/json")
    self.assertEqual(response.status_code, 200)
    rows = response.json()["data"]
    passed = next(row for row in rows if "dataset" in row["dataset"])
    self.assertIn("&lt;script&gt;dataset&lt;/script&gt;", passed["dataset"])
    self.assertNotIn("<script>dataset</script>", passed["dataset"])
    self.assertIn("&lt;b&gt;label&lt;/b&gt;", passed["label"])
    self.assertIn("passed", passed["result"])
    file_not_in_cur = next(row for row in rows if "[file not in cur]" in row["dataset"])
    self.assertEqual(file_not_in_cur["label"], "")


class DifferencePlotTests(TempMediaResultTestCase):
  def setUp(self):
    super().setUp()
    self.run = make_example_run()
    self.example = make_example(self.run)
    self.static = make_example_static(self.example.exampleName)
    self.crf = make_compare_result_file(self.example)
    attach_file(
      self.crf,
      "h5File",
      "runexamples_CompareResultFile_%d_data.h5" % self.crf.id,
      h5_numeric_bytes(values=(1.5, 2.5)),
    )
    self.reference = runexamples.models.ExampleStaticReference.objects.create(
      exampleStatic=self.static,
      h5FileSHA1="abc",
    )
    attach_file(
      self.reference,
      "h5File",
      "runexamples_ExampleStaticReference_%d_data.h5" % self.reference.id,
      h5_numeric_bytes(values=(1.0, 2.0)),
    )
    self.compare = make_compare_result(self.crf, dataset="group/dataset", label="value")

  def test_chart_difference_plot_returns_numeric_series(self):
    response = self.client.get(reverse("runexamples:chart_differenceplot", args=[self.compare.id]))
    self.assertEqual(response.status_code, 200)
    data = response.json()
    self.assertEqual(data["reference"], [[0.0, 1.0], [1.0, 2.0]])
    self.assertEqual(data["current"], [[0.0, 1.5], [1.0, 2.5]])
    self.assertEqual(data["abs"], [[0.0, 0.5], [1.0, 0.5]])
    self.assertEqual(len(data["rel"]), 2)

  def test_chart_post_not_allowed(self):
    response = self.client.post(reverse("runexamples:chart_differenceplot", args=[self.compare.id]))
    self.assertEqual(response.status_code, 405)

  def test_all_example_static_json(self):
    response = self.client.get(reverse("runexamples:allExampleStatic"))
    self.assertEqual(response.status_code, 200)
    data = response.json()
    self.assertIn(self.example.exampleName, data)
    entry = data[self.example.exampleName]
    self.assertIsNone(entry["refTime"])
    self.assertEqual(len(entry["references"]), 1)
    self.assertEqual(entry["references"][0]["h5FileName"], "data.h5")
    self.assertEqual(entry["references"][0]["h5FileSHA1"], "abc")
