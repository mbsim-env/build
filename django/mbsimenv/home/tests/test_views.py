from django.test import TestCase
from django.urls import reverse


class HomeViewTests(TestCase):
  def test_index_page(self):
    response = self.client.get(reverse("home:base", args=["index.html"]))
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "MBSim Environment")

  def test_videos_page(self):
    response = self.client.get(reverse("home:videos"))
    self.assertEqual(response.status_code, 200)
    self.assertContains(response, "Videos")

  def test_home_page_rejects_post(self):
    response = self.client.post(reverse("home:base", args=["index.html"]))
    self.assertEqual(response.status_code, 405)
