import sys
from datetime import datetime, timezone
from types import ModuleType
from unittest.mock import Mock
from uuid import UUID

import pytest

from app.core.config import Settings
from app.schemas.analyses import AnalysisResponse
from app.services import analysis_store, object_storage
from app.services.analysis_repository import AnalysisPersistenceError
from app.services.dynamodb_analysis_repository import (
    HISTORY_INDEX_NAME,
    HISTORY_PARTITION,
    DynamoDBAnalysisRepository,
)
from app.services.object_storage import (
    ArtifactStorageConfigurationError,
    ArtifactStorageError,
    LocalFileStorage,
    S3ObjectStorage,
    create_object_storage,
)


ANALYSIS_ID = UUID("00000000-0000-0000-0000-000000000123")
CREATED_AT = datetime(2026, 12, 19, 12, 30, tzinfo=timezone.utc)


class ExampleAnalysis:
    analysis_id = ANALYSIS_ID
    created_at = CREATED_AT
    requested_analysis_modules = ["indices"]

    @staticmethod
    def model_dump_json() -> str:
        return '{"analysis_id":"00000000-0000-0000-0000-000000000123"}'


def _stub_boto3_key(monkeypatch) -> None:
    boto3_module = ModuleType("boto3")
    boto3_module.__path__ = []  # type: ignore[attr-defined]
    dynamodb_module = ModuleType("boto3.dynamodb")
    dynamodb_module.__path__ = []  # type: ignore[attr-defined]
    conditions_module = ModuleType("boto3.dynamodb.conditions")

    class FakeKey:
        def __init__(self, name: str) -> None:
            self.name = name

        def eq(self, value: str):
            return ("eq", self.name, value)

    conditions_module.Key = FakeKey  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "boto3", boto3_module)
    monkeypatch.setitem(sys.modules, "boto3.dynamodb", dynamodb_module)
    monkeypatch.setitem(sys.modules, "boto3.dynamodb.conditions", conditions_module)


def test_local_storage_is_default_and_writes_without_aws_calls(tmp_path, monkeypatch) -> None:
    settings = Settings(
        _env_file=None,
        storage_backend="local",
        object_storage_path=tmp_path / "objects",
    )
    monkeypatch.setattr(object_storage, "get_settings", lambda: settings)

    storage = create_object_storage()
    stored = storage.put_bytes(
        key=f"analyses/{ANALYSIS_ID}/report.pdf",
        payload=b"%PDF-test",
        content_type="application/pdf",
        metadata={"analysis_id": str(ANALYSIS_ID)},
        local_download_reference=f"/api/v1/analyses/{ANALYSIS_ID}/report.pdf",
    )

    assert isinstance(storage, LocalFileStorage)
    assert stored.backend == "local"
    assert stored.bucket is None
    assert stored.content_length == len(b"%PDF-test")
    assert stored.download_reference.endswith("/report.pdf")
    assert (tmp_path / "objects" / "analyses" / str(ANALYSIS_ID) / "report.pdf").read_bytes() == b"%PDF-test"


def test_aws_configuration_defaults_preserve_local_backends(monkeypatch) -> None:
    for name in (
        "AWS_REGION",
        "AWS_S3_BUCKET",
        "AWS_DYNAMODB_TABLE",
        "STORAGE_BACKEND",
        "ANALYSIS_REPOSITORY",
    ):
        monkeypatch.delenv(name, raising=False)

    settings = Settings(_env_file=None)

    assert settings.aws_region == "ap-south-1"
    assert settings.aws_s3_bucket == ""
    assert settings.aws_dynamodb_table == ""
    assert settings.storage_backend == "local"
    assert settings.analysis_repository == "sqlite"


def test_local_storage_rejects_traversal_keys(tmp_path) -> None:
    storage = LocalFileStorage(tmp_path)

    with pytest.raises(ArtifactStorageConfigurationError):
        storage.put_bytes(
            key="../outside.json",
            payload=b"{}",
            content_type="application/json",
            metadata={},
            local_download_reference="/download",
        )


