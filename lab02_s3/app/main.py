"""HTTP-маршруты между страницей в браузере и хранилищем S3."""
import mimetypes
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel

import storage

BASE = Path(__file__).resolve().parent
MAX_UPLOAD = 20 * 1024 * 1024
SAFE_IMAGES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/avif", "image/bmp"}
SAFE_TEXT = {"text/plain", "text/csv", "application/json"}

app = FastAPI(title="ЛР №2 — S3", version="1.0.0")


@app.exception_handler(storage.StorageError)
async def s3_error_handler(_request: Request, exc: storage.StorageError):
    # JavaScript читает detail и показывает сообщение рядом с формой.
    return JSONResponse(status_code=exc.status, content={"detail": str(exc), "code": exc.code})


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(BASE / "index.html")


@app.get("/api/config")
def config():
    # Страница получает название хранилища и учебный префикс бакетов.
    return {
        "mode": storage.MODE,
        "provider": storage.PROVIDER,
        "endpoint": storage.ENDPOINT,
        "region": storage.REGION,
        "bucket_prefix": storage.BUCKET_PREFIX,
        "max_upload_bytes": MAX_UPLOAD,
    }


@app.get("/api/health")
def health():
    # ListBuckets проверяет соединение с хранилищем и доступ по ключам.
    buckets = storage.list_buckets()
    return {"status": "ok", "mode": storage.MODE, "bucket_count": len(buckets)}


class BucketName(BaseModel):
    name: str


@app.get("/api/buckets")
def buckets():
    return {"buckets": storage.list_buckets()}


@app.post("/api/buckets", status_code=201)
def create_bucket(body: BucketName):
    storage.check_bucket(body.name)
    # Возвращаем HTTP 409, если бакет с таким именем уже есть в списке.
    if any(bucket["name"] == body.name for bucket in storage.list_buckets()):
        raise storage.StorageError(409, "Бакет с таким именем уже существует.", "BucketAlreadyOwnedByYou")
    storage.call("create_bucket", Bucket=body.name)
    return {"name": body.name}


@app.delete("/api/buckets/{bucket}", status_code=204)
def delete_bucket(bucket: str):
    storage.call("delete_bucket", Bucket=bucket)
    return Response(status_code=204)


@app.get("/api/buckets/{bucket}/objects")
def objects(bucket: str):
    return {"objects": storage.list_objects(bucket)}


@app.post("/api/buckets/{bucket}/objects", status_code=201)
def upload_object(bucket: str, file: UploadFile = File(...), key: str | None = Form(None)):
    try:
        # Имя бакета берём из URL, ключ и содержимое файла — из формы.
        key = key if key is not None else (file.filename or "")
        file.file.seek(0, 2)
        size = file.file.tell()
        file.file.seek(0)
        if size > MAX_UPLOAD:
            raise storage.StorageError(413, "Максимальный размер файла — 20 МиБ.", "FileTooLarge")
        # ContentType хранится в метаданных S3 и помогает браузеру открыть файл.
        content_type = (file.content_type or mimetypes.guess_type(key)[0] or "application/octet-stream").split(";")[0].strip().lower()
        if not content_type or any(not (c.isascii() and (c.isalnum() or c in "/.+-")) for c in content_type):
            content_type = "application/octet-stream"
        result = storage.call(
            "put_object", Bucket=bucket, Key=key,
            Body=file.file, ContentLength=size, ContentType=content_type,
        )
        return {"key": key, "size": size, "content_type": content_type, "etag": result.get("ETag", "").strip('"')}
    finally:
        file.file.close()


def read_chunks(body):
    # Передаём файл из ответа S3 частями и закрываем поток после чтения.
    try:
        while chunk := body.read(64 * 1024):
            yield chunk
    finally:
        body.close()


@app.get("/api/buckets/{bucket}/object")
def view_object(bucket: str, key: str = Query(...), download: bool = False):
    # Бакет и ключ вместе определяют, какой объект вернёт GetObject.
    obj = storage.call("get_object", Bucket=bucket, Key=key)
    content_type = (obj.get("ContentType") or "application/octet-stream").split(";")[0].strip().lower()
    # Текст и растровые изображения можно открыть. HTML, SVG и другие форматы скачиваются.
    if download or content_type not in SAFE_IMAGES | SAFE_TEXT:
        disposition = "attachment"
        media = "application/octet-stream"
    elif content_type in SAFE_TEXT:
        disposition, media = "inline", "text/plain"
    else:
        disposition, media = "inline", content_type
    filename = quote(key.rsplit("/", 1)[-1], safe="")
    headers = {
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{filename}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Content-Length": str(obj["ContentLength"]),
    }
    return StreamingResponse(read_chunks(obj["Body"]), media_type=media, headers=headers)


@app.delete("/api/buckets/{bucket}/object", status_code=204)
def delete_object(bucket: str, key: str = Query(...)):
    storage.call("delete_object", Bucket=bucket, Key=key)
    return Response(status_code=204)
