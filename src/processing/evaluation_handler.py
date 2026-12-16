import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

from src.processing.anomaly_detector import (
    evaluate_candle_anomalies,
    validate_detector_config,
)
from src.processing.dynamodb_store import (
    deserialize_item,
    get_candles_before,
    get_mature_candles,
    serialize_item,
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)

HISTORY_LIMIT = 60
EVALUATION_TTL_SECONDS = 7 * 24 * 60 * 60


def _json_default(value):
    if isinstance(value, Decimal):
        return str(value)
    return str(value)


def _load_config():
    return validate_detector_config(
        price_change_threshold_percent=float(
            os.getenv("PRICE_CHANGE_THRESHOLD_PERCENT", "3.0")
        ),
        z_score_threshold=float(
            os.getenv("Z_SCORE_THRESHOLD", "3.0")
        ),
        volume_anomaly_multiplier=float(
            os.getenv("VOLUME_ANOMALY_MULTIPLIER", "3.0")
        ),
        minimum_history_points=int(
            os.getenv("MINIMUM_HISTORY_POINTS", "5")
        ),
    )


def _get_cursor(dynamodb, table_name, symbol):
    response = dynamodb.get_item(
        TableName=table_name,
        Key=serialize_item({
            "PK": f"SYMBOL#{symbol}",
            "SK": "CURSOR#EVALUATION",
        }),
        ConsistentRead=True,
    )

    item = response.get("Item")
    if not item:
        return None

    return deserialize_item(item).get("last_evaluated_candle_start")


def _get_evaluation(dynamodb, table_name, symbol, candle_start):
    response = dynamodb.get_item(
        TableName=table_name,
        Key=serialize_item({
            "PK": f"SYMBOL#{symbol}",
            "SK": f"EVALUATION#{candle_start}",
        }),
        ConsistentRead=True,
    )

    item = response.get("Item")
    return deserialize_item(item) if item else None


def _save_evaluation(
    dynamodb,
    table_name,
    symbol,
    candle,
    anomalies,
    now_epoch,
):
    has_anomalies = bool(anomalies)

    item = {
        "PK": f"SYMBOL#{symbol}",
        "SK": f"EVALUATION#{candle['candle_start']}",
        "record_type": "ANOMALY_EVALUATION",
        "symbol": symbol,
        "candle_start": candle["candle_start"],
        "evaluation_status": "EVALUATED",
        "anomalies_json": json.dumps(
            anomalies,
            default=_json_default,
        ),
        "anomaly_count": len(anomalies),
        "notification_status": (
            "PENDING" if has_anomalies else "NOT_REQUIRED"
        ),
        "ttl": now_epoch + EVALUATION_TTL_SECONDS,
    }

    try:
        dynamodb.put_item(
            TableName=table_name,
            Item=serialize_item(item),
            ConditionExpression=(
                "attribute_not_exists(PK) AND attribute_not_exists(SK)"
            ),
        )
        return item

    except ClientError as error:
        if (
            error.response.get("Error", {}).get("Code")
            != "ConditionalCheckFailedException"
        ):
            raise

        existing = _get_evaluation(
            dynamodb,
            table_name,
            symbol,
            candle["candle_start"],
        )

        if existing is None:
            raise RuntimeError(
                "Evaluation record conflicted but could not be retrieved."
            )

        return existing


def _update_notification_status(
    dynamodb,
    table_name,
    symbol,
    candle_start,
    status,
):
    dynamodb.update_item(
        TableName=table_name,
        Key=serialize_item({
            "PK": f"SYMBOL#{symbol}",
            "SK": f"EVALUATION#{candle_start}",
        }),
        UpdateExpression="SET notification_status = :status",
        ExpressionAttributeValues=serialize_item({
            ":status": status,
        }),
    )


def _publish_notification(
    sns,
    topic_arn,
    symbol,
    candle_start,
    anomalies,
):
    message = {
        "event_type": "market_anomaly",
        "symbol": symbol,
        "candle_start": candle_start,
        "detected_at": datetime.now(timezone.utc).isoformat(),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies,
    }

    sns.publish(
        TopicArn=topic_arn,
        Subject=f"Market anomaly detected: {symbol}",
        Message=json.dumps(message, default=_json_default),
    )


