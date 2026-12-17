import base64
import logging
import os
from html import escape
from io import BytesIO
from pathlib import Path
from string import Template

import httpx
from fastapi import FastAPI, File, UploadFile
from fastapi.responses import HTMLResponse
from PIL import Image, ImageOps

app = FastAPI(openapi_url=None)
template = Template(Path(__file__).with_name("index.html").read_text(encoding="utf-8"))
logger = logging.getLogger("uvicorn.error")
MAX_FILE_SIZE = 10 * 1024**2
ROBOFLOW_URL = "https://serverless.roboflow.com/coco/3"


def page(*, message="", photo="", objects="", status=200):
    preview = f'<img src="data:image/jpeg;base64,{photo}" alt="Загруженное фото">' if photo else ""
    notice = f'<p role="status">{escape(message)}</p>' if message else ""
    html = template.substitute(preview=preview, notice=notice, objects=objects)
    return HTMLResponse(html, status_code=status)


def encode_photo(data):
    with Image.open(BytesIO(data)) as image:
        if image.format not in {"JPEG", "PNG", "WEBP"} or getattr(image, "is_animated", False):
            raise ValueError("Unsupported image format")
        if image.width * image.height > 20_000_000:
            raise Image.DecompressionBombError("Image has more than 20 million pixels")
        prepared = ImageOps.exif_transpose(image).convert("RGB")
        prepared.thumbnail((1600, 1600))

    buffer = BytesIO()
    prepared.save(buffer, format="JPEG", quality=90)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


@app.get("/")
def index():
    return page()


@app.post("/")
def detect(image: UploadFile | None = File(None)):
    if image is None:
        return page(message="Выберите изображение.", status=400)
    with image.file:
        data = image.file.read(MAX_FILE_SIZE + 1)
    if not data:
        return page(message="Файл пуст.", status=400)
    if len(data) > MAX_FILE_SIZE:
        return page(message="Размер файла превышает 10 МБ.", status=413)

    try:
        photo = encode_photo(data)
    except Image.DecompressionBombError:
        return page(message="Разрешение изображения превышает 20 млн пикселей.", status=413)
    except (OSError, ValueError):
        return page(message="Загрузите корректное изображение JPEG, PNG или WebP.", status=415)

    api_key = os.getenv("ROBOFLOW_API_KEY", "").strip()
    if not api_key:
        return page(message="На сервере не задан ключ Roboflow.", photo=photo, status=503)

    try:
        response = httpx.post(
            ROBOFLOW_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            params={"confidence": 50, "format": "json", "disable_active_learning": "true"},
            content=photo.encode("ascii"),
            timeout=httpx.Timeout(30, connect=5),
        )
        response.raise_for_status()
        predictions = response.json()["predictions"]
        if not isinstance(predictions, list):
            raise ValueError("Expected predictions list")
        rows = [
            f'<li>{escape(item["class"])} — {float(item["confidence"]):.1%}</li>'
            for item in predictions
        ]
    except httpx.TimeoutException:
        return page(message="Roboflow не ответил вовремя.", photo=photo, status=504)
    except httpx.HTTPStatusError as exc:
        logger.warning("Roboflow HTTP %d", exc.response.status_code)
        return page(message="Roboflow отклонил запрос. Проверьте ключ и квоту.", photo=photo, status=502)
    except (httpx.RequestError, KeyError, ValueError, TypeError, AttributeError):
        return page(message="Не удалось получить результат от Roboflow.", photo=photo, status=502)

    if not rows:
        return page(message="Объекты с уверенностью от 50% не найдены.", photo=photo)

    objects = '<h2>Найденные объекты</h2><ul>' + "".join(rows) + "</ul>"
    return page(photo=photo, objects=objects)
