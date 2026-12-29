import datetime
import os
import shutil
import tempfile

from django.test import TestCase, override_settings

import runexamples.models
from base.tests.factories import (
  attach_file,
  make_build_run,
  make_compare_result,
  make_compare_result_file,
  make_example,
  make_example_run,
  make_example_static,
  make_valgrind,
)


class TempMediaModelsTestCase(TestCase):
  def setUp(self):
    super().setUp()
    self.media_root = tempfile.mkdtemp(prefix="mbsimenv-test-media-")
    self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
    self.settings_override.enable()
    self.addCleanup(self.settings_override.disable)
    self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)


class RunManagerAndFileTests(TempMediaModelsTestCase):
  def test_run_manager_filter_failed(self):
    make_example_run(coverageOK=False, examplesFailed=0)
    make_example_run(coverageOK=True, examplesFailed=2)
    make_example_run(coverageOK=True, examplesFailed=0)
    make_example_run(coverageOK=None, examplesFailed=0)
    self.assertEqual(runexamples.models.Run.objects.filterFailed().count(), 2)

  def test_run_coverage_filename_setter_getter_and_delete(self):
    run = runexamples.models.Run(
      buildType="linux64-dailydebug",
      executor="executor",
      command="command",
      startTime=datetime.datetime.now(datetime.timezone.utc),
    )
    run.coverageFileName = "coverage.info"
    self.assertIsNotNone(run.id)
    self.assertEqual(run.coverageFileName, "coverage.info")

    run = make_example_run()
    self.assertIsNone(run.coverageFileName)
    attach_file(run, "coverageFile", "runexamples_Run_%d_cov.info" % run.id, b"lcov")
    run.refresh_from_db()
    self.assertEqual(run.coverageFileName, "cov.info")
    path = run.coverageFile.path
    self.assertTrue(os.path.exists(path))
    run.delete()
    self.assertFalse(os.path.exists(path))

  def test_run_nr_failed_and_delete_handler_without_file(self):
    run = make_example_run(coverageOK=False, examplesFailed=1)
    ex = make_example(run, runResult=runexamples.models.Example.RunResult.FAILED)
    self.assertEqual(run.nrFailed(), 2)
    self.assertEqual(run.nrAll(), 2)
    run.coverageOK = True
    ex.runResult = runexamples.models.Example.RunResult.PASSED
    ex.save()
    run.save()
    self.assertEqual(run.nrFailed(), 0)
    run.delete()

  def test_standalone_run_navigation_returns_self_when_no_neighbor(self):
    run = make_example_run(build_run=None, buildType="standalone-only")
    self.assertEqual(run.getPrevious(), run)
    self.assertEqual(run.getNext(), run)

  def test_example_manager_filter_failed(self):
    run = make_example_run()
    make_example(run, exampleName="pass", runResult=runexamples.models.Example.RunResult.PASSED)
    make_example(run, exampleName="failed", runResult=runexamples.models.Example.RunResult.FAILED)
    make_example(run, exampleName="warning", runResult=runexamples.models.Example.RunResult.WARNING)
    make_example(
      run,
      exampleName="gui",
      runResult=runexamples.models.Example.RunResult.PASSED,
      guiTestHdf5serieOK=runexamples.models.Example.GUITestResult.FAILED,
    )
    make_example(run, exampleName="results", runResult=runexamples.models.Example.RunResult.PASSED, resultsFailed=1)
    make_example(run, exampleName="xml", runResult=runexamples.models.Example.RunResult.PASSED, xmlOutputsFailed=1)
    make_example(run, exampleName="willfail", runResult=runexamples.models.Example.RunResult.FAILED, willFail=True)
    self.assertEqual(
      set(run.examples.filterFailed().values_list("exampleName", flat=True)),
      {"failed", "warning", "gui", "results", "xml"},
    )

  def test_xml_output_manager_filter_failed(self):
    run = make_example_run()
    example = make_example(run)
    out_ok = runexamples.models.XMLOutput.objects.create(
      example=example, filename="ok.xml", resultOK=True, resultOutput="ok"
    )
    out_bad = runexamples.models.XMLOutput.objects.create(
      example=example, filename="bad.xml", resultOK=False, resultOutput="bad"
    )
    self.assertEqual(list(example.xmlOutputs.filterFailed()), [out_bad])
    self.assertIn(out_ok, example.xmlOutputs.all())


