import hashlib
import hmac
import json
import os
import unittest.mock as mock

from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse

import service.models
import service.views

WEBHOOK_URL = "/service/github/webhook/"
WEBHOOK_SECRET = "webhook-secret"


def sign(body, secret=WEBHOOK_SECRET):
  return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def push_payload(repo="fmatvec", branch="master", commit="abcdef123456"):
  return json.dumps({
    "repository": {"name": repo},
    "ref": "refs/heads/" + branch,
    "head_commit": {"id": commit},
  }).encode("utf-8")


class WebhookTestMixin:
  def secret_values(self, **overrides):
    values = {
      "githubWebhookSecret": WEBHOOK_SECRET,
      "githubAccessToken": "access-token",
      "githubAppSecret": "",
    }
    values.update(overrides)
    return lambda key: values.get(key, "")

  def post_webhook(self, body, event="push", signature=None, **headers):
    extra = {
      "HTTP_X_HUB_SIGNATURE_256": signature if signature is not None else sign(body),
      **headers,
    }
    if event is not None:
      extra["HTTP_X_GITHUB_EVENT"] = event
    return self.client.post(
      WEBHOOK_URL,
      data=body,
      content_type="application/json",
      **extra,
    )


class WebhookSignatureTests(TestCase):
  def setUp(self):
    self.factory = RequestFactory()
    self.body = b'{"test": true}'

  def verify(self, signature, secret="webhook-secret"):
    headers = {}
    if signature is not None:
      headers["HTTP_X_HUB_SIGNATURE_256"] = signature
    request = self.factory.post(
      WEBHOOK_URL,
      data=self.body,
      content_type="application/json",
      **headers,
    )
    with mock.patch("service.views.mbsimenvSecrets.getSecrets", side_effect=lambda key: secret):
      return service.views.verifyGithubWebhookSignature(request)

  def test_valid_sha256_signature_accepted(self):
    self.assertTrue(self.verify(sign(self.body)))

  def test_uppercase_hex_signature_accepted(self):
    sig = sign(self.body)
    self.assertTrue(self.verify(sig[:7] + sig[7:].upper()))

  def test_invalid_missing_and_legacy_signatures_rejected(self):
    legacy = "sha1=" + hmac.new(b"webhook-secret", self.body, hashlib.sha1).hexdigest()
    for sig in [
      None,
      "",
      "sha256=nothex",
      "sha256=" + "0" * 64,
      legacy,
      sign(self.body, "other-secret"),
    ]:
      with self.subTest(sig=sig):
        self.assertFalse(self.verify(sig))

  def test_empty_secret_fails_closed(self):
    self.assertFalse(self.verify(sign(self.body), secret=""))

  def test_secret_lookup_exception_is_wrapped_when_debug_disabled(self):
    request = self.factory.post(
      WEBHOOK_URL,
      data=self.body,
      content_type="application/json",
      HTTP_X_HUB_SIGNATURE_256=sign(self.body),
    )
    with mock.patch(
      "service.views.mbsimenvSecrets.getSecrets",
      side_effect=RuntimeError("secret backend failed"),
    ):
      with override_settings(DEBUG=False):
        with self.assertRaisesRegex(
          RuntimeError,
          "Original exception avoided in webhook to ensure that no secret is printed",
        ):
          service.views.verifyGithubWebhookSignature(request)
      with override_settings(DEBUG=True):
        with self.assertRaisesRegex(RuntimeError, "secret backend failed"):
          service.views.verifyGithubWebhookSignature(request)


