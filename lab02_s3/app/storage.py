"""Подключение к S3 и общий вызов операций boto3."""
import logging
import os
import re
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

MODE = "cloud"
PROVIDERS = {
    "vk": ("VK Cloud Object Storage", "https://hb.ru-msk.vkcloud-storage.ru", "ru-msk"),
    "yandex": ("Yandex Object Storage", "https://storage.yandexcloud.net", "ru-central1"),
}
PROVIDER, default_endpoint, default_region = PROVIDERS[os.getenv("S3_PROVIDER", "vk")]
ENDPOINT = os.getenv("S3_ENDPOINT_URL", default_endpoint)
REGION = os.getenv("S3_REGION", default_region)
BUCKET_PREFIX = os.getenv("S3_BUCKET_PREFIX", "lab02-")
log = logging.getLogger("uvicorn.error")


class StorageError(Exception):
    def __init__(self, status, message, code):
        super().__init__(message)
        self.status, self.code = status, code


def check_bucket(name):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", name):
        raise StorageError(400, "Имя бакета: 3–63 строчные латинские буквы, цифры и дефисы.", "InvalidBucketName")
    if not name.startswith(BUCKET_PREFIX):
        raise StorageError(400, f"Имя бакета должно начинаться с {BUCKET_PREFIX}", "BucketPrefix")


def check_key(key):
    if not key or len(key.encode("utf-8")) > 1024 or any(ord(char) < 32 or ord(char) == 127 for char in key):
        raise StorageError(400, "Ключ должен содержать от 1 до 1024 байт UTF-8 без управляющих символов.", "InvalidKey")
    if any(segment in ("", ".", "..") for segment in key.split("/")):
        raise StorageError(400, "Используйте имя файла или путь без пустых сегментов, . и ..", "InvalidKey")


@lru_cache(maxsize=1)
def client():
    # Compose передаёт ключи через окружение. boto3 берёт их оттуда и подписывает запросы.
    # Клиент создаётся при первом обращении и используется повторно.
    if not os.getenv("AWS_ACCESS_KEY_ID") or not os.getenv("AWS_SECRET_ACCESS_KEY"):
        raise StorageError(503, "Не настроены учётные данные S3.", "MissingCredentials")
    return boto3.client(
        "s3", endpoint_url=ENDPOINT, region_name=REGION,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": os.getenv("S3_ADDRESSING_STYLE", "path")},
            connect_timeout=4, read_timeout=15,
            retries={"mode": "standard", "total_max_attempts": 2},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


ERROR_MESSAGES = {
    "BucketAlreadyExists": "Такое имя бакета уже занято.",
    "BucketAlreadyOwnedByYou": "Бакет с таким именем уже существует.",
    "BucketNotEmpty": "Сначала удалите все объекты из бакета.",
    "NoSuchBucket": "Бакет не найден.",
    "NoSuchKey": "Объект не найден.",
    "AccessDenied": "S3 отклонил запрос. Проверьте права ключа.",
    "InvalidAccessKeyId": "S3 не принял идентификатор ключа.",
    "SignatureDoesNotMatch": "S3 не принял подпись запроса.",
}


def call(method, **parameters):
    """Вызвать метод S3 и преобразовать ошибки SDK в ответы приложения."""
    if "Bucket" in parameters:
        check_bucket(parameters["Bucket"])
    if "Key" in parameters:
        check_key(parameters["Key"])
    try:
        # Например, call("get_object", Bucket=..., Key=...) вызывает client().get_object(...).
        result = getattr(client(), method)(**parameters)
    except ClientError as error:
        code = str(error.response.get("Error", {}).get("Code", "S3Error"))
        metadata = error.response.get("ResponseMetadata", {})
        status = metadata.get("HTTPStatusCode")
        log.warning("S3 %s: HTTP %s, code=%s, request_id=%s", method, status, code, metadata.get("RequestId", "-"))
        # Известные конфликты S3 возвращаем клиенту как HTTP 409.
        if code in {"BucketAlreadyExists", "BucketAlreadyOwnedByYou", "BucketNotEmpty"}:
            status = 409
        raise StorageError(
            status if status in {400, 403, 404, 409, 429} else 502,
            ERROR_MESSAGES.get(code, f"Хранилище вернуло ошибку {code}."),
            code,
        ) from error
    except BotoCoreError as error:
        log.warning("S3 %s: %s", method, type(error).__name__)
        raise StorageError(503, "Не удалось подключиться к S3.", "S3ConnectionError") from error
    metadata = result.get("ResponseMetadata", {})
    log.info("S3 %s: HTTP %s, request_id=%s", method, metadata.get("HTTPStatusCode"), metadata.get("RequestId", "-"))
    return result


def list_buckets():
    # S3 возвращает доступные бакеты, а приложению нужны учебные имена с lab02-.
    page = call("list_buckets")
    buckets = page.get("Buckets", [])
    while page.get("ContinuationToken"):
        page = call("list_buckets", ContinuationToken=page["ContinuationToken"])
        buckets.extend(page.get("Buckets", []))
    return [
        {"name": bucket["Name"], "created": bucket.get("CreationDate")}
        for bucket in sorted(buckets, key=lambda bucket: bucket["Name"])
        if bucket["Name"].startswith(BUCKET_PREFIX)
    ]


def list_objects(bucket):
    # Для длинного списка S3 выдаёт токен, по которому мы получаем следующую страницу.
    page = call("list_objects_v2", Bucket=bucket)
    objects = page.get("Contents", [])
    while page.get("IsTruncated"):
        token = page.get("NextContinuationToken")
        if not token:
            raise StorageError(502, "Хранилище не вернуло следующую страницу.", "InvalidPagination")
        page = call("list_objects_v2", Bucket=bucket, ContinuationToken=token)
        objects.extend(page.get("Contents", []))
    return [
        {"key": item["Key"], "size": item["Size"], "modified": item["LastModified"], "etag": item.get("ETag", "").strip('"')}
        for item in objects
    ]