class StaticReferenceModelTests(TempMediaModelsTestCase):
  def test_example_static_reference_filename_setter_getter_and_delete(self):
    static = make_example_static("ref/model")
    ref = runexamples.models.ExampleStaticReference(
      exampleStatic=static,
      h5FileSHA1="sha1",
    )
    ref.h5FileName = "data.h5"
    self.assertIsNotNone(ref.id)
    self.assertEqual(ref.h5FileName, "data.h5")

    ref = runexamples.models.ExampleStaticReference.objects.create(
      exampleStatic=static,
      h5FileSHA1="sha2",
    )
    self.assertIsNone(ref.h5FileName)
    attach_file(
      ref,
      "h5File",
      "runexamples_ExampleStaticReference_%d_data.h5" % ref.id,
      b"h5",
    )
    ref.refresh_from_db()
    self.assertEqual(ref.h5FileName, "data.h5")
    path = ref.h5File.path
    self.assertTrue(os.path.exists(path))
    ref.delete()
    self.assertFalse(os.path.exists(path))


class ValgrindManagerTests(TestCase):
  def test_error_and_warning_filters(self):
    run = make_example_run()
    example = make_example(run)
    valgrind = make_valgrind(example)
    error = runexamples.models.ValgrindError.objects.create(
      valgrind=valgrind, kind="InvalidRead", suppressionRawText=""
    )
    leak = runexamples.models.ValgrindError.objects.create(
      valgrind=valgrind, kind="Leak_DefinitelyLost", suppressionRawText=""
    )
    warning = runexamples.models.ValgrindError.objects.create(
      valgrind=valgrind, kind="Leak_StillReachable", suppressionRawText=""
    )
    self.assertEqual(
      set(runexamples.models.ValgrindError.objects.filterErrors()),
      {error, leak},
    )
    self.assertEqual(
      list(runexamples.models.ValgrindError.objects.filterWarnings()),
      [warning],
    )


class CompareResultModelExtraTests(TempMediaModelsTestCase):
  def test_compare_result_manager_filter_failed(self):
    run = make_example_run()
    example = make_example(run)
    crf = make_compare_result_file(example)
    passed = make_compare_result(crf, result=runexamples.models.CompareResult.Result.PASSED)
    failed = make_compare_result(crf, result=runexamples.models.CompareResult.Result.FAILED)
    self.assertEqual(list(runexamples.models.CompareResult.objects.filterFailed()), [failed])
    self.assertNotIn(passed, runexamples.models.CompareResult.objects.filterFailed())

  def test_compare_result_file_filename_validation_and_delete(self):
    run = make_example_run()
    example = make_example(run)
    crf = make_compare_result_file(example, h5Filename="expected.h5")
    self.assertIsNone(crf.h5FileName)
    attach_file(
      crf,
      "h5File",
      "runexamples_CompareResultFile_%d_wrong.h5" % crf.id,
      b"h5",
    )
    crf.refresh_from_db()
    with self.assertRaises(RuntimeError):
      crf.h5FileName
    with self.assertRaises(RuntimeError):
      crf.h5FileName = "other.h5"

    crf = runexamples.models.CompareResultFile(example=example, h5Filename="same.h5")
    self.assertIsNone(crf.id)
    crf.h5FileName = "same.h5"
    self.assertIsNotNone(crf.id)
    self.assertEqual(crf.h5FileName, "same.h5")

    crf = make_compare_result_file(example, h5Filename="delete.h5")
    attach_file(
      crf,
      "h5File",
      "runexamples_CompareResultFile_%d_delete.h5" % crf.id,
      b"h5",
    )
    crf.refresh_from_db()
    path = crf.h5File.path
    self.assertTrue(os.path.exists(path))
    crf.delete()
    self.assertFalse(os.path.exists(path))

  def test_compare_result_standalone_navigation(self):
    t1 = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=3)
    t2 = t1 + datetime.timedelta(hours=1)
    t3 = t2 + datetime.timedelta(hours=1)
    run1 = make_example_run(build_run=None, buildType="linux64-ci", startTime=t1)
    run2 = make_example_run(build_run=None, buildType="linux64-ci", startTime=t2)
    run3 = make_example_run(build_run=None, buildType="linux64-ci", startTime=t3)
    ex1 = make_example(run1, exampleName="xml/standalone")
    ex2 = make_example(run2, exampleName="xml/standalone")
    ex3 = make_example(run3, exampleName="xml/standalone")
    c1 = make_compare_result(
      make_compare_result_file(ex1, h5Filename="same.h5"), dataset="d", label="l"
    )
    c2 = make_compare_result(
      make_compare_result_file(ex2, h5Filename="same.h5"), dataset="d", label="l"
    )
    c3 = make_compare_result(
      make_compare_result_file(ex3, h5Filename="same.h5"), dataset="d", label="l"
    )
    self.assertEqual(c2.getCurrent(), c3)
    self.assertEqual(c2.getNext(), c3)
    self.assertEqual(c3.getNext(), c3)
    self.assertEqual(c2.getPrevious(), c1)
    self.assertEqual(c1.getPrevious(), c1)