def _advance_cursor(
    dynamodb,
    table_name,
    symbol,
    previous_cursor,
    new_cursor,
):
    values = {
        ":new_cursor": new_cursor,
    }

    if previous_cursor is None:
        condition = "attribute_not_exists(last_evaluated_candle_start)"
    else:
        condition = "last_evaluated_candle_start = :previous_cursor"
        values[":previous_cursor"] = previous_cursor

    dynamodb.update_item(
        TableName=table_name,
        Key=serialize_item({
            "PK": f"SYMBOL#{symbol}",
            "SK": "CURSOR#EVALUATION",
        }),
        UpdateExpression=(
            "SET last_evaluated_candle_start = :new_cursor"
        ),
        ConditionExpression=condition,
        ExpressionAttributeValues=serialize_item(values),
    )


def evaluate_symbol(
    dynamodb,
    sns,
    table_name,
    symbol,
    topic_arn,
    config,
    now_epoch,
):
    cursor = _get_cursor(dynamodb, table_name, symbol)

    mature_candles = get_mature_candles(
        dynamodb,
        table_name,
        symbol,
        now_epoch=now_epoch,
        after_candle_start=cursor,
    )

    candidates = [
        candle
        for candle in mature_candles
        if cursor is None or candle["candle_start"] > cursor
    ]

    if not candidates:
        return {
            "symbol": symbol,
            "evaluated": 0,
            "notifications": 0,
        }

    # Load the 60 candles immediately preceding the first candidate.
    # This also supports recovery when the cursor is far behind.
    history = get_candles_before(
        dynamodb,
        table_name,
        symbol,
        candidates[0]["candle_start"],
        limit=HISTORY_LIMIT,
    )

    history.sort(key=lambda candle: candle["candle_start"])

    evaluated_count = 0
    notification_count = 0

    for candle in candidates:
        candle_start = candle["candle_start"]

        existing = _get_evaluation(
            dynamodb,
            table_name,
            symbol,
            candle_start,
        )

        if existing is None:
            anomalies = evaluate_candle_anomalies(
                current_candle=candle,
                historical_candles=history,
                config=config,
                window_minutes=int(
                    os.getenv("ANOMALY_WINDOW_MINUTES", "5")
                ),
            )

            existing = _save_evaluation(
                dynamodb,
                table_name,
                symbol,
                candle,
                anomalies,
                now_epoch,
            )

        anomalies = json.loads(
            existing.get("anomalies_json", "[]")
        )

        notification_status = existing.get(
            "notification_status",
            "NOT_REQUIRED",
        )

        # A pending notification must be completed before the cursor
        # advances beyond this candle.
        
        if notification_status == "PENDING":
            if not topic_arn:
                _update_notification_status(
                    dynamodb,
                    table_name,
                    symbol,
                    candle_start,
                    "NOT_CONFIGURED",
                )
            else:
                claim_id = str(uuid.uuid4())

                claimed = _claim_notification(
                    dynamodb,
                    table_name,
                    symbol,
                    candle_start,
                    claim_id,
                    int(time.time()),
                )

                if not claimed:
                    # Another invocation owns this notification.
                    # Do not advance the cursor past it.
                    break

                try:
                    _publish_notification(
                        sns,
                        topic_arn,
                        symbol,
                        candle_start,
                        anomalies,
                    )
                except Exception:
                    _release_notification_claim(
                        dynamodb,
                        table_name,
                        symbol,
                        candle_start,
                        claim_id,
                    )
                    raise

                _mark_notification_sent(
                    dynamodb,
                    table_name,
                    symbol,
                    candle_start,
                    claim_id,
                )

                notification_count += 1


        elif notification_status == "SENT":
            pass

        elif notification_status in (
            "NOT_REQUIRED",
            "NOT_CONFIGURED",
        ):
            pass

        else:
            raise RuntimeError(
                f"Unknown notification status: {notification_status}"
            )

        # Advance only after evaluation and notification handling.
        _advance_cursor(
            dynamodb,
            table_name,
            symbol,
            cursor,
            candle_start,
        )

        cursor = candle_start
        evaluated_count += 1

        history.append(candle)
        history = history[-HISTORY_LIMIT:]

    return {
        "symbol": symbol,
        "evaluated": evaluated_count,
        "notifications": notification_count,
    }


