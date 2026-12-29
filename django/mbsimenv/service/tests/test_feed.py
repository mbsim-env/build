import unittest.mock as mock
import urllib.parse
import xml.etree.ElementTree as ET

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

import base.views
import service.views


class GithubFeedURLValidationTests(SimpleTestCase):
  def test_accepts_github_organization_private_atom_urls(self):
    for url in [
      "https://github.com/organizations/mbsim-env/commits.private.atom",
      "https://github.com/organizations/mbsim-env/commits.private.atom?token=abc",
      "https://github.com:443/organizations/mbsim-env/commits.private.atom",
    ]:
      with self.subTest(url=url):
        self.assertEqual(service.views.validateGithubFeedURL(url), url)

  def test_rejects_non_github_and_malformed_urls(self):
    for url in [
      "",
      None,
      "http://github.com/organizations/mbsim-env/commits.private.atom",
      "https://github.example.com/organizations/mbsim-env/commits.private.atom",
      "https://user:pass@github.com/organizations/mbsim-env/commits.private.atom",
      "https://github.com/organizations/mbsim-env/commits.private.atom#fragment",
      "https://github.com:8443/organizations/mbsim-env/commits.private.atom",
      "https://github.com/organizations/mbsim-env/feed.atom",
      "https://github.com/organizations/mbsim-env/.private.atom",
      "https://github.com/users/mbsim-env/commits.private.atom",
      "https://github.com/organizations/../commits.private.atom",
      "https://github.com/organizations/mbsim-env/./commits.private.atom",
      "https://github.com/organizations/mbsim-env/commits.private.atom\n",
      "https://github.com/organizations/mbsim-env/commits.private.atom\\evil",
      "https://github.com/organizations//commits.private.atom",
      "https://github.com/organizations/mbsim-env/commits.private.atom/extra",
    ]:
      with self.subTest(url=url):
        with self.assertRaises(ValueError):
          service.views.validateGithubFeedURL(url)


class FilterGithubFeedViewTests(TestCase):
  feed = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry><id>entry-1</id><title>Alice commit</title>
    <author><name>alice</name></author>
  </entry>
  <entry><id>entry-2</id><title>Bob commit</title>
    <author><name>bob</name></author>
  </entry>
  <entry><id>entry-3</id><title>No author</title></entry>
</feed>"""

  def make_url(self, url, username="alice"):
    return reverse("service:filtergithubfeed") + "?" + urllib.parse.urlencode(
      {"url": url, "username": username}
    )

  def test_get_only(self):
    response = self.client.post(reverse("service:filtergithubfeed"))
    self.assertEqual(response.status_code, 405)

  def test_invalid_url_returns_400_without_fetching(self):
    with mock.patch("service.views.requests.get") as get:
      response = self.client.get(self.make_url("https://evil.example/feed.atom"))
    self.assertEqual(response.status_code, 400)
    get.assert_not_called()

  def test_upstream_error_returns_400(self):
    upstream = mock.Mock(status_code=502, content=b"bad gateway")
    with mock.patch("service.views.requests.get", return_value=upstream) as get:
      response = self.client.get(
        self.make_url("https://github.com/organizations/mbsim-env/commits.private.atom")
      )
    self.assertEqual(response.status_code, 400)
    get.assert_called_once_with(
      "https://github.com/organizations/mbsim-env/commits.private.atom"
    )

  def test_filters_only_matching_author(self):
    upstream = mock.Mock(status_code=200, content=self.feed)
    with mock.patch("service.views.requests.get", return_value=upstream):
      response = self.client.get(
        self.make_url("https://github.com/organizations/mbsim-env/commits.private.atom", "alice")
      )
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response["Content-Type"], "text/xml")
    root = ET.fromstring(response.content)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    ids = [el.text for el in root.findall("atom:entry/atom:id", ns)]
    self.assertEqual(ids, ["entry-2", "entry-3"])
