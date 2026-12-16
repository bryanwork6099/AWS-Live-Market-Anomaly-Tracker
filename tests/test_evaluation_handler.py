import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock

from botocore.exceptions import ClientError
import pytest

from src.processing import evaluation_handler as handler
from src.processing.anomaly_detector import validate_detector_config


def make_candle(minutes_ago=0, price="50000", volume="1"):
    timestamp = (
        datetime.now(timezone.utc).replace(second=0, microsecond=0)
        - timedelta(minutes=minutes_ago)
    ).strftime("%Y-%m-%dT%H:%M:00Z")

    return {
        "PK": "SYMBOL#BTCUSDT",
        "SK": f"WINDOW#{timestamp}",
        "candle_start": timestamp,
        "close_price": Decimal(price),
        "base_volume": Decimal(volume),
        "trade_count": 10,
    }


@pytest.fixture
def config():
    return validate_detector_config()


def prepare_evaluator(
    monkeypatch,
    candles,
    cursor=None,
    history=None,
    anomalies=None,
    existing=None,
):
    dynamodb = MagicMock()
    sns = MagicMock()

    monkeypatch.setattr(
        handler,
        "_get_cursor",
        lambda *args: cursor,
    )

    monkeypatch.setattr(
        handler,
        "get_mature_candles",
        lambda *args, **kwargs: candles,
    )

    monkeypatch.setattr(
        handler,
        "get_candles_before",
        lambda *args, **kwargs: list(history or []),
    )

    monkeypatch.setattr(
        handler,
        "_get_evaluation",
        lambda *args: existing,
    )

    saved = []

    def save(*args):
        symbol = args[2]
        candle = args[3]
        findings = args[4]

        item = {
            "symbol": symbol,
            "candle_start": candle["candle_start"],
            "anomalies_json": json.dumps(
                findings,
                default=handler._json_default,
            ),
            "notification_status": (
                "PENDING" if findings else "NOT_REQUIRED"
            ),
        }

        saved.append(item)
        return item

    monkeypatch.setattr(handler, "_save_evaluation", save)

    advanced = []

    monkeypatch.setattr(
        handler,
        "_advance_cursor",
        lambda *args: advanced.append(args),
    )

    notification_updates = []

    monkeypatch.setattr(
        handler,
        "_update_notification_status",
        lambda *args: notification_updates.append(args),
    )

    claims = []

    def claim_notification(*args):
        claims.append(args)
        return True

    monkeypatch.setattr(
        handler,
        "_claim_notification",
        claim_notification,
    )

    marked_sent = []

    monkeypatch.setattr(
        handler,
        "_mark_notification_sent",
        lambda *args: marked_sent.append(args),
    )

    released_claims = []

    monkeypatch.setattr(
        handler,
        "_release_notification_claim",
        lambda *args: released_claims.append(args),
    )

    published = []

    monkeypatch.setattr(
        handler,
        "_publish_notification",
        lambda *args: published.append(args),
    )

    detector_calls = []

    def detect(**kwargs):
        detector_calls.append(kwargs)
        return anomalies or []

    monkeypatch.setattr(
        handler,
        "evaluate_candle_anomalies",
        detect,
    )

    return {
        "dynamodb": dynamodb,
        "sns": sns,
        "saved": saved,
        "advanced": advanced,
        "notification_updates": notification_updates,
        "claims": claims,
        "marked_sent": marked_sent,
        "released_claims": released_claims,
        "published": published,
        "detector_calls": detector_calls,
    }


def test_evaluator_skips_candles_at_or_before_cursor(
    monkeypatch,
    config,
):
    first = make_candle(minutes_ago=10)
    second = make_candle(minutes_ago=9)
    third = make_candle(minutes_ago=8)

    setup = prepare_evaluator(
        monkeypatch,
        candles=[first, second, third],
        cursor=second["candle_start"],
    )

    result = handler.evaluate_symbol(
        setup["dynamodb"],
        setup["sns"],
        "test-table",
        "BTCUSDT",
        "",
        config,
        int(datetime.now(timezone.utc).timestamp()),
    )

    assert result["evaluated"] == 1
    assert len(setup["detector_calls"]) == 1
    assert setup["detector_calls"][0]["current_candle"] == third
    assert setup["advanced"][0][-1] == third["candle_start"]