def lambda_handler(
    event,
    context,
    dynamodb_client=None,
    sns_client=None,
    now_epoch=None,
):
    table_name = os.getenv(
        "DYNAMODB_TABLE_NAME",
        "live-market-anomaly-state",
    )

    topic_arn = os.getenv("SNS_TOPIC_ARN", "").strip()

    symbols = [
        value.strip().upper()
        for value in os.getenv(
            "MARKET_SYMBOLS",
            "BTCUSDT,ETHUSDT,SOLUSDT",
        ).split(",")
        if value.strip()
    ]

    if not symbols:
        raise ValueError("MARKET_SYMBOLS must contain at least one symbol.")

    dynamodb = dynamodb_client or boto3.client(
        "dynamodb",
        region_name=os.getenv("AWS_REGION", "ap-southeast-1"),
    )

    sns = sns_client or boto3.client(
        "sns",
        region_name=os.getenv("AWS_REGION", "ap-southeast-1"),
    )

    config = _load_config()
    current_epoch = int(time.time()) if now_epoch is None else now_epoch

    results = []

    for symbol in symbols:
        result = evaluate_symbol(
            dynamodb=dynamodb,
            sns=sns,
            table_name=table_name,
            symbol=symbol,
            topic_arn=topic_arn,
            config=config,
            now_epoch=current_epoch,
        )

        results.append(result)

    summary = {
        "status": "completed",
        "symbols": results,
        "total_evaluated": sum(
            result["evaluated"] for result in results
        ),
        "total_notifications": sum(
            result["notifications"] for result in results
        ),
    }

    logger.info(json.dumps(summary))
    return summary

NOTIFICATION_LEASE_SECONDS = 300


def _claim_notification(
    dynamodb,
    table_name,
    symbol,
    candle_start,
    claim_id,
    now_epoch,
    lease_seconds=NOTIFICATION_LEASE_SECONDS,
):
    """Atomically claim a pending notification or reclaim an expired lease."""
    try:
        dynamodb.update_item(
            TableName=table_name,
            Key=serialize_item({
                "PK": f"SYMBOL#{symbol}",
                "SK": f"EVALUATION#{candle_start}",
            }),
            UpdateExpression=(
                "SET notification_status = :sending, "
                "notification_claim_id = :claim_id, "
                "notification_lease_until = :lease_until"
            ),
            ConditionExpression=(
                "notification_status = :pending OR "
                "(notification_status = :sending AND "
                "notification_lease_until < :now)"
            ),
            ExpressionAttributeValues=serialize_item({
                ":pending": "PENDING",
                ":sending": "SENDING",
                ":claim_id": claim_id,
                ":lease_until": now_epoch + lease_seconds,
                ":now": now_epoch,
            }),
        )
        return True

    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def _mark_notification_sent(
    dynamodb,
    table_name,
    symbol,
    candle_start,
    claim_id,
):
    """Mark an alert sent only if this invocation still owns the claim."""
    dynamodb.update_item(
        TableName=table_name,
        Key=serialize_item({
            "PK": f"SYMBOL#{symbol}",
            "SK": f"EVALUATION#{candle_start}",
        }),
        UpdateExpression=(
            "SET notification_status = :sent "
            "REMOVE notification_claim_id, notification_lease_until"
        ),
        ConditionExpression="notification_claim_id = :claim_id",
        ExpressionAttributeValues=serialize_item({
            ":sent": "SENT",
            ":claim_id": claim_id,
        }),
    )


def _release_notification_claim(
    dynamodb,
    table_name,
    symbol,
    candle_start,
    claim_id,
):
    """Return a failed publish to PENDING if this invocation owns the claim."""
    dynamodb.update_item(
        TableName=table_name,
        Key=serialize_item({
            "PK": f"SYMBOL#{symbol}",
            "SK": f"EVALUATION#{candle_start}",
        }),
        UpdateExpression=(
            "SET notification_status = :pending "
            "REMOVE notification_claim_id, notification_lease_until"
        ),
        ConditionExpression="notification_claim_id = :claim_id",
        ExpressionAttributeValues=serialize_item({
            ":pending": "PENDING",
            ":claim_id": claim_id,
        }),
    )
