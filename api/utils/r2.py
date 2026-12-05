# api/utils/r2.py — helper Cloudflare R2 (S3-compatible) untuk video materi
import re
import time

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config

from .config import (
    R2_ENDPOINT, R2_BUCKET, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, VIDEO_URL_EXPIRES,
)

R2_PREFIX = "r2://"
_DRIVE_RE = re.compile(r"drive\.google\.com|docs\.google\.com", re.I)
_TRANSFER = TransferConfig(multipart_threshold=64 * 1024**2, multipart_chunksize=64 * 1024**2)
_USAGE_TTL = 300
_usage_cache = {"at": 0, "bytes": None}

_client = boto3.client(
    "s3",
    endpoint_url=R2_ENDPOINT,
    aws_access_key_id=R2_ACCESS_KEY_ID,
    aws_secret_access_key=R2_SECRET_ACCESS_KEY,
    region_name="auto",
    config=Config(
        signature_version="s3v4",
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
    ),
)


def detect_provider(url_file):
    """'r2' jika url_file diawali r2://, 'gdrive' jika link Google Drive, selain itu None."""
    if not url_file:
        return None
    if url_file.startswith(R2_PREFIX):
        return "r2"
    if _DRIVE_RE.search(url_file):
        return "gdrive"
    return None


def key_from_url(url_file):
    return url_file[len(R2_PREFIX):] if url_file and url_file.startswith(R2_PREFIX) else None


def upload_stream(fileobj, key, content_type="video/mp4"):
    """Upload multipart 64 MB per bagian, tanpa membaca seluruh file ke memori."""
    _client.upload_fileobj(
        fileobj, R2_BUCKET, key, ExtraArgs={"ContentType": content_type}, Config=_TRANSFER
    )
    invalidate_usage()


def mp_start(key, content_type="video/mp4"):
    return _client.create_multipart_upload(Bucket=R2_BUCKET, Key=key, ContentType=content_type)["UploadId"]


def mp_part(key, upload_id, part_number, body):
    _client.upload_part(Bucket=R2_BUCKET, Key=key, UploadId=upload_id, PartNumber=part_number, Body=body)


def mp_complete(key, upload_id):
    """Gabungkan semua part yang sudah diterima R2 (ETag diambil dari R2, bukan dari client)."""
    parts = []
    for page in _client.get_paginator("list_parts").paginate(Bucket=R2_BUCKET, Key=key, UploadId=upload_id):
        parts += [{"PartNumber": p["PartNumber"], "ETag": p["ETag"]} for p in page.get("Parts", [])]
    if not parts:
        raise ValueError("Belum ada bagian video yang terupload")
    _client.complete_multipart_upload(
        Bucket=R2_BUCKET, Key=key, UploadId=upload_id,
        MultipartUpload={"Parts": sorted(parts, key=lambda p: p["PartNumber"])},
    )
    invalidate_usage()


def mp_abort(key, upload_id):
    _client.abort_multipart_upload(Bucket=R2_BUCKET, Key=key, UploadId=upload_id)


def head(key):
    return _client.head_object(Bucket=R2_BUCKET, Key=key)


def delete(key):
    _client.delete_object(Bucket=R2_BUCKET, Key=key)
    invalidate_usage()


def presigned_get(key, expires=VIDEO_URL_EXPIRES):
    return _client.generate_presigned_url(
        "get_object", Params={"Bucket": R2_BUCKET, "Key": key}, ExpiresIn=expires
    )


def is_faststart(key):
    """True jika atom moov muncul sebelum mdat di 1 MB pertama. None jika tidak bisa ditentukan."""
    head_bytes = _client.get_object(Bucket=R2_BUCKET, Key=key, Range="bytes=0-1048575")["Body"].read()
    moov, mdat = head_bytes.find(b"moov"), head_bytes.find(b"mdat")
    if moov == -1 and mdat == -1:
        return None
    return moov != -1 and (mdat == -1 or moov < mdat)


def list_objects(prefix=""):
    objs = []
    for page in _client.get_paginator("list_objects_v2").paginate(Bucket=R2_BUCKET, Prefix=prefix):
        objs += page.get("Contents", [])
    return objs


def list_keys(prefix):
    return [o["Key"] for o in list_objects(prefix)]


def total_usage_bytes(force=False):
    """Total ukuran semua object di bucket, cache 5 menit."""
    if not force and _usage_cache["bytes"] is not None and time.time() - _usage_cache["at"] < _USAGE_TTL:
        return _usage_cache["bytes"]
    total = 0
    for page in _client.get_paginator("list_objects_v2").paginate(Bucket=R2_BUCKET):
        total += sum(o["Size"] for o in page.get("Contents", []))
    _usage_cache.update(at=time.time(), bytes=total)
    return total


def invalidate_usage():
    _usage_cache["bytes"] = None