def test_evaluator_processes_backlog_in_chronological_order(
    monkeypatch,
    config,
):
    candles = [
        make_candle(minutes_ago=10),
        make_candle(minutes_ago=9),
        make_candle(minutes_ago=8),
    ]

    setup = prepare_evaluator(
        monkeypatch,
        candles=candles,
        history=[make_candle(minutes_ago=11)],
    )

    result = handler.evaluate_symbol(
        setup["dynamodb"],
        setup["sns"],
        "test-table",
        "BTCUSDT",
        "",
        config,
        int(datetime.now(timezone.utc).timestamp()),
    )

    assert result["evaluated"] == 3

    evaluated_timestamps = [
        call["current_candle"]["candle_start"]
        for call in setup["detector_calls"]
    ]

    assert evaluated_timestamps == [
        candle["candle_start"] for candle in candles
    ]

    assert len(setup["advanced"]) == 3

    second_history = setup["detector_calls"][1]["historical_candles"]
    third_history = setup["detector_calls"][2]["historical_candles"]

    assert candles[0] in second_history
    assert candles[0] in third_history
    assert candles[1] in third_history


def test_evaluator_publishes_anomaly_and_marks_sent(
    monkeypatch,
    config,
):
    candle = make_candle(minutes_ago=10)

    anomalies = [{
        "anomaly_type": "price_movement",
        "change_percent": Decimal("4.5"),
        "direction": "up",
    }]

    setup = prepare_evaluator(
        monkeypatch,
        candles=[candle],
        anomalies=anomalies,
    )

    result = handler.evaluate_symbol(
        setup["dynamodb"],
        setup["sns"],
        "test-table",
        "BTCUSDT",
        "arn:aws:sns:ap-southeast-1:123456789012:alerts",
        config,
        int(datetime.now(timezone.utc).timestamp()),
    )

    assert result["notifications"] == 1
    assert len(setup["published"]) == 1
    assert len(setup["claims"]) == 1
    assert len(setup["marked_sent"]) == 1
    assert setup["released_claims"] == []
    assert setup["notification_updates"] == []
    assert len(setup["advanced"]) == 1


def test_failed_notification_releases_claim_and_does_not_advance_cursor(
    monkeypatch,
    config,
):
    candle = make_candle(minutes_ago=10)

    setup = prepare_evaluator(
        monkeypatch,
        candles=[candle],
        anomalies=[{"anomaly_type": "volume_spike"}],
    )

    def fail_publish(*args):
        raise RuntimeError("SNS unavailable")

    monkeypatch.setattr(
        handler,
        "_publish_notification",
        fail_publish,
    )

    with pytest.raises(RuntimeError, match="SNS unavailable"):
        handler.evaluate_symbol(
            setup["dynamodb"],
            setup["sns"],
            "test-table",
            "BTCUSDT",
            "arn:aws:sns:ap-southeast-1:123456789012:alerts",
            config,
            int(datetime.now(timezone.utc).timestamp()),
        )

    assert setup["saved"]
    assert len(setup["claims"]) == 1
    assert setup["released_claims"]
    assert setup["marked_sent"] == []
    assert setup["advanced"] == []


def test_pending_notification_is_retried_without_reevaluation(
    monkeypatch,
    config,
):
    candle = make_candle(minutes_ago=10)

    existing = {
        "anomalies_json": json.dumps([
            {"anomaly_type": "volume_spike"}
        ]),
        "notification_status": "PENDING",
    }

    setup = prepare_evaluator(
        monkeypatch,
        candles=[candle],
        existing=existing,
    )

    result = handler.evaluate_symbol(
        setup["dynamodb"],
        setup["sns"],
        "test-table",
        "BTCUSDT",
        "arn:aws:sns:ap-southeast-1:123456789012:alerts",
        config,
        int(datetime.now(timezone.utc).timestamp()),
    )

    assert result["evaluated"] == 1
    assert result["notifications"] == 1
    assert setup["detector_calls"] == []
    assert setup["saved"] == []
    assert len(setup["published"]) == 1
    assert len(setup["claims"]) == 1
    assert len(setup["marked_sent"]) == 1
    assert setup["released_claims"] == []
    assert setup["notification_updates"] == []


def test_evaluation_continues_without_sns_configuration(
    monkeypatch,
    config,
):
    candle = make_candle(minutes_ago=10)

    setup = prepare_evaluator(
        monkeypatch,
        candles=[candle],
        anomalies=[{"anomaly_type": "volume_spike"}],
    )

    result = handler.evaluate_symbol(
        setup["dynamodb"],
        setup["sns"],
        "test-table",
        "BTCUSDT",
        "",
        config,
        int(datetime.now(timezone.utc).timestamp()),
    )

    assert result["evaluated"] == 1
    assert result["notifications"] == 0
    assert setup["published"] == []
    assert setup["notification_updates"]
    assert setup["notification_updates"][0][-1] == "NOT_CONFIGURED"
    assert setup["claims"] == []
    assert setup["advanced"]


