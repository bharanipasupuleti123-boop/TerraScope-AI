import hashlib
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Literal, Protocol
from uuid import uuid4

from app.core.config import Settings, get_settings
from app.services.aws_errors import aws_error_message

logger = logging.getLogger(__name__)


class ArtifactStorageError(Exception):
    """Raised when a report or export cannot be stored or referenced."""


class ArtifactStorageConfigurationError(ArtifactStorageError):
    """Raised when the selected artifact backend lacks required configuration."""


@dataclass(frozen=True)
class StoredArtifact:
    backend: Literal["local", "s3"]
    bucket: str | None
    key: str
    content_type: str
    content_length: int
    etag: str
    version_id: str | None
    download_reference: str
    download_expires_in_seconds: int | None

    def model_dump(self) -> dict[str, object]:
        return asdict(self)


class ObjectStorage(Protocol):
    def put_bytes(
        self,
        *,
        key: str,
        payload: bytes,
        content_type: str,
        metadata: dict[str, str],
        local_download_reference: str,
    ) -> StoredArtifact: ...


class LocalFileStorage:
    """Private, path-confined local artifact storage for development."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _path_for(self, key: str) -> Path:
        path_key = PurePosixPath(key)
        if (
            not key
            or path_key.is_absolute()
            or "\\" in key
            or any(part in {"", ".", ".."} for part in key.split("/"))
        ):
            raise ArtifactStorageConfigurationError("The artifact object key is invalid.")
        root = self.root.resolve()
        path = root.joinpath(*path_key.parts).resolve()
        if not path.is_relative_to(root):
            raise ArtifactStorageConfigurationError("The artifact object key is invalid.")
        return path

    def put_bytes(
        self,
        *,
        key: str,
        payload: bytes,
        content_type: str,
        metadata: dict[str, str],
        local_download_reference: str,
    ) -> StoredArtifact:
        del metadata
        path = self._path_for(key)
        temporary_path: Path | None = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
            with temporary_path.open("xb") as output:
                output.write(payload)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary_path, path)
        except OSError as error:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Temporary local artifact could not be removed.")
            logger.exception("Artifact could not be written to local storage.")
            raise ArtifactStorageError(
                "The local artifact store is unavailable. Check its configured path."
            ) from error

        return StoredArtifact(
            backend="local",
            bucket=None,
            key=key,
            content_type=content_type,
            content_length=len(payload),
            etag=hashlib.sha256(payload).hexdigest(),
            version_id=None,
            download_reference=local_download_reference,
            download_expires_in_seconds=None,
        )

    def read_bytes(self, key: str) -> bytes:
        try:
            return self._path_for(key).read_bytes()
        except FileNotFoundError:
            raise
        except OSError as error:
            logger.exception("Artifact could not be read from local storage.")
            raise ArtifactStorageError(
                "The local artifact store is unavailable. Check its configured path."
            ) from error


class S3ObjectStorage:
    """Private S3 object storage that uses boto3's default credential chain."""

    def __init__(
        self,
        bucket: str,
        region: str,
        *,
        expires_in_seconds: int = 900,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.bucket = bucket
        self.region = region
        self.expires_in_seconds = expires_in_seconds
        self._client_factory = client_factory
        self._client_instance: Any | None = None

    def _client(self):
        if self._client_instance is None:
            try:
                if self._client_factory is None:
                    import boto3

                    self._client_factory = boto3.client
                self._client_instance = self._client_factory(
                    "s3",
                    region_name=self.region,
                )
            except ImportError as error:
                raise ArtifactStorageConfigurationError(
                    "Install the backend AWS dependencies before selecting S3 storage."
                ) from error
            except Exception as error:
                logger.exception("Could not initialize the S3 client.")
                raise ArtifactStorageError(
                    aws_error_message(error, "S3")
                ) from error
        return self._client_instance

    def put_bytes(
        self,
        *,
        key: str,
        payload: bytes,
        content_type: str,
        metadata: dict[str, str],
        local_download_reference: str,
    ) -> StoredArtifact:
        del local_download_reference
        try:
            client = self._client()
            response = client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=payload,
                ContentType=content_type,
                Metadata=metadata,
            )
            download_reference = client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": key},
                ExpiresIn=self.expires_in_seconds,
            )
        except ArtifactStorageError:
            raise
        except Exception as error:
            logger.exception("Artifact could not be written to private S3 storage.")
            raise ArtifactStorageError(aws_error_message(error, "S3")) from error

        return StoredArtifact(
            backend="s3",
            bucket=self.bucket,
            key=key,
            content_type=content_type,
            content_length=len(payload),
            etag=str(response.get("ETag") or hashlib.sha256(payload).hexdigest()),
            version_id=response.get("VersionId"),
            download_reference=download_reference,
            download_expires_in_seconds=self.expires_in_seconds,
        )


def create_object_storage(settings: Settings | None = None) -> ObjectStorage:
    settings = settings or get_settings()
    if settings.storage_backend == "local":
        return LocalFileStorage(settings.object_storage_path)
    if settings.storage_backend == "s3":
        bucket = settings.aws_s3_bucket.strip()
        if not bucket:
            raise ArtifactStorageConfigurationError(
                "STORAGE_BACKEND=s3 requires AWS_S3_BUCKET to name an existing private bucket."
            )
        return S3ObjectStorage(
            bucket=bucket,
            region=settings.aws_region,
            expires_in_seconds=settings.aws_download_url_expires_seconds,
        )
    raise ArtifactStorageConfigurationError("STORAGE_BACKEND is not supported.")