def test_s3_storage_uses_private_put_and_a_presigned_download_reference() -> None:
    client = Mock()
    client.put_object.return_value = {"ETag": '"etag-value"', "VersionId": "v1"}
    client.generate_presigned_url.return_value = "https://s3.example.test/signed-object"
    client_factory = Mock(return_value=client)
    storage = S3ObjectStorage(
        "private-reports",
        "ap-south-1",
        expires_in_seconds=600,
        client_factory=client_factory,
    )

    stored = storage.put_bytes(
        key=f"analyses/{ANALYSIS_ID}/report.pdf",
        payload=b"%PDF-test",
        content_type="application/pdf",
        metadata={"analysis_id": str(ANALYSIS_ID), "artifact_type": "report"},
        local_download_reference="/unused-in-s3-mode",
    )

    client_factory.assert_called_once_with("s3", region_name="ap-south-1")
    client.put_object.assert_called_once_with(
        Bucket="private-reports",
        Key=f"analyses/{ANALYSIS_ID}/report.pdf",
        Body=b"%PDF-test",
        ContentType="application/pdf",
        Metadata={"analysis_id": str(ANALYSIS_ID), "artifact_type": "report"},
    )
    assert "ACL" not in client.put_object.call_args.kwargs
    client.generate_presigned_url.assert_called_once_with(
        "get_object",
        Params={
            "Bucket": "private-reports",
            "Key": f"analyses/{ANALYSIS_ID}/report.pdf",
        },
        ExpiresIn=600,
    )
    assert stored.backend == "s3"
    assert stored.bucket == "private-reports"
    assert stored.version_id == "v1"
    assert stored.download_reference == "https://s3.example.test/signed-object"
    assert stored.download_expires_in_seconds == 600


def test_s3_missing_credentials_are_reported_without_sdk_details() -> None:
    no_credentials_error = type("NoCredentialsError", (Exception,), {})
    client = Mock()
    client.put_object.side_effect = no_credentials_error("private credential detail")
    storage = S3ObjectStorage(
        "private-reports",
        "ap-south-1",
        client_factory=Mock(return_value=client),
    )

    with pytest.raises(ArtifactStorageError) as raised:
        storage.put_bytes(
            key=f"analyses/{ANALYSIS_ID}/export.json",
            payload=b"{}",
            content_type="application/json",
            metadata={},
            local_download_reference="/unused",
        )

    assert "AWS credentials were not found" in str(raised.value)
    assert "private credential detail" not in str(raised.value)
    client.generate_presigned_url.assert_not_called()


def test_s3_mode_requires_an_existing_bucket_name_without_creating_a_client() -> None:
    settings = Settings(_env_file=None, storage_backend="s3", aws_s3_bucket="")

    with pytest.raises(ArtifactStorageConfigurationError, match="AWS_S3_BUCKET"):
        create_object_storage(settings)


def test_analysis_repository_defaults_to_sqlite_and_needs_no_aws_configuration(
    monkeypatch, tmp_path
) -> None:
    settings = Settings(
        _env_file=None,
        analysis_database_path=tmp_path / "analyses.sqlite3",
        analysis_repository="sqlite",
    )
    monkeypatch.setattr(analysis_store, "get_settings", lambda: settings)

    repository = analysis_store.get_analysis_repository()
    repository.check_available()

    assert type(repository).__name__ == "SQLiteAnalysisRepository"


def test_dynamodb_repository_is_lazy_and_uses_default_region_configuration(
    monkeypatch,
) -> None:
    settings = Settings(
        _env_file=None,
        analysis_repository="dynamodb",
        aws_dynamodb_table="terra-analysis",
    )
    monkeypatch.setattr(analysis_store, "get_settings", lambda: settings)

    repository = analysis_store.get_analysis_repository()

    assert isinstance(repository, DynamoDBAnalysisRepository)
    assert repository.table_name == "terra-analysis"
    assert repository.region == "ap-south-1"
    assert repository._resource is None


