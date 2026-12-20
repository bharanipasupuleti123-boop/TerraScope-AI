import json
import logging
from datetime import datetime, timezone
from typing import Any, Callable
from uuid import UUID

from app.schemas.analyses import AnalysisResponse
from app.services.analysis_repository import (
    AnalysisHistoryCursorError,
    AnalysisHistoryEntry,
    AnalysisHistoryPage,
    AnalysisPersistenceError,
    FailedAnalysis,
    decode_cursor,
    encode_cursor,
)
from app.services.aws_errors import aws_error_message

logger = logging.getLogger(__name__)
HISTORY_INDEX_NAME = "analysis-history-index"
HISTORY_PARTITION = "ANALYSIS"


class DynamoDBAnalysisRepository:
    """DynamoDB repository using analysis_id lookups and a paged history GSI."""

    def __init__(
        self,
        table_name: str,
        region: str,
        *,
        table: Any | None = None,
        resource_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.table_name = table_name
        self.region = region
        self._table_override = table
        self._resource_factory = resource_factory
        self._resource: Any | None = None

    def _table(self):
        if self._table_override is not None:
            return self._table_override
        if self._resource is None:
            try:
                if self._resource_factory is None:
                    import boto3

                    self._resource_factory = boto3.resource
                self._resource = self._resource_factory(
                    "dynamodb",
                    region_name=self.region,
                )
            except ImportError as error:
                raise AnalysisPersistenceError(
                    "Install the backend AWS dependencies before selecting DynamoDB."
                ) from error
            except Exception as error:
                logger.exception("Could not initialize the DynamoDB resource.")
                raise AnalysisPersistenceError(
                    aws_error_message(error, "DynamoDB")
                ) from error
        return self._resource.Table(self.table_name)

    @staticmethod
    def _history_sort_key(created_at: datetime, analysis_id: UUID) -> str:
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        timestamp = created_at.astimezone(timezone.utc).isoformat(
            timespec="microseconds"
        )
        return f"{timestamp}#{analysis_id}"

    def _base_item(
        self,
        analysis_id: UUID,
        created_at: datetime,
        status: str,
    ) -> dict[str, str]:
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        timestamp = created_at.astimezone(timezone.utc).isoformat()
        return {
            "analysis_id": str(analysis_id),
            "created_at": timestamp,
            "status": status,
            "history_partition": HISTORY_PARTITION,
            "history_sort_key": self._history_sort_key(created_at, analysis_id),
        }

    def check_available(self) -> None:
        try:
            self._table().load()
        except AnalysisPersistenceError:
            raise
        except Exception as error:
            logger.exception("DynamoDB analysis repository health check failed.")
            raise AnalysisPersistenceError(
                aws_error_message(error, "DynamoDB")
            ) from error

    def save_analysis(self, analysis: AnalysisResponse) -> None:
        item = self._base_item(
            analysis.analysis_id,
            analysis.created_at,
            "completed",
        )
        item["response_json"] = analysis.model_dump_json()
        item["requested_analysis_modules"] = ",".join(
            analysis.requested_analysis_modules
        )
        try:
            self._table().put_item(Item=item)
        except AnalysisPersistenceError:
            raise
        except Exception as error:
            logger.exception("Completed analysis could not be written to DynamoDB.")
            raise AnalysisPersistenceError(
                aws_error_message(error, "DynamoDB")
            ) from error

    def get_analysis(self, analysis_id: UUID) -> AnalysisResponse | None:
        try:
            response = self._table().get_item(
                Key={"analysis_id": str(analysis_id)},
                ConsistentRead=True,
            )
        except AnalysisPersistenceError:
            raise
        except Exception as error:
            logger.exception("Analysis could not be loaded from DynamoDB.")
            raise AnalysisPersistenceError(
                aws_error_message(error, "DynamoDB")
            ) from error

        item = response.get("Item")
        if not item or item.get("status") != "completed":
            return None
        try:
            return AnalysisResponse.model_validate_json(item["response_json"])
        except (KeyError, TypeError, ValueError) as error:
            logger.exception("Persisted DynamoDB analysis record is invalid.")
            raise AnalysisPersistenceError(
                "A stored DynamoDB analysis record is invalid."
            ) from error

    def save_failed_analysis(
        self,
        analysis_id: UUID,
        *,
        error_code: str,
        error_message: str,
    ) -> None:
        failed_at = datetime.now(timezone.utc)
        item = self._base_item(analysis_id, failed_at, "failed")
        item["error_code"] = error_code
        item["error_message"] = error_message
        try:
            self._table().put_item(Item=item)
        except AnalysisPersistenceError:
            raise
        except Exception as error:
            logger.exception("Failed analysis could not be written to DynamoDB.")
            raise AnalysisPersistenceError(
                aws_error_message(error, "DynamoDB")
            ) from error

    def get_failed_analysis(self, analysis_id: UUID) -> FailedAnalysis | None:
        try:
            response = self._table().get_item(
                Key={"analysis_id": str(analysis_id)},
                ConsistentRead=True,
            )
        except AnalysisPersistenceError:
            raise
        except Exception as error:
            logger.exception("Failed analysis could not be loaded from DynamoDB.")
            raise AnalysisPersistenceError(
                aws_error_message(error, "DynamoDB")
            ) from error

        item = response.get("Item")
        if not item or item.get("status") != "failed":
            return None
        try:
            return FailedAnalysis(
                analysis_id=analysis_id,
                failed_at=datetime.fromisoformat(item["created_at"]),
                error_code=item["error_code"],
                error_message=item["error_message"],
            )
        except (KeyError, TypeError, ValueError) as error:
            logger.exception("Persisted DynamoDB failure record is invalid.")
            raise AnalysisPersistenceError(
                "A stored DynamoDB analysis failure record is invalid."
            ) from error

    def list_history(
        self,
        *,
        limit: int,
        cursor: str | None = None,
    ) -> AnalysisHistoryPage:
        try:
            from boto3.dynamodb.conditions import Key
        except ImportError as error:
            raise AnalysisPersistenceError(
                "Install the backend AWS dependencies before selecting DynamoDB."
            ) from error

        arguments: dict[str, Any] = {
            "IndexName": HISTORY_INDEX_NAME,
            "KeyConditionExpression": Key("history_partition").eq(HISTORY_PARTITION),
            "ScanIndexForward": False,
            "Limit": limit,
        }

        if cursor:
            decoded = decode_cursor(cursor)
            required = ("analysis_id", "history_partition", "history_sort_key")
            if any(not isinstance(decoded.get(key), str) for key in required):
                raise AnalysisHistoryCursorError(
                    "The analysis history cursor is invalid."
                )
            arguments["ExclusiveStartKey"] = {
                key: decoded[key] for key in required
            }

        try:
            response = self._table().query(**arguments)
        except AnalysisPersistenceError:
            raise
        except Exception as error:
            logger.exception("Analysis history could not be loaded from DynamoDB.")
            raise AnalysisPersistenceError(
                aws_error_message(error, "DynamoDB")
            ) from error

        entries: list[AnalysisHistoryEntry] = []
        try:
            for item in response.get("Items", []):
                entries.append(
                    AnalysisHistoryEntry(
                        analysis_id=UUID(item["analysis_id"]),
                        created_at=datetime.fromisoformat(item["created_at"]),
                        status=item["status"],
                        failure_code=item.get("error_code"),
                    )
                )
        except (KeyError, TypeError, ValueError) as error:
            logger.exception("DynamoDB returned invalid analysis history metadata.")
            raise AnalysisPersistenceError(
                "DynamoDB returned invalid analysis history metadata."
            ) from error

        last_key = response.get("LastEvaluatedKey")
        next_cursor = encode_cursor(last_key) if last_key else None
        return AnalysisHistoryPage(entries=entries, next_cursor=next_cursor)
