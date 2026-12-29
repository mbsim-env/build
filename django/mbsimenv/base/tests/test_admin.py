import datetime
import unittest.mock as mock

from django.contrib.admin import site
from django.contrib.sessions.models import Session
from django.test import TestCase
from django.utils import timezone

import base.admin
import builds.models
import service.models


class MBSimEnvAdminTests(TestCase):
  def test_model_admin_builds_inlines_and_inline_admin(self):
    model_admin = base.admin.MBSimEnvModelAdmin(builds.models.Run, site)
    inlines = model_admin.get_inlines(request=None, obj=None)
    self.assertTrue(inlines)
    inline = inlines[0](builds.models.Run, site)
    self.assertFalse(inline.has_add_permission(request=None, obj=None))
    self.assertIn(inline.model, [builds.models.Tool, builds.models.Repos, __import__('runexamples.models', fromlist=['Run']).Run])

  def test_inline_admin_falls_back_to_pk_when_no_inline_fields(self):
    inline = base.admin._MBSimEnvInlineModelAdmin(
      builds.models.Run,
      site,
      relatedModel=service.models.Release,
    )
    self.assertEqual(inline.fields, ["id"])

  def test_session_admin_decodes_session_data(self):
    session = Session.objects.create(
      session_key="test-session-key",
      session_data="eyJhIjogMX0=",
      expire_date=timezone.now() + datetime.timedelta(days=1),
    )
    admin = base.admin.SessionAdmin(Session, site)
    with mock.patch.object(Session, "get_decoded", return_value={"a": 1}) as get_decoded:
      self.assertEqual(admin.decoded_session_data(session), {"a": 1})
    get_decoded.assert_called_once()
