import json

from django.test import RequestFactory, TestCase, override_settings

import base.views
from base.tests.factories import make_build_run


class RunDataTable(base.views.DataTable):
  def queryset(self):
    return self.__class__.model.objects.all()

  def searchField(self):
    return "buildType"

  def rowClass(self, ds):
    return "row-%s" % ds.buildType

  def colData_buildType(self, ds):
    return ds.buildType

  def colClass_buildType(self, ds):
    return "class-buildtype"

  def colData_executor(self, ds):
    return ds.executor

  def columnsVisibility(self):
    return {"buildType": True, "executor": False}


class DataTableTests(TestCase):
  @classmethod
  def setUpTestData(cls):
    cls.runs = [
      make_build_run(buildType="alpha-ci", executor="e1"),
      make_build_run(buildType="beta-ci", executor="e2"),
      make_build_run(buildType="alpha-daily", executor="e3"),
    ]
    RunDataTable.model = cls.runs[0].__class__

  def setUp(self):
    self.factory = RequestFactory()
    self.url = "/test-datatable/"

  def request_json(self, payload, query=""):
    request = self.factory.post(
      self.url + query,
      data=json.dumps(payload),
      content_type="application/json",
    )
    return RunDataTable.as_view()(request)

  def base_payload(self, **kwargs):
    payload = {
      "draw": 3,
      "start": 0,
      "length": 10,
      "search": {"value": ""},
      "columns": [{"data": "buildType"}, {"data": "executor"}],
      "order": [],
    }
    payload.update(kwargs)
    return payload

  def test_response_shape_and_cell_classes(self):
    response = self.request_json(self.base_payload())
    self.assertEqual(response.status_code, 200)
    body = json.loads(response.content)
    self.assertEqual(body["draw"], 3)
    self.assertEqual(body["recordsTotal"], 3)
    self.assertEqual(body["recordsFiltered"], 3)
    self.assertEqual(len(body["data"]), 3)
    first = body["data"][0]
    self.assertEqual(first["buildType"], "alpha-ci")
    self.assertEqual(first["executor"], "e1")
    self.assertEqual(first["DT_RowClass"], "row-alpha-ci")
    self.assertEqual(first["DT_ColClass"], {"0": "class-buildtype"})

  def test_search_filters_records(self):
    response = self.request_json(self.base_payload(search={"value": "alpha"}))
    body = json.loads(response.content)
    self.assertEqual(body["recordsTotal"], 3)
    self.assertEqual(body["recordsFiltered"], 2)
    self.assertEqual({row["buildType"] for row in body["data"]}, {"alpha-ci", "alpha-daily"})

  def test_order_ascending_and_descending(self):
    asc = self.request_json(self.base_payload(order=[{"column": 0, "dir": "asc"}]))
    asc_types = [row["buildType"] for row in json.loads(asc.content)["data"]]
    self.assertEqual(asc_types, ["alpha-ci", "alpha-daily", "beta-ci"])

    desc = self.request_json(self.base_payload(order=[{"column": 0, "dir": "desc"}]))
    desc_types = [row["buildType"] for row in json.loads(desc.content)["data"]]
    self.assertEqual(desc_types, ["beta-ci", "alpha-daily", "alpha-ci"])

  def test_pagination_and_unlimited_length(self):
    response = self.request_json(self.base_payload(start=1, length=1))
    body = json.loads(response.content)
    self.assertEqual([row["buildType"] for row in body["data"]], ["beta-ci"])

    all_rows = self.request_json(self.base_payload(length=-1))
    self.assertEqual(len(json.loads(all_rows.content)["data"]), 3)

  def test_columns_visibility_branch(self):
    response = self.request_json(self.base_payload(), query="?columnsVisible=1")
    self.assertEqual(response.status_code, 200)
    self.assertEqual(
      json.loads(response.content),
      {"columnsVisibility": {"buildType": True, "executor": False}},
    )

  def test_columns_visibility_without_implementation_returns_none(self):
    class NoVisibilityDataTable(base.views.DataTable):
      def queryset(self):
        return self.__class__.model.objects.all()

      def searchField(self):
        return "buildType"

      def colData_buildType(self, ds):
        return ds.buildType

    NoVisibilityDataTable.model = self.runs[0].__class__
    request = self.factory.post(self.url + "?columnsVisible=1")
    response = NoVisibilityDataTable.as_view()(request)
    self.assertEqual(response.status_code, 200)
    self.assertEqual(json.loads(response.content), {"columnsVisibility": None})

  def test_get_method_not_allowed(self):
    response = RunDataTable.as_view()(self.factory.get(self.url))
    self.assertEqual(response.status_code, 405)

  def test_invalid_column_returns_controlled_error_row_without_traceback(self):
    response = self.request_json(
      self.base_payload(columns=[{"data": "missingColumn"}, {"data": "buildType"}])
    )
    self.assertEqual(response.status_code, 200)
    body = json.loads(response.content)
    self.assertEqual(body["draw"], 3)
    self.assertEqual(body["recordsTotal"], 1)
    self.assertEqual(body["recordsFiltered"], 1)
    self.assertEqual(body["data"][0]["DT_RowClass"], "table-danger")
    self.assertEqual(
      body["data"][0]["missingColumn"],
      "Internal error: please report this site to the webmaster",
    )
    self.assertEqual(body["data"][0]["buildType"], "")
    self.assertNotIn("Traceback", response.content.decode())


class DataTableAdditionalBranchTests(TestCase):
  @classmethod
  def setUpTestData(cls):
    cls.build_run = make_build_run(buildType="alpha-ci")

  def base_payload(self, **kwargs):
    payload = {
      "draw": 1,
      "start": 0,
      "length": 10,
      "search": {"value": ""},
      "columns": [{"data": "buildType"}],
      "order": [],
    }
    payload.update(kwargs)
    return payload

  def test_explicit_col_sort_key_is_used(self):
    class SortKeyDataTable(RunDataTable):
      def colSortKey_buildType(self, ds):
        return "z-" + ds.buildType

    SortKeyDataTable.model = self.build_run.__class__
    request = RequestFactory().post(
      "/dt/",
      data=json.dumps({
        "draw": 1,
        "start": 0,
        "length": 10,
        "search": {"value": ""},
        "columns": [{"data": "buildType"}],
        "order": [{"column": 0, "dir": "asc"}],
      }),
      content_type="application/json",
    )
    response = SortKeyDataTable.as_view()(request)
    self.assertEqual(response.status_code, 200)
    self.assertEqual(json.loads(response.content)["data"][0]["buildType"], "alpha-ci")

  def test_debug_error_response_contains_escaped_traceback(self):
    request = RequestFactory().post(
      "/test-datatable/",
      data=json.dumps(self.base_payload(columns=[{"data": "missingColumn"}])),
      content_type="application/json",
    )
    RunDataTable.model = self.build_run.__class__
    with override_settings(DEBUG=True):
      response = RunDataTable.as_view()(request)
    body = json.loads(response.content)
    self.assertIn("Traceback", body["data"][0]["missingColumn"])
    self.assertEqual(body["data"][0]["DT_RowClass"], "table-danger")
