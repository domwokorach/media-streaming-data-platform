"""Amazon S3 access through Boto3.

Credentials are never read, stored or logged here. Boto3 resolves them: the Lambda execution role in production, or a named
local profile (`aws login` needs `botocore[crt]`) in development. Errors are reduced to a short code that is safe to expose.
"""
import io
from dataclasses import dataclass
from datetime import datetime

from .config import OfcomSettings


class OfcomSourceError(Exception):
    """The S3 source could not be read. `code` is safe to return to clients; the message never carries credentials."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ObjectInfo:
    key: str
    etag: str
    size: int
    last_modified: datetime | None

    @property
    def fingerprint(self) -> str:
        return f"{self.etag}:{self.size}"


_CODES = {"NoSuchKey": "object_not_found", "404": "object_not_found", "NotFound": "object_not_found", "NoSuchBucket": "bucket_not_found",
          "AccessDenied": "access_denied", "403": "access_denied", "InvalidAccessKeyId": "invalid_credentials",
          "ExpiredToken": "credentials_expired", "SignatureDoesNotMatch": "invalid_credentials"}


def make_client(settings: OfcomSettings):
    """Boto3 S3 client. Imported lazily so the rest of the API runs where boto3 is absent."""
    try:
        import boto3
        from botocore.config import Config
    except ImportError:
        raise OfcomSourceError("boto3_missing", "boto3 is not installed") from None
    cfg = Config(retries={"max_attempts": 3, "mode": "standard"}, connect_timeout=5, read_timeout=30,
                 user_agent_extra="media-streaming-data-platform")
    try:
        session = boto3.Session(profile_name=settings.profile or None, region_name=settings.region)
        return session.client("s3", config=cfg)
    except Exception as exc:      # ProfileNotFound and friends
        raise OfcomSourceError("profile_not_found" if "profile" in type(exc).__name__.lower() else "client_error",
                               type(exc).__name__) from None


class _BodyReader(io.RawIOBase):
    """Raw file-like adapter over an S3 StreamingBody so it can be wrapped in BufferedReader / TextIOWrapper (constant memory)."""

    def __init__(self, body):
        self._body = body

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        chunk = self._body.read(len(buffer))
        buffer[:len(chunk)] = chunk
        return len(chunk)

    def close(self) -> None:
        try:
            self._body.close()
        finally:
            super().close()


class S3Source:
    def __init__(self, settings: OfcomSettings, client=None):
        self.settings = settings
        self._client = client

    @property
    def client(self):
        if self._client is None:
            self._client = make_client(self.settings)
        return self._client

    def _translate(self, exc: Exception) -> OfcomSourceError:
        if isinstance(exc, OfcomSourceError):
            return exc
        name = type(exc).__name__
        response = getattr(exc, "response", None)
        if isinstance(response, dict):
            code = str(response.get("Error", {}).get("Code", ""))
            return OfcomSourceError(_CODES.get(code, "s3_error"), f"S3 request failed ({code or name})")
        if name == "NoCredentialsError":
            return OfcomSourceError("no_credentials", "No AWS credentials were found")
        if name in {"EndpointConnectionError", "ConnectTimeoutError", "ReadTimeoutError", "ConnectionClosedError"}:
            return OfcomSourceError("s3_unreachable", "S3 could not be reached")
        return OfcomSourceError("s3_error", f"S3 request failed ({name})")

    def stat(self, key: str) -> ObjectInfo:
        try:
            head = self.client.head_object(Bucket=self.settings.bucket, Key=key)
        except Exception as exc:
            raise self._translate(exc) from None
        return ObjectInfo(key, str(head.get("ETag", "")).strip('"'), int(head.get("ContentLength", 0)), head.get("LastModified"))

    def open(self, key: str):
        """Binary, buffered, forward-only stream of the object: bytes are fetched as they are consumed."""
        try:
            body = self.client.get_object(Bucket=self.settings.bucket, Key=key)["Body"]
        except Exception as exc:
            raise self._translate(exc) from None
        return io.BufferedReader(_BodyReader(body), buffer_size=1024 * 1024)

    def read_bytes(self, key: str, max_bytes: int) -> bytes:
        info = self.stat(key)
        if info.size > max_bytes:
            raise OfcomSourceError("object_too_large", f"{key} is {info.size} bytes; the limit is {max_bytes}")
        try:
            with self.open(key) as stream:
                return stream.read()
        except OfcomSourceError:
            raise
        except Exception as exc:
            raise self._translate(exc) from None

    def list_keys(self, prefix: str, limit: int = 2000) -> list[str]:
        """Object keys under `prefix` (bounded). Needs s3:ListBucket on the bucket."""
        keys: list[str] = []
        token = None
        try:
            while len(keys) < limit:
                kw = {"Bucket": self.settings.bucket, "Prefix": prefix, **({"ContinuationToken": token} if token else {})}
                page = self.client.list_objects_v2(**kw)
                keys += [o["Key"] for o in page.get("Contents", []) if not o["Key"].endswith("/")]
                token = page.get("NextContinuationToken")
                if not token:
                    break
        except Exception as exc:
            raise self._translate(exc) from None
        return keys[:limit]

    def get_json_bytes(self, key: str) -> bytes | None:
        """Small processed-cache object, or None when absent."""
        try:
            return self.client.get_object(Bucket=self.settings.bucket, Key=key)["Body"].read()
        except Exception as exc:
            err = self._translate(exc)
            if err.code == "object_not_found":
                return None
            raise err from None

    def put_json_bytes(self, key: str, payload: bytes) -> None:
        try:
            self.client.put_object(Bucket=self.settings.bucket, Key=key, Body=payload, ContentType="application/json")
        except Exception as exc:
            raise self._translate(exc) from None
