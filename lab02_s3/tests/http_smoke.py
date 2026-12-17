#!/usr/bin/env python3
"""End-to-end API checks through the running web server and its S3 endpoint."""
import argparse
import json
import urllib.error
import urllib.parse
import urllib.request
import uuid

PARSER = argparse.ArgumentParser()
PARSER.add_argument("--url", default="http://127.0.0.1:8092")
PARSER.add_argument("--allow-cloud", action="store_true", help="Explicit approval to create and clean up a new cloud test bucket")
ARGS = PARSER.parse_args()
BASE = ARGS.url.rstrip("/")
if not ARGS.allow_cloud:
    PARSER.error("Cloud test requires explicit --allow-cloud")
bucket = "lab02-smoke-" + uuid.uuid4().hex[:12]
created = False
objects = set()
passed = 0


def req(method, path, data=None, headers=None, expected=200):
    q = urllib.request.Request(BASE + path, data=data, headers=headers or {}, method=method)
    try:
        response = urllib.request.urlopen(q, timeout=45)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        status = response.status
        body = response.read()
        if status != expected:
            raise AssertionError(f"{method} {path}: expected {expected}, received {status}: {body[:300]!r}")
        return body, dict(response.headers)


def check(label, fn):
    global passed
    fn()
    passed += 1
    print(f"PASS {passed:02} {label}", flush=True)


def as_json(method, path, payload=None, expected=200):
    data = json.dumps(payload).encode() if payload is not None else None
    body, _ = req(method, path, data, {"Content-Type": "application/json"} if data is not None else None, expected)
    return json.loads(body) if body else None


def upload(key, data, mime="text/plain", expected=201):
    boundary = "lab02-" + uuid.uuid4().hex
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"key\"\r\n\r\n{key}\r\n".encode(),
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"sample.txt\"\r\nContent-Type: {mime}\r\n\r\n".encode(),
        data, f"\r\n--{boundary}--\r\n".encode(),
    ]
    if expected == 201:
        objects.add(key)
    body, _ = req("POST", f"/api/buckets/{bucket}/objects", b"".join(parts),
                  {"Content-Type": f"multipart/form-data; boundary={boundary}"}, expected)
    if expected == 201:
        result = json.loads(body)
        assert result["key"] == key and result["size"] == len(data)
    return json.loads(body)


def object_path(key, download=False):
    return f"/api/buckets/{bucket}/object?" + urllib.parse.urlencode({"key": key, "download": str(download).lower()})


def remove(key):
    req("DELETE", object_path(key), expected=204)
    objects.discard(key)


def assert_that(condition):
    if not condition:
        raise AssertionError("Condition is false")


conf = as_json("GET", "/api/config")
assert conf["mode"] == "cloud", f"Expected cloud, got {conf['mode']}"
assert bucket.startswith(conf["bucket_prefix"])
print(f"Mode: {conf['mode']}; provider: {conf['provider']}; endpoint: {conf['endpoint']}")
print(f"New dedicated test bucket: {bucket}")
route = f"/api/buckets/{bucket}"
key = "notes/привет + S3.txt"
content = "Объектное хранилище S3.\nПроверка чтения UTF-8.\n".encode()
binary_key = "data/sample.bin"
binary = bytes(range(256))


def make_bucket():
    global created
    result = as_json("POST", "/api/buckets", {"name": bucket}, 201)
    created = True
    assert result["name"] == bucket


try:
    check("HTTP page available", lambda: assert_that("Объектное хранилище".encode() in req("GET", "/")[0]))
    check("S3 health OK", lambda: assert_that(as_json("GET", "/api/health")["status"] == "ok"))
    check("List buckets", lambda: assert_that(isinstance(as_json("GET", "/api/buckets")["buckets"], list)))
    check("Invalid bucket name returns HTTP 400", lambda: assert_that(as_json("POST", "/api/buckets", {"name":"BAD"}, 400)["code"] == "InvalidBucketName"))
    check("Create new bucket", make_bucket)
    check("New bucket visible in list", lambda: assert_that(bucket in [b["name"] for b in as_json("GET", "/api/buckets")["buckets"]]))
    check("Duplicate bucket returns HTTP 409", lambda: assert_that(as_json("POST", "/api/buckets", {"name":bucket}, 409)["code"] in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists")))
    check("New bucket empty", lambda: assert_that(as_json("GET", route + "/objects")["objects"] == []))
    check("Upload UTF-8 text with prefix and special symbols", lambda: upload(key, content))
    check("List object and exact size", lambda: assert_that(any(o["key"] == key and o["size"] == len(content) for o in as_json("GET", route + "/objects")["objects"])))
    def view():
        data, h = req("GET", object_path(key))
        assert data == content and h["content-type"].startswith("text/plain") and h["content-disposition"].startswith("inline")
    check("Read object; exact bytes and safe inline content", view)
    def dl():
        data, h = req("GET", object_path(key, True))
        assert data == content and h["content-disposition"].startswith("attachment")
    check("Download object; exact bytes", dl)
    check("Overwrite key", lambda: upload(key, b"new content"))
    check("Read overwritten content", lambda: assert_that(req("GET", object_path(key))[0] == b"new content"))
    check("Upload binary file", lambda: upload(binary_key, binary, "application/octet-stream"))
    check("Read binary bytes and attachment", lambda: assert_that(req("GET", object_path(binary_key))[0] == binary))
    check("Invalid object key returns HTTP 400", lambda: assert_that(upload("../bad", b"x", expected=400)["code"] == "InvalidKey"))
    check("Nonempty bucket cannot be deleted (HTTP 409)", lambda: assert_that(as_json("DELETE", route, expected=409)["code"] == "BucketNotEmpty"))
    check("Delete text object", lambda: remove(key))
    check("Deleted object returns HTTP 404", lambda: req("GET", object_path(key), expected=404))
    check("Delete binary object", lambda: remove(binary_key))
    check("Bucket is empty after object deletion", lambda: assert_that(as_json("GET", route + "/objects")["objects"] == []))
    def delete_bucket():
        global created
        req("DELETE", route, expected=204)
        created = False
    check("Delete empty bucket", delete_bucket)
    check("Deleted bucket absent from list", lambda: assert_that(bucket not in [b["name"] for b in as_json("GET", "/api/buckets")["buckets"]]))
    print(f"RESULT: {passed} checks passed", flush=True)
finally:
    if created:
        print("Cleaning up only the newly created test bucket", flush=True)
        for object_key in list(objects):
            remove(object_key)
        req("DELETE", route, expected=204)