def test_no_mature_candles_does_not_advance_cursor(
    monkeypatch,
    config,
):
    setup = prepare_evaluator(
        monkeypatch,
        candles=[],
        cursor=None,
    )

    result = handler.evaluate_symbol(
        setup["dynamodb"],
        setup["sns"],
        "test-table",
        "BTCUSDT",
        "",
        config,
        int(datetime.now(timezone.utc).timestamp()),
    )

    assert result["evaluated"] == 0
    assert setup["detector_calls"] == []
    assert setup["advanced"] == []


def test_existing_sent_evaluation_is_not_published_again(
    monkeypatch,
    config,
):
    candle = make_candle(minutes_ago=10)

    existing = {
        "anomalies_json": json.dumps([
            {"anomaly_type": "price_movement"}
        ]),
        "notification_status": "SENT",
    }

    setup = prepare_evaluator(
        monkeypatch,
        candles=[candle],
        existing=existing,
    )

    result = handler.evaluate_symbol(
        setup["dynamodb"],
        setup["sns"],
        "test-table",
        "BTCUSDT",
        "arn:aws:sns:ap-southeast-1:123456789012:alerts",
        config,
        int(datetime.now(timezone.utc).timestamp()),
    )

    assert result["evaluated"] == 1
    assert result["notifications"] == 0
    assert setup["published"] == []
    assert setup["claims"] == []
    assert setup["detector_calls"] == []
    assert len(setup["advanced"]) == 1


def test_evaluator_rejects_unknown_notification_status(
    monkeypatch,
    config,
):
    candle = make_candle(minutes_ago=10)

    setup = prepare_evaluator(
        monkeypatch,
        candles=[candle],
        existing={
            "anomalies_json": "[]",
            "notification_status": "UNKNOWN",
        },
    )

    with pytest.raises(RuntimeError, match="Unknown notification status"):
        handler.evaluate_symbol(
            setup["dynamodb"],
            setup["sns"],
            "test-table",
            "BTCUSDT",
            "",
            config,
            int(datetime.now(timezone.utc).timestamp()),
        )

    assert setup["advanced"] == []


def test_save_evaluation_persists_serialized_record():
    dynamodb = MagicMock()
    candle = make_candle(minutes_ago=10)

    anomalies = [{
        "anomaly_type": "price_movement",
        "change_percent": Decimal("4.5"),
    }]

    result = handler._save_evaluation(
        dynamodb,
        "test-table",
        "BTCUSDT",
        candle,
        anomalies,
        1800000000,
    )

    request = dynamodb.put_item.call_args.kwargs
    stored = handler.deserialize_item(request["Item"])

    assert stored["PK"] == "SYMBOL#BTCUSDT"
    assert stored["SK"] == f"EVALUATION#{candle['candle_start']}"
    assert stored["evaluation_status"] == "EVALUATED"
    assert stored["notification_status"] == "PENDING"
    assert stored["anomaly_count"] == 1
    assert json.loads(stored["anomalies_json"])[0]["change_percent"] == "4.5"
    assert stored["ttl"] == 1800000000 + handler.EVALUATION_TTL_SECONDS
    assert result == stored

    assert "attribute_not_exists(PK)" in request["ConditionExpression"]


def test_save_evaluation_marks_no_anomalies_as_not_required():
    dynamodb = MagicMock()
    candle = make_candle(minutes_ago=10)

    handler._save_evaluation(
        dynamodb,
        "test-table",
        "BTCUSDT",
        candle,
        [],
        1800000000,
    )

    stored = handler.deserialize_item(
        dynamodb.put_item.call_args.kwargs["Item"]
    )

    assert stored["anomaly_count"] == 0
    assert stored["notification_status"] == "NOT_REQUIRED"
    assert json.loads(stored["anomalies_json"]) == []


def test_save_evaluation_recovers_existing_record_after_conflict():
    dynamodb = MagicMock()
    candle = make_candle(minutes_ago=10)

    existing = {
        "PK": "SYMBOL#BTCUSDT",
        "SK": f"EVALUATION#{candle['candle_start']}",
        "anomalies_json": "[]",
        "notification_status": "SENT",
    }

    dynamodb.put_item.side_effect = ClientError(
        {
            "Error": {
                "Code": "ConditionalCheckFailedException",
                "Message": "Record already exists",
            }
        },
        "PutItem",
    )

    dynamodb.get_item.return_value = {
        "Item": handler.serialize_item(existing)
    }

    result = handler._save_evaluation(
        dynamodb,
        "test-table",
        "BTCUSDT",
        candle,
        [],
        1800000000,
    )

    assert result == existing
    dynamodb.put_item.assert_called_once()
    dynamodb.get_item.assert_called_once()


