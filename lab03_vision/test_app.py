import base64
import os
import unittest
from io import BytesIO
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from main import ROBOFLOW_URL, app


class AppTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        picture = BytesIO()
        Image.new("RGB", (32, 32)).save(picture, format="PNG")
        self.picture = picture.getvalue()

    def upload(self, data):
        return self.client.post("/", files={"image": ("photo.png", data, "image/png")})

    def test_form(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('name="image"', response.text)

    def test_invalid_upload(self):
        self.assertEqual(self.upload(b"invalid").status_code, 415)

    def test_missing_key(self):
        with patch.dict(os.environ, {"ROBOFLOW_API_KEY": ""}), patch("main.httpx.post") as api:
            response = self.upload(self.picture)
        self.assertEqual(response.status_code, 503)
        api.assert_not_called()

    def test_cloud_response_rendering_with_mock(self):
        fake_result = httpx.Response(
            200,
            json={"predictions": [{"class": "<test>", "confidence": 0.91}]},
            request=httpx.Request("POST", ROBOFLOW_URL),
        )
        with patch.dict(os.environ, {"ROBOFLOW_API_KEY": "test"}), patch("main.httpx.post", return_value=fake_result) as api:
            response = self.upload(self.picture)

        self.assertEqual(response.status_code, 200)
        self.assertIn("&lt;test&gt; — 91.0%", response.text)
        request = api.call_args.kwargs
        self.assertEqual(api.call_args.args, (ROBOFLOW_URL,))
        self.assertEqual(request["headers"]["Authorization"], "Bearer test")
        self.assertTrue(base64.b64decode(request["content"], validate=True).startswith(b"\xff\xd8"))