def test_dynamodb_repository_uses_stable_primary_key_and_consistent_reads(
    monkeypatch,
) -> None:
    table = Mock()
    resource = Mock()
    resource.Table.return_value = table
    resource_factory = Mock(return_value=resource)
    repository = DynamoDBAnalysisRepository(
        "analysis-metadata",
        "ap-south-1",
        resource_factory=resource_factory,
    )

    repository.save_analysis(ExampleAnalysis())  # type: ignore[arg-type]

    item = table.put_item.call_args.kwargs["Item"]
    assert item["analysis_id"] == str(ANALYSIS_ID)
    assert item["status"] == "completed"
    assert item["history_partition"] == HISTORY_PARTITION
    assert item["history_sort_key"].endswith(f"#{ANALYSIS_ID}")
    assert "response_json" in item
    assert resource_factory.call_args.args == ("dynamodb",)
    assert resource_factory.call_args.kwargs == {"region_name": "ap-south-1"}

    table.get_item.return_value = {"Item": item}
    loaded_result = Mock()
    parse_json = Mock(return_value=loaded_result)
    monkeypatch.setattr(AnalysisResponse, "model_validate_json", parse_json)

    assert repository.get_analysis(ANALYSIS_ID) is loaded_result
    table.get_item.assert_called_once_with(
        Key={"analysis_id": str(ANALYSIS_ID)},
        ConsistentRead=True,
    )
    parse_json.assert_called_once_with(item["response_json"])


def test_dynamodb_failure_records_share_the_stable_analysis_key() -> None:
    table = Mock()
    repository = DynamoDBAnalysisRepository(
        "analysis-metadata",
        "ap-south-1",
        table=table,
    )

    repository.save_failed_analysis(
        ANALYSIS_ID,
        error_code="earth_engine_unavailable",
        error_message="Earth Engine is unavailable.",
    )

    item = table.put_item.call_args.kwargs["Item"]
    assert item["analysis_id"] == str(ANALYSIS_ID)
    assert item["status"] == "failed"
    assert item["error_code"] == "earth_engine_unavailable"
    table.get_item.return_value = {"Item": item}

    failed = repository.get_failed_analysis(ANALYSIS_ID)

    assert failed is not None
    assert failed.analysis_id == ANALYSIS_ID
    assert failed.error_message == "Earth Engine is unavailable."
    table.get_item.assert_called_once_with(
        Key={"analysis_id": str(ANALYSIS_ID)},
        ConsistentRead=True,
    )


def test_dynamodb_history_queries_the_declared_gsi_without_a_table_scan(
    monkeypatch,
) -> None:
    _stub_boto3_key(monkeypatch)
    table = Mock()
    table.query.return_value = {
        "Items": [
            {
                "analysis_id": str(ANALYSIS_ID),
                "created_at": CREATED_AT.isoformat(),
                "status": "completed",
            }
        ],
        "LastEvaluatedKey": {
            "analysis_id": str(ANALYSIS_ID),
            "history_partition": HISTORY_PARTITION,
            "history_sort_key": f"{CREATED_AT.isoformat()}#{ANALYSIS_ID}",
        },
    }
    repository = DynamoDBAnalysisRepository(
        "analysis-metadata",
        "ap-south-1",
        table=table,
    )

    page = repository.list_history(limit=10)

    assert page.entries[0].analysis_id == ANALYSIS_ID
    assert page.entries[0].status == "completed"
    assert page.next_cursor
    assert table.query.call_args.kwargs["IndexName"] == HISTORY_INDEX_NAME
    assert table.query.call_args.kwargs["ScanIndexForward"] is False
    assert table.query.call_args.kwargs["KeyConditionExpression"] == (
        "eq",
        "history_partition",
        HISTORY_PARTITION,
    )
    table.scan.assert_not_called()


def test_dynamodb_missing_table_configuration_fails_before_aws_call(monkeypatch) -> None:
    settings = Settings(
        _env_file=None,
        analysis_repository="dynamodb",
        aws_dynamodb_table="",
    )
    monkeypatch.setattr(analysis_store, "get_settings", lambda: settings)

    with pytest.raises(AnalysisPersistenceError, match="AWS_DYNAMODB_TABLE"):
        analysis_store.get_analysis_repository()


def test_dynamodb_missing_credentials_return_a_clear_repository_error() -> None:
    missing_credentials = type("NoCredentialsError", (Exception,), {})
    table = Mock()
    table.get_item.side_effect = missing_credentials("private credential detail")
    repository = DynamoDBAnalysisRepository(
        "analysis-metadata",
        "ap-south-1",
        table=table,
    )

    with pytest.raises(AnalysisPersistenceError) as raised:
        repository.get_analysis(ANALYSIS_ID)

    assert "AWS credentials were not found" in str(raised.value)
    assert "private credential detail" not in str(raised.value)