def test_save_evaluation_raises_if_conflict_record_cannot_be_retrieved():
    dynamodb = MagicMock()

    dynamodb.put_item.side_effect = ClientError(
        {
            "Error": {
                "Code": "ConditionalCheckFailedException",
                "Message": "Record already exists",
            }
        },
        "PutItem",
    )

    dynamodb.get_item.return_value = {}

    with pytest.raises(RuntimeError, match="could not be retrieved"):
        handler._save_evaluation(
            dynamodb,
            "test-table",
            "BTCUSDT",
            make_candle(minutes_ago=10),
            [],
            1800000000,
        )


def test_get_cursor_deserializes_saved_timestamp():
    dynamodb = MagicMock()

    dynamodb.get_item.return_value = {
        "Item": handler.serialize_item({
            "PK": "SYMBOL#BTCUSDT",
            "SK": "CURSOR#EVALUATION",
            "last_evaluated_candle_start": "2026-12-15T10:00:00Z",
        })
    }

    result = handler._get_cursor(
        dynamodb,
        "test-table",
        "BTCUSDT",
    )

    assert result == "2026-12-15T10:00:00Z"

    request = dynamodb.get_item.call_args.kwargs
    assert request["ConsistentRead"] is True


def test_get_cursor_returns_none_when_cursor_missing():
    dynamodb = MagicMock()
    dynamodb.get_item.return_value = {}

    result = handler._get_cursor(
        dynamodb,
        "test-table",
        "BTCUSDT",
    )

    assert result is None


def test_advance_cursor_uses_conditional_initial_write():
    dynamodb = MagicMock()

    handler._advance_cursor(
        dynamodb,
        "test-table",
        "BTCUSDT",
        None,
        "2026-12-15T10:00:00Z",
    )

    request = dynamodb.update_item.call_args.kwargs

    assert request["ConditionExpression"] == (
        "attribute_not_exists(last_evaluated_candle_start)"
    )

    values = handler.deserialize_item(
        request["ExpressionAttributeValues"]
    )

    assert values[":new_cursor"] == "2026-12-15T10:00:00Z"


def test_advance_cursor_requires_previous_cursor_match():
    dynamodb = MagicMock()

    handler._advance_cursor(
        dynamodb,
        "test-table",
        "BTCUSDT",
        "2026-12-15T09:59:00Z",
        "2026-12-15T10:00:00Z",
    )

    request = dynamodb.update_item.call_args.kwargs

    assert request["ConditionExpression"] == (
        "last_evaluated_candle_start = :previous_cursor"
    )

    values = handler.deserialize_item(
        request["ExpressionAttributeValues"]
    )

    assert values[":previous_cursor"] == "2026-12-15T09:59:00Z"
    assert values[":new_cursor"] == "2026-12-15T10:00:00Z"


def test_update_notification_status():
    dynamodb = MagicMock()

    handler._update_notification_status(
        dynamodb,
        "test-table",
        "BTCUSDT",
        "2026-12-15T10:00:00Z",
        "SENT",
    )

    request = dynamodb.update_item.call_args.kwargs

    assert request["UpdateExpression"] == (
        "SET notification_status = :status"
    )

    values = handler.deserialize_item(
        request["ExpressionAttributeValues"]
    )

    assert values[":status"] == "SENT"


def test_publish_notification_builds_valid_sns_message():
    sns = MagicMock()

    handler._publish_notification(
        sns,
        "arn:aws:sns:ap-southeast-1:123456789012:alerts",
        "BTCUSDT",
        "2026-12-15T10:00:00Z",
        [{
            "anomaly_type": "price_movement",
            "change_percent": Decimal("4.5"),
        }],
    )

    request = sns.publish.call_args.kwargs
    message = json.loads(request["Message"])

    assert request["Subject"] == "Market anomaly detected: BTCUSDT"
    assert message["event_type"] == "market_anomaly"
    assert message["symbol"] == "BTCUSDT"
    assert message["anomaly_count"] == 1
    assert message["anomalies"][0]["change_percent"] == "4.5"


