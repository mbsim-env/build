import datetime

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import Client
from django.utils import timezone

import builds.models
import runexamples.models
import service.models


def make_user(username="tester", password="password"):
  return get_user_model().objects.create_user(username=username, password=password)


def make_client(username="tester"):
  user = make_user(username)
  client = Client()
  client.force_login(user)
  return client, user


def attach_file(instance, field_name, filename, content=b"test-data"):
  field_file = getattr(instance, field_name)
  field_file.save(filename, ContentFile(content))
  return field_file


def make_build_run(**kwargs):
  now = timezone.now()
  defaults = {
    "buildType": "linux64-ci",
    "executor": "GITHUBACTION|https://github.com/mbsim-env/build/actions/runs/1|GitHub Actions",
    "command": "build command",
    "startTime": now,
    "endTime": None,
    "fmatvecBranch": "master",
    "hdf5serieBranch": "master",
    "openmbvBranch": "master",
    "mbsimBranch": "master",
    "distributionOK": None,
  }
  defaults.update(kwargs)
  return builds.models.Run.objects.create(**defaults)


def make_tool(run, **kwargs):
  defaults = {
    "run": run,
    "toolName": "mbsim",
    "willFail": False,
  }
  defaults.update(kwargs)
  return builds.models.Tool.objects.create(**defaults)


def make_repo(run, repoName="fmatvec", **kwargs):
  defaults = {
    "run": run,
    "repoName": repoName,
    "branch": "master",
    "updateCommitID": "0123456789abcdef0123456789abcdef01234567",
    "updateMsg": "commit message",
    "updateAuthor": "author",
    "branchURL": "https://github.com/mbsim-env/%s/tree/{branch}" % repoName,
    "commitURL": "https://github.com/mbsim-env/%s/commit/{sha}" % repoName,
    "sourcefileURL": "https://raw.example/{sha}/{repofile}",
  }
  defaults.update(kwargs)
  return builds.models.Repos.objects.create(**defaults)


def make_example_run(**kwargs):
  defaults = {
    "build_run": None,
    "buildType": "linux64-dailydebug",
    "executor": "GITHUBACTION|https://github.com/mbsim-env/build/actions/runs/1|GitHub Actions",
    "command": "runexamples command",
    "startTime": timezone.now(),
    "endTime": None,
    "coverageOK": None,
    "sourceDir": "/mbsim-env/mbsim",
  }
  defaults.update(kwargs)
  return runexamples.models.Run.objects.create(**defaults)


def make_example(run, **kwargs):
  defaults = {
    "run": run,
    "exampleName": "xml/example",
    "willFail": False,
    "runResult": runexamples.models.Example.RunResult.PASSED,
    "time": datetime.timedelta(seconds=12),
    "webappHdf5serie": False,
    "webappOpenmbv": False,
    "webappMbsimgui": False,
  }
  defaults.update(kwargs)
  return runexamples.models.Example.objects.create(**defaults)


def make_example_static(exampleName="xml/example", **kwargs):
  defaults = {"exampleName": exampleName, "update": False}
  defaults.update(kwargs)
  return runexamples.models.ExampleStatic.objects.create(**defaults)


def make_xml_output(example, **kwargs):
  defaults = {
    "example": example,
    "filename": "result.xml",
    "resultOK": True,
    "resultOutput": "xml output",
  }
  defaults.update(kwargs)
  return runexamples.models.XMLOutput.objects.create(**defaults)


def make_compare_result_file(example, **kwargs):
  defaults = {
    "example": example,
    "h5Filename": "data.h5",
  }
  defaults.update(kwargs)
  return runexamples.models.CompareResultFile.objects.create(**defaults)


def make_compare_result(compare_result_file, **kwargs):
  defaults = {
    "compareResultFile": compare_result_file,
    "dataset": "group/dataset",
    "label": "value",
    "result": runexamples.models.CompareResult.Result.PASSED,
  }
  defaults.update(kwargs)
  return runexamples.models.CompareResult.objects.create(**defaults)


def make_valgrind(example, **kwargs):
  defaults = {
    "example": example,
    "programType": "example_mbsim",
    "programCmd": "mbsim",
    "valgrindCmd": "valgrind",
  }
  defaults.update(kwargs)
  return runexamples.models.Valgrind.objects.create(**defaults)


def make_release(**kwargs):
  defaults = {
    "platform": "linux64",
    "createDate": datetime.date.today(),
    "versionMajor": 1,
    "versionMinor": 0,
  }
  defaults.update(kwargs)
  return service.models.Release.objects.create(**defaults)