class WebhookEndpointTests(WebhookTestMixin, TestCase):
  def setUp(self):
    self.client = Client()
    self.env = mock.patch.dict(
      os.environ,
      {"MBSIMENVTAGNAME": "latest", "MBSIMENVSERVERNAME": "testserver"},
    )
    self.env.start()
    self.addCleanup(self.env.stop)
    self.secrets = mock.patch(
      "service.views.mbsimenvSecrets.getSecrets",
      side_effect=self.secret_values(),
    )
    self.secrets.start()
    self.addCleanup(self.secrets.stop)

  def test_get_not_allowed(self):
    response = self.client.get(WEBHOOK_URL)
    self.assertEqual(response.status_code, 405)

  def test_invalid_signature_forbidden(self):
    body = push_payload()
    response = self.post_webhook(body, signature="sha256=" + "0" * 64)
    self.assertEqual(response.status_code, 403)

  def test_missing_event_header_returns_400(self):
    response = self.post_webhook(push_payload(), event=None)
    self.assertEqual(response.status_code, 400)

  def test_malformed_payloads_return_400(self):
    cases = [
      (b"not json", "push"),
      (json.dumps({}).encode(), "push"),
      (json.dumps({
        "repository": {"name": "fmatvec"},
        "ref": "refs/tags/v1",
        "head_commit": {"id": "abc"},
      }).encode(), "push"),
      (json.dumps({
        "repository": {"name": "fmatvec"},
        "ref": "refs/heads/master",
        "head_commit": None,
      }).encode(), "push"),
      (json.dumps({
        "repository": {"name": "unknown-repo"},
        "ref": "refs/heads/master",
        "head_commit": {"id": "abc"},
      }).encode(), "push"),
      (push_payload(), "ping"),
    ]
    for body, event in cases:
      with self.subTest(event=event, body=body):
        response = self.post_webhook(body, event=event)
        self.assertEqual(response.status_code, 400)

  def test_push_matching_ci_branch_queues_branch_combination(self):
    service.models.CIBranches.objects.create(
      fmatvecBranch="feature",
      hdf5serieBranch="master",
      openmbvBranch="master",
      mbsimBranch="master",
    )
    body = push_payload(repo="fmatvec", branch="feature", commit="1234567890")
    upstream = mock.Mock(status_code=204, content=b"")
    with mock.patch("service.views.requests.post", return_value=upstream) as post:
      response = self.post_webhook(body)
    self.assertEqual(response.status_code, 200)
    data = response.json()
    self.assertEqual(data["repo"], "fmatvec")
    self.assertEqual(data["branch"], "feature")
    self.assertEqual(data["commitID"], "1234567890")
    self.assertEqual(len(data["addedBranchCombinations"]), 1)
    self.assertIn("githubAction", data)
    self.assertTrue(
      service.models.CIQueue.objects.filter(
        fmatvecBranch="feature",
        hdf5serieBranch="master",
        openmbvBranch="master",
        mbsimBranch="master",
      ).exists()
    )
    post.assert_called_once()
    args, kwargs = post.call_args
    self.assertEqual(args[0], "https://api.github.com/repos/mbsim-env/build/dispatches")
    self.assertEqual(kwargs["json"]["event_type"], "ci")
    self.assertEqual(kwargs["json"]["client_payload"]["ref_name"], "feature")
    self.assertEqual(kwargs["json"]["client_payload"]["sha"], "1234567890")

  def test_push_master_branch_matching_master_ci_combination(self):
    service.models.CIBranches.objects.create(
      fmatvecBranch="master",
      hdf5serieBranch="master",
      openmbvBranch="master",
      mbsimBranch="master",
    )
    body = push_payload(repo="fmatvec", branch="master", commit="m1")
    upstream = mock.Mock(status_code=204, content=b"")
    with mock.patch("service.views.requests.post", return_value=upstream):
      response = self.post_webhook(body)
    self.assertEqual(response.status_code, 200)
    self.assertEqual(len(response.json()["addedBranchCombinations"]), 1)
    queue = service.models.CIQueue.objects.get(
      fmatvecBranch="master",
      hdf5serieBranch="master",
      openmbvBranch="master",
      mbsimBranch="master",
    )
    self.assertIsNotNone(queue.recTime)

  def test_push_unmatched_branch_falls_back_to_master_combination(self):
    body = push_payload(repo="mbsim", branch="new-branch", commit="c1")
    upstream = mock.Mock(status_code=204, content=b"")
    with mock.patch("service.views.requests.post", return_value=upstream):
      response = self.post_webhook(body)
    self.assertEqual(response.status_code, 200)
    self.assertTrue(
      service.models.CIQueue.objects.filter(
        fmatvecBranch="master",
        hdf5serieBranch="master",
        openmbvBranch="master",
        mbsimBranch="new-branch",
      ).exists()
    )

  def test_push_build_staging_queues_build_commit(self):
    upstream = mock.Mock(status_code=204, content=b"")
    with mock.patch("service.views.requests.post", return_value=upstream):
      response = self.post_webhook(push_payload(repo="build", branch="staging", commit="build123"))
    self.assertEqual(response.status_code, 200)
    data = response.json()
    self.assertEqual(data["addedBuildCommitID"], "build123")
    self.assertTrue(service.models.CIQueue.objects.filter(buildCommitID="build123").exists())

  def test_push_build_other_branch_is_skipped(self):
    response = self.post_webhook(push_payload(repo="build", branch="feature", commit="build456"))
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.json()["skipped_addedBuildCommitID"], "build456")
    self.assertFalse(service.models.CIQueue.objects.filter(buildCommitID="build456").exists())

  def test_push_skips_github_action_dispatch_when_not_latest(self):
    body = push_payload(repo="fmatvec", branch="feature", commit="c2")
    with mock.patch.dict(os.environ, {"MBSIMENVTAGNAME": "staging"}):
      with mock.patch("service.views.requests.post") as post:
        response = self.post_webhook(body)
    self.assertEqual(response.status_code, 200)
    self.assertIn("skipped_githubAction", response.json())
    post.assert_not_called()

  def test_push_failed_github_dispatch_returns_400(self):
    body = push_payload(repo="fmatvec", branch="feature", commit="c3")
    upstream = mock.Mock(status_code=500, content=b"server error")
    with mock.patch("service.views.requests.post", return_value=upstream):
      response = self.post_webhook(body)
    self.assertEqual(response.status_code, 400)
    self.assertNotIn(b"server error", response.content)

  def test_webhook_is_csrf_exempt(self):
    csrf_client = Client(enforce_csrf_checks=True)
    body = push_payload(repo="build", branch="feature", commit="c4")
    response = csrf_client.post(
      WEBHOOK_URL,
      data=body,
      content_type="application/json",
      HTTP_X_HUB_SIGNATURE_256=sign(body),
      HTTP_X_GITHUB_EVENT="push",
    )
    self.assertEqual(response.status_code, 200)