def test_get_candles_before_uses_exclusive_upper_minute():
    dynamodb = MagicMock()

    expected_candle = make_candle(minutes_ago=3)

    dynamodb.query.return_value = {
        "Items": [
            handler.serialize_item(expected_candle)
        ]
    }

    result = handler.get_candles_before(
        dynamodb,
        "test-table",
        "BTCUSDT",
        "2026-12-15T10:10:00Z",
        limit=60,
    )

    assert result == [expected_candle]

    request = dynamodb.query.call_args.kwargs
    values = handler.deserialize_item(
        request["ExpressionAttributeValues"]
    )

    assert values[":first_window"] == "WINDOW#0000"
    assert values[":last_window"] == "WINDOW#2026-12-15T10:09:00Z"
    assert request["ScanIndexForward"] is False
    assert request["Limit"] == 60


@pytest.mark.parametrize(
    "symbol,timestamp,limit",
    [
        ("", "2026-12-15T10:10:00Z", 60),
        ("BTCUSDT", "", 60),
        ("BTCUSDT", "invalid", 60),
        ("BTCUSDT", "2026-12-15T10:10:00", 60),
        ("BTCUSDT", "2026-12-15T10:10:00Z", 0),
        ("BTCUSDT", "2026-12-15T10:10:00Z", 1001),
        ("BTCUSDT", "2026-12-15T10:10:00Z", True),
    ],
)
def test_get_candles_before_rejects_invalid_arguments(
    symbol,
    timestamp,
    limit,
):
    dynamodb = MagicMock()

    with pytest.raises(ValueError):
        handler.get_candles_before(
            dynamodb,
            "test-table",
            symbol,
            timestamp,
            limit,
        )

    dynamodb.query.assert_not_called()


def test_claim_notification_sets_lease_and_claim_id():
    dynamodb = MagicMock()

    result = handler._claim_notification(
        dynamodb,
        "test-table",
        "BTCUSDT",
        "2026-12-15T10:00:00Z",
        "claim-123",
        1800000000,
    )

    assert result is True

    request = dynamodb.update_item.call_args.kwargs
    values = handler.deserialize_item(
        request["ExpressionAttributeValues"]
    )

    assert values[":pending"] == "PENDING"
    assert values[":sending"] == "SENDING"
    assert values[":claim_id"] == "claim-123"
    assert values[":lease_until"] == 1800000300
    assert values[":now"] == 1800000000
    assert "notification_lease_until < :now" in request["ConditionExpression"]


def test_claim_notification_returns_false_when_already_claimed():
    dynamodb = MagicMock()

    dynamodb.update_item.side_effect = ClientError(
        {
            "Error": {
                "Code": "ConditionalCheckFailedException",
                "Message": "Notification already claimed",
            }
        },
        "UpdateItem",
    )

    result = handler._claim_notification(
        dynamodb,
        "test-table",
        "BTCUSDT",
        "2026-12-15T10:00:00Z",
        "claim-123",
        1800000000,
    )

    assert result is False


def test_claim_notification_propagates_unexpected_errors():
    dynamodb = MagicMock()

    dynamodb.update_item.side_effect = ClientError(
        {
            "Error": {
                "Code": "AccessDeniedException",
                "Message": "Access denied",
            }
        },
        "UpdateItem",
    )

    with pytest.raises(ClientError):
        handler._claim_notification(
            dynamodb,
            "test-table",
            "BTCUSDT",
            "2026-12-15T10:00:00Z",
            "claim-123",
            1800000000,
        )


def test_mark_notification_sent_requires_claim_owner():
    dynamodb = MagicMock()

    handler._mark_notification_sent(
        dynamodb,
        "test-table",
        "BTCUSDT",
        "2026-12-15T10:00:00Z",
        "claim-123",
    )

    request = dynamodb.update_item.call_args.kwargs
    values = handler.deserialize_item(
        request["ExpressionAttributeValues"]
    )

    assert values[":sent"] == "SENT"
    assert values[":claim_id"] == "claim-123"
    assert request["ConditionExpression"] == (
        "notification_claim_id = :claim_id"
    )


def test_release_notification_claim_returns_record_to_pending():
    dynamodb = MagicMock()

    handler._release_notification_claim(
        dynamodb,
        "test-table",
        "BTCUSDT",
        "2026-12-15T10:00:00Z",
        "claim-123",
    )

    request = dynamodb.update_item.call_args.kwargs
    values = handler.deserialize_item(
        request["ExpressionAttributeValues"]
    )

    assert values[":pending"] == "PENDING"
    assert values[":claim_id"] == "claim-123"
    assert request["ConditionExpression"] == (
        "notification_claim_id = :claim_id"
    )
    assert "REMOVE notification_claim_id" in request["UpdateExpression"]
