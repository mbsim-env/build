import datetime
import os
import shutil
import tempfile
import unittest.mock as mock

from django.test import TestCase, override_settings

import service.models
from base.tests.factories import attach_file, make_release


class ServiceModelTests(TestCase):
  def setUp(self):
    super().setUp()
    self.media_root = tempfile.mkdtemp(prefix="mbsimenv-test-media-")
    self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
    self.settings_override.enable()
    self.addCleanup(self.settings_override.disable)
    self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)

  def test_release_debug_filename_setter_and_getter(self):
    rel = service.models.Release(
      platform="linux64",
      createDate=datetime.date.today(),
      versionMajor=3,
      versionMinor=4,
    )
    rel.releaseDebugFileName = "debug.7z"
    self.assertIsNotNone(rel.id)
    self.assertEqual(rel.releaseDebugFileName, "debug.7z")

    rel = make_release(platform="linux64", versionMajor=3, versionMinor=5)
    self.assertIsNone(rel.releaseFileName)
    self.assertIsNone(rel.releaseDebugFileName)
    attach_file(rel, "releaseDebugFile", "service_release_%d_debug.7z" % rel.id, b"debug")
    rel.refresh_from_db()
    self.assertEqual(rel.releaseDebugFileName, "debug.7z")

  def test_deleting_release_removes_files(self):
    rel = make_release(platform="linux64", versionMajor=4, versionMinor=0)
    attach_file(rel, "releaseFile", "service_release_%d_rel.7z" % rel.id, b"rel")
    attach_file(rel, "releaseDebugFile", "service_release_%d_dbg.7z" % rel.id, b"dbg")
    rel.refresh_from_db()
    paths = [rel.releaseFile.path, rel.releaseDebugFile.path]
    self.assertTrue(all(os.path.exists(p) for p in paths))
    rel.delete()
    self.assertFalse(any(os.path.exists(p) for p in paths))

  def test_manual_filename_setter_getter_and_delete(self):
    manual = service.models.Manual(
      id="saved-manual-2",
      manualName="Manual",
      resultOK=True,
      resultOutput="ok",
    )
    manual.manualFileName = "manual.pdf"
    self.assertEqual(manual.manualFileName, "manual.pdf")

    manual = service.models.Manual(
      manualName="Unsaved",
      resultOK=True,
      resultOutput="ok",
    )
    manual.id = None
    def assign_id(obj):
      obj.id = "generated-id"
    with mock.patch.object(manual, "save", side_effect=lambda: assign_id(manual)) as save:
      manual.manualFileName = "manual.pdf"
    save.assert_called_once()
    self.assertEqual(manual.id, "generated-id")
    self.assertEqual(manual.manualFileName, "manual.pdf")

    manual = service.models.Manual.objects.create(
      id="saved-manual",
      manualName="Saved",
      resultOK=True,
      resultOutput="ok",
    )
    attach_file(manual, "manualFile", "service_manual_saved-manual__manual.pdf", b"pdf")
    manual.refresh_from_db()
    self.assertEqual(manual.manualFileName, "manual.pdf")
    path = manual.manualFile.path
    self.assertTrue(os.path.exists(path))
    manual.delete()
    self.assertFalse(os.path.exists(path))

    empty = service.models.Manual.objects.create(
      id="empty-manual",
      manualName="Empty",
      resultOK=False,
      resultOutput="failed",
    )
    self.assertIsNone(empty.manualFileName)

  def test_manual_filter_failed(self):
    service.models.Manual.objects.create(id="ok", manualName="OK", resultOK=True, resultOutput="ok")
    service.models.Manual.objects.create(id="bad", manualName="Bad", resultOK=False, resultOutput="bad")
    self.assertEqual(list(service.models.Manual.objects.filterFailed().values_list("id", flat=True)), ["bad"])
