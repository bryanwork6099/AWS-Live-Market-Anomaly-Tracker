import base64
import binascii
import json
import logging
import os
from datetime import datetime
from decimal import Decimal, InvalidOperation

import boto3

from src.processing.dynamodb_store import record_trade

logger = logging.getLogger()
logger.setLevel(logging.INFO)

DYNAMODB_TABLE_NAME = os.getenv(
    "DYNAMODB_TABLE_NAME",
    "live-market-anomaly-state"
)


def decode_kinesis_record(record: dict) -> dict:
    """Decode and parse one Kinesis record."""

    try:
        encoded_data = record["kinesis"]["data"]

        decoded_data = base64.b64decode(
            encoded_data,
            validate=True
        ).decode("utf-8")

        event = json.loads(decoded_data)

    except (
        KeyError,
        TypeError,
        ValueError,
        UnicodeDecodeError,
        binascii.Error,
        json.JSONDecodeError
    ) as error:
        raise ValueError("Invalid Kinesis record payload.") from error

    if not isinstance(event, dict):
        raise ValueError("Event must be a JSON object.")

    return event


def validate_timestamp(value: str, field_name: str) -> None:
    """Validate an ISO 8601 timestamp with timezone information."""

    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Invalid {field_name}.")

    try:
        parsed = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
    except ValueError as error:
        raise ValueError(
            f"Invalid {field_name} format."
        ) from error

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(
            f"{field_name} must include timezone information."
        )


def validate_market_event(event: dict) -> dict:
    """Validate the standardized Binance trade event."""

    if not isinstance(event, dict):
        raise ValueError("Event must be a JSON object.")

    required_fields = [
        "event_type",
        "symbol",
        "price",
        "quantity",
        "trade_id",
        "trade_time",
        "exchange_event_time",
        "ingestion_time",
        "source"
    ]

    missing_fields = [
        field for field in required_fields
        if field not in event
    ]

    if missing_fields:
        raise ValueError(
            f"Missing required fields: {missing_fields}"
        )

    if event["event_type"] != "market_trade":
        raise ValueError("Unsupported event type.")

    if event["source"] != "binance":
        raise ValueError("Unsupported event source.")

    if (
        not isinstance(event["symbol"], str)
        or not event["symbol"].strip()
    ):
        raise ValueError("Invalid market symbol.")

    if (
        not isinstance(event["trade_id"], str)
        or not event["trade_id"].strip()
    ):
        raise ValueError("Trade ID must be a non-empty string.")

    validate_timestamp(event["trade_time"], "trade_time")
    validate_timestamp(
        event["exchange_event_time"],
        "exchange_event_time"
    )
    validate_timestamp(event["ingestion_time"], "ingestion_time")

    try:
        price = Decimal(str(event["price"]))
        quantity = Decimal(str(event["quantity"]))

    except (InvalidOperation, ValueError) as error:
        raise ValueError("Invalid price or quantity.") from error

    if not price.is_finite() or price <= 0:
        raise ValueError("Price must be a positive finite number.")

    if not quantity.is_finite() or quantity <= 0:
        raise ValueError("Quantity must be a positive finite number.")

    return {
        **event,
        "symbol": event["symbol"].strip().upper(),
        "price": price,
        "quantity": quantity
    }


def lambda_handler(event, context, dynamodb_client=None):
    """
    Process Kinesis market events using durable DynamoDB storage.

    Invalid records are rejected without retry.
    Duplicate trades are acknowledged.
    Unexpected storage failures are returned for retry.
    """

    records = event.get("Records", [])

    if not records:
        return {"batchItemFailures": []}

    if dynamodb_client is None:
        dynamodb_client = boto3.client("dynamodb")

    processed_count = 0
    duplicate_count = 0
    late_count = 0
    rejected_count = 0
    batch_item_failures = []

    for record in records:
        try:
            market_event = decode_kinesis_record(record)
            validated_event = validate_market_event(market_event)

        except (
            KeyError,
            ValueError,
            TypeError,
            InvalidOperation
        ) as error:

            rejected_count += 1

            logger.error(
                "Market event rejected: %s",
                error
            )
            continue

        try:
            result = record_trade(
                dynamodb_client=dynamodb_client,
                table_name=DYNAMODB_TABLE_NAME,
                market_event=validated_event
            )

            if result["status"] == "duplicate":
                duplicate_count += 1

                logger.info(
                    "Duplicate trade acknowledged | symbol=%s | "
                    "trade_id=%s",
                    validated_event["symbol"],
                    validated_event["trade_id"]
                )
                continue

            if result["status"] == "late":
                late_count += 1

                logger.warning(
                    "Late trade excluded from candle | symbol=%s | "
                    "trade_id=%s | minute_bucket=%s",
                    validated_event["symbol"],
                    validated_event["trade_id"],
                    result["minute_bucket"]
                )
                continue

            processed_count += 1

            logger.info(
                "Trade stored | symbol=%s | trade_id=%s | "
                "price=%s | quantity=%s",
                validated_event["symbol"],
                validated_event["trade_id"],
                validated_event["price"],
                validated_event["quantity"]
            )

        except Exception:
            sequence_number = (
                record.get("kinesis", {}).get("sequenceNumber")
            )

            logger.exception(
                "Trade storage failed | symbol=%s | trade_id=%s",
                validated_event["symbol"],
                validated_event["trade_id"]
            )

            if not sequence_number:
                raise RuntimeError(
                    "Cannot report Kinesis retry without sequence number."
                )

            batch_item_failures.append({
                "itemIdentifier": sequence_number
            })

    logger.info(
        "Batch summary | processed=%s | duplicates=%s | "
        "late=%s | rejected=%s | retryable_failures=%s",
        processed_count,
        duplicate_count,
        late_count,
        rejected_count,
        len(batch_item_failures)
    )

    return {
        "batchItemFailures": batch_item_failures
    }
