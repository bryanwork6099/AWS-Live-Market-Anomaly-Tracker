from boto3.dynamodb.types import TypeDeserializer
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from src.processing.dynamodb_store import (
    get_minute_bucket,
    record_trade,
)


@pytest.fixture
def sample_event():
    return {
        "symbol": "BTCUSDT",
        "trade_id": "123456",
        "price": Decimal("50000.25"),
        "quantity": Decimal("0.015"),
        "trade_time": "2026-12-15T01:17:42+00:00",
    }


@pytest.fixture
def dynamodb_client():
    client = MagicMock()

    # Simulate a candle that does not exist yet.
    client.get_item.return_value = {}

    return client


def test_minute_bucket_utc_conversion():
    result = get_minute_bucket(
        "2026-12-15T09:17:42+08:00"
    )

    assert result == "2026-12-15T01:17:00Z"


def test_minute_bucket_rounds_down():
    result = get_minute_bucket(
        "2026-12-15T01:17:59+00:00"
    )

    assert result == "2026-12-15T01:17:00Z"



def test_record_trade_success(
    dynamodb_client,
    sample_event
):
    result = record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        sample_event,
        now_epoch=1797297600
    )

    assert result["status"] == "processed"
    assert result["symbol"] == "BTCUSDT"
    assert result["trade_id"] == "123456"
    assert result["candle_version"] == 1

    dynamodb_client.get_item.assert_called_once()
    dynamodb_client.transact_write_items.assert_called_once()

    transaction = (
        dynamodb_client.transact_write_items.call_args.kwargs[
            "TransactItems"
        ]
    )

    assert len(transaction) == 2
    assert "Put" in transaction[0]
    assert "Put" in transaction[1]


def test_transaction_contains_deduplication_condition(
    dynamodb_client,
    sample_event
):
    record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        sample_event,
        now_epoch=1797297600
    )

    transaction = (
        dynamodb_client.transact_write_items.call_args.kwargs[
            "TransactItems"
        ]
    )

    condition = transaction[0]["Put"]["ConditionExpression"]

    assert "attribute_not_exists(PK)" in condition
    assert "attribute_not_exists(SK)" in condition


def test_transaction_uses_exact_table_name(
    dynamodb_client,
    sample_event
):
    record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        sample_event,
        now_epoch=1797297600
    )

    transaction = (
        dynamodb_client.transact_write_items.call_args.kwargs[
            "TransactItems"
        ]
    )

    assert all(
        operation["Put"]["TableName"]
        == "live-market-anomaly-state"
        for operation in transaction
    )

def test_duplicate_trade_is_ignored(
    dynamodb_client,
    sample_event
):
    dynamodb_client.transact_write_items.side_effect = ClientError(
        {
            "Error": {
                "Code": "TransactionCanceledException",
                "Message": "Transaction cancelled"
            },
            "CancellationReasons": [
                {
                    "Code": "ConditionalCheckFailed",
                    "Message": "Trade already exists"
                },
                {
                    "Code": "None"
                }
            ]
        },
        "TransactWriteItems"
    )

    result = record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        sample_event,
        now_epoch=1797297600
    )

    assert result["status"] == "duplicate"
    dynamodb_client.transact_write_items.assert_called_once()


def test_unexpected_transaction_error_is_raised(
    dynamodb_client,
    sample_event
):
    dynamodb_client.transact_write_items.side_effect = ClientError(
        {
            "Error": {
                "Code": "ProvisionedThroughputExceededException",
                "Message": "Throughput exceeded"
            }
        },
        "TransactWriteItems"
    )

    with pytest.raises(ClientError):
        record_trade(
            dynamodb_client,
            "live-market-anomaly-state",
            sample_event,
            now_epoch=1797297600
        )


@pytest.mark.parametrize(
    "price,quantity",
    [
        (Decimal("0"), Decimal("0.01")),
        (Decimal("-1"), Decimal("0.01")),
        (Decimal("50000"), Decimal("0")),
        (Decimal("50000"), Decimal("-1")),
    ]
)
def test_invalid_price_or_quantity_rejected(
    dynamodb_client,
    sample_event,
    price,
    quantity
):
    sample_event["price"] = price
    sample_event["quantity"] = quantity

    with pytest.raises(ValueError):
        record_trade(
            dynamodb_client,
            "live-market-anomaly-state",
            sample_event
        )

    dynamodb_client.transact_write_items.assert_not_called()


def test_missing_trade_id_rejected(
    dynamodb_client,
    sample_event
):
    sample_event["trade_id"] = ""

    with pytest.raises(ValueError):
        record_trade(
            dynamodb_client,
            "live-market-anomaly-state",
            sample_event
        )

    dynamodb_client.transact_write_items.assert_not_called()

def test_transaction_preserves_decimal_precision(
    dynamodb_client,
    sample_event
):
    record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        sample_event,
        now_epoch=1797297600
    )

    transaction = (
        dynamodb_client.transact_write_items.call_args.kwargs[
            "TransactItems"
        ]
    )

    deserialize = TypeDeserializer().deserialize

    trade_item = transaction[0]["Put"]["Item"]

    assert deserialize(trade_item["price"]) == Decimal("50000.25")
    assert deserialize(trade_item["quantity"]) == Decimal("0.015")


def test_transaction_candle_values_and_ttl(
    dynamodb_client,
    sample_event
):
    record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        sample_event,
        now_epoch=1797297600
    )

    transaction = (
        dynamodb_client.transact_write_items.call_args.kwargs[
            "TransactItems"
        ]
    )

    deserialize = TypeDeserializer().deserialize

    candle_item = transaction[1]["Put"]["Item"]

    candle = {
        key: deserialize(value)
        for key, value in candle_item.items()
    }

    assert candle["PK"] == "SYMBOL#BTCUSDT"
    assert candle["SK"] == "WINDOW#2026-12-15T01:17:00Z"

    assert candle["open_price"] == Decimal("50000.25")
    assert candle["high"] == Decimal("50000.25")
    assert candle["low"] == Decimal("50000.25")
    assert candle["close_price"] == Decimal("50000.25")

    assert candle["base_volume"] == Decimal("0.015")
    assert candle["quote_volume"] == Decimal("750.00375")
    assert candle["trade_count"] == 1

    assert candle["open_trade_id"] == "123456"
    assert candle["close_trade_id"] == "123456"

    assert candle["version"] == 1
    assert candle["ttl"] == 1797297600 + 86400

def test_out_of_order_trade_corrects_open_without_changing_close(
    dynamodb_client,
    sample_event
):
    # First trade arrives at 01:17:42.
    record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        sample_event,
        now_epoch=1797297600
    )

    first_transaction = (
        dynamodb_client.transact_write_items.call_args.kwargs[
            "TransactItems"
        ]
    )

    # Simulate the candle already stored in DynamoDB.
    dynamodb_client.get_item.return_value = {
        "Item": first_transaction[1]["Put"]["Item"]
    }

    # An earlier exchange trade arrives later.
    earlier_event = {
        **sample_event,
        "trade_id": "123455",
        "price": Decimal("49900.00"),
        "quantity": Decimal("0.020"),
        "trade_time": "2026-12-15T01:17:10+00:00"
    }

    result = record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        earlier_event,
        now_epoch=1797297600
    )

    assert result["status"] == "processed"
    assert result["candle_version"] == 2

    second_transaction = (
        dynamodb_client.transact_write_items.call_args.kwargs[
            "TransactItems"
        ]
    )

    deserialize = TypeDeserializer().deserialize

    candle = {
        key: deserialize(value)
        for key, value in second_transaction[1]["Put"]["Item"].items()
    }

    assert candle["open_price"] == Decimal("49900.00")
    assert candle["open_trade_id"] == "123455"

    # The original trade remains the latest event.
    assert candle["close_price"] == Decimal("50000.25")
    assert candle["close_trade_id"] == "123456"

    assert candle["high"] == Decimal("50000.25")
    assert candle["low"] == Decimal("49900.00")

    assert candle["base_volume"] == Decimal("0.035")
    assert candle["quote_volume"] == Decimal("1748.00375")
    assert candle["trade_count"] == 2
    assert candle["version"] == 2

def test_trade_at_lateness_deadline_is_accepted(
    dynamodb_client,
    sample_event
):
    result = record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        sample_event,
        now_epoch=1797297780
    )

    assert result["status"] == "processed"
    assert result["candle_version"] == 1

    dynamodb_client.get_item.assert_called_once()
    dynamodb_client.transact_write_items.assert_called_once()

    transaction = (
        dynamodb_client.transact_write_items.call_args.kwargs[
            "TransactItems"
        ]
    )

    assert len(transaction) == 2


def test_trade_after_lateness_deadline_is_excluded_from_candle(
    dynamodb_client,
    sample_event
):
    result = record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        sample_event,
        now_epoch=1797297781
    )

    assert result["status"] == "late"
    assert result["symbol"] == "BTCUSDT"
    assert result["trade_id"] == "123456"

    # A late trade is deduplicated but does not read or update a candle.
    dynamodb_client.get_item.assert_not_called()
    dynamodb_client.transact_write_items.assert_called_once()

    transaction = (
        dynamodb_client.transact_write_items.call_args.kwargs[
            "TransactItems"
        ]
    )

    assert len(transaction) == 1
    assert "Put" in transaction[0]

    assert (
        transaction[0]["Put"]["Item"]["SK"]["S"]
        == "TRADE#123456"
    )

def test_same_timestamp_uses_numeric_trade_id_order(
    dynamodb_client
):
    from src.processing.dynamodb_store import record_trade

    timestamp = "2026-12-15T01:17:42+00:00"

    first_event = {
        "symbol": "BTCUSDT",
        "trade_id": "9",
        "trade_time": timestamp,
        "price": "50000",
        "quantity": "0.01"
    }

    second_event = {
        "symbol": "BTCUSDT",
        "trade_id": "10",
        "trade_time": timestamp,
        "price": "50100",
        "quantity": "0.02"
    }

    first_result = record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        first_event,
        now_epoch=1797297600
    )

    assert first_result["status"] == "processed"

    existing_candle = {
        "PK": "SYMBOL#BTCUSDT",
        "SK": "WINDOW#2026-12-15T01:17:00Z",
        "ttl": 1797384000,
        "candle_start": "2026-12-15T01:17:00Z",
        "open_time": "2026-12-15T01:17:42.000000Z",
        "open_trade_id": "9",
        "open_price": Decimal("50000"),
        "high": Decimal("50000"),
        "low": Decimal("50000"),
        "close_time": "2026-12-15T01:17:42.000000Z",
        "close_trade_id": "9",
        "close_price": Decimal("50000"),
        "base_volume": Decimal("0.01"),
        "quote_volume": Decimal("500"),
        "trade_count": 1,
        "version": 1
    }

    from src.processing.dynamodb_store import serialize_item

    dynamodb_client.get_item.return_value = {
        "Item": serialize_item(existing_candle)
    }

    second_result = record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        second_event,
        now_epoch=1797297600
    )

    assert second_result["status"] == "processed"

    transaction = dynamodb_client.transact_write_items.call_args_list[-1]
    candle_item = transaction.kwargs["TransactItems"][1]["Put"]["Item"]

    from src.processing.dynamodb_store import deserialize_item

    candle = deserialize_item(candle_item)

    assert candle["open_trade_id"] == "9"
    assert candle["close_trade_id"] == "10"
    assert candle["open_price"] == Decimal("50000")
    assert candle["close_price"] == Decimal("50100")

def test_transaction_cancellation_without_reasons_is_raised(
    dynamodb_client,
    sample_event
):
    dynamodb_client.transact_write_items.side_effect = ClientError(
        {
            "Error": {
                "Code": "TransactionCanceledException",
                "Message": "Transaction cancelled"
            }
        },
        "TransactWriteItems"
    )

    with pytest.raises(ClientError):
        record_trade(
            dynamodb_client,
            "live-market-anomaly-state",
            sample_event,
            now_epoch=1797297600
        )

    dynamodb_client.transact_write_items.assert_called_once()

def test_candle_version_conflict_retries_successfully(
    dynamodb_client,
    sample_event
):
    from src.processing.dynamodb_store import (
        deserialize_item,
        serialize_item,
    )

    # Simulate another Lambda invocation creating the candle
    # after our initial read but before our transaction.
    concurrent_candle = {
        "PK": "SYMBOL#BTCUSDT",
        "SK": "WINDOW#2026-12-15T01:17:00Z",
        "ttl": 1797384000,
        "candle_start": "2026-12-15T01:17:00Z",
        "open_time": "2026-12-15T01:17:40.000000Z",
        "open_trade_id": "123455",
        "open_price": Decimal("49900"),
        "high": Decimal("49900"),
        "low": Decimal("49900"),
        "close_time": "2026-12-15T01:17:40.000000Z",
        "close_trade_id": "123455",
        "close_price": Decimal("49900"),
        "base_volume": Decimal("0.02"),
        "quote_volume": Decimal("998"),
        "trade_count": 1,
        "version": 1
    }

    # First read: no candle.
    # Second read: another invocation's updated candle.
    dynamodb_client.get_item.side_effect = [
        {},
        {"Item": serialize_item(concurrent_candle)}
    ]

    # First transaction fails because the candle version changed.
    # Second transaction succeeds.
    dynamodb_client.transact_write_items.side_effect = [
        ClientError(
            {
                "Error": {
                    "Code": "TransactionCanceledException",
                    "Message": "Transaction cancelled"
                },
                "CancellationReasons": [
                    {"Code": "None"},
                    {
                        "Code": "ConditionalCheckFailed",
                        "Message": "Candle version changed"
                    }
                ]
            },
            "TransactWriteItems"
        ),
        {}
    ]

    result = record_trade(
        dynamodb_client,
        "live-market-anomaly-state",
        sample_event,
        now_epoch=1797297600
    )

    assert result["status"] == "processed"
    assert result["candle_version"] == 2

    assert dynamodb_client.get_item.call_count == 2
    assert dynamodb_client.transact_write_items.call_count == 2

    final_transaction = (
        dynamodb_client.transact_write_items.call_args.kwargs[
            "TransactItems"
        ]
    )

    final_candle = deserialize_item(
        final_transaction[1]["Put"]["Item"]
    )

    assert final_candle["version"] == 2
    assert final_candle["trade_count"] == 2
    assert final_candle["open_price"] == Decimal("49900")
    assert final_candle["close_price"] == Decimal("50000.25")
    assert final_candle["base_volume"] == Decimal("0.035")
    assert final_candle["quote_volume"] == Decimal("1748.00375")

def test_get_recent_candles_returns_deserialized_items():
    from src.processing.dynamodb_store import (
        get_recent_candles,
        serialize_item
    )

    candle = {
        "PK": "SYMBOL#BTCUSDT",
        "SK": "WINDOW#2026-12-15T10:00:00Z",
        "close_price": Decimal("50000"),
        "base_volume": Decimal("1.5"),
        "trade_count": 10
    }

    client = MagicMock()
    client.query.return_value = {
        "Items": [serialize_item(candle)]
    }

    result = get_recent_candles(
        client,
        "live-market-anomaly-state",
        "BTCUSDT",
        limit=60
    )

    assert result == [candle]

    client.query.assert_called_once()

    query_args = client.query.call_args.kwargs

    assert query_args["TableName"] == "live-market-anomaly-state"
    assert query_args["ScanIndexForward"] is False
    assert query_args["Limit"] == 60


def test_get_recent_candles_returns_empty_list():
    from src.processing.dynamodb_store import get_recent_candles

    client = MagicMock()
    client.query.return_value = {"Items": []}

    result = get_recent_candles(
        client,
        "live-market-anomaly-state",
        "BTCUSDT"
    )

    assert result == []


@pytest.mark.parametrize(
    "symbol,limit",
    [
        ("", 60),
        ("BTCUSDT", 0),
        ("BTCUSDT", 1001),
        ("BTCUSDT", True),
    ]
)
def test_get_recent_candles_rejects_invalid_arguments(
    symbol,
    limit
):
    from src.processing.dynamodb_store import get_recent_candles

    client = MagicMock()

    with pytest.raises(ValueError):
        get_recent_candles(
            client,
            "live-market-anomaly-state",
            symbol,
            limit
        )

    client.query.assert_not_called()


def test_get_mature_candles_excludes_exact_deadline():
    from src.processing.dynamodb_store import (
        get_mature_candles,
    )

    candle_start = datetime(
        2026, 12, 15, 12, 0, tzinfo=timezone.utc
    )
    exact_deadline = int(candle_start.timestamp()) + 360

    client = MagicMock()
    client.query.return_value = {"Items": []}

    result = get_mature_candles(
        client,
        "live-market-anomaly-state",
        "BTCUSDT",
        now_epoch=exact_deadline
    )

    assert result == []

    query_args = client.query.call_args.kwargs
    assert query_args["ScanIndexForward"] is True
    assert query_args["ExpressionAttributeValues"]


def test_get_mature_candles_includes_candle_after_deadline():
    from src.processing.dynamodb_store import (
        get_mature_candles,
        serialize_item,
    )

    candle = {
        "PK": "SYMBOL#BTCUSDT",
        "SK": "WINDOW#2026-12-15T12:00:00Z",
        "close_price": Decimal("50000"),
        "base_volume": Decimal("1.5"),
        "trade_count": 10
    }

    candle_start = datetime(
        2026, 12, 15, 12, 0, tzinfo=timezone.utc
    )
    after_deadline = int(candle_start.timestamp()) + 361

    client = MagicMock()
    client.query.return_value = {
        "Items": [serialize_item(candle)]
    }

    result = get_mature_candles(
        client,
        "live-market-anomaly-state",
        "BTCUSDT",
        now_epoch=after_deadline
    )

    assert result == [candle]


def test_get_mature_candles_handles_pagination():
    from src.processing.dynamodb_store import (
        get_mature_candles,
        serialize_item,
    )

    earlier_candle = {
        "PK": "SYMBOL#BTCUSDT",
        "SK": "WINDOW#2026-12-15T11:59:00Z",
        "close_price": Decimal("49900"),
        "base_volume": Decimal("1.0")
    }

    later_candle = {
        "PK": "SYMBOL#BTCUSDT",
        "SK": "WINDOW#2026-12-15T12:00:00Z",
        "close_price": Decimal("50000"),
        "base_volume": Decimal("1.5")
    }

    client = MagicMock()
    client.query.side_effect = [
        {
            "Items": [serialize_item(earlier_candle)],
            "LastEvaluatedKey": {
                "PK": {"S": "SYMBOL#BTCUSDT"},
                "SK": {"S": "WINDOW#2026-12-15T11:59:00Z"}
            }
        },
        {
            "Items": [serialize_item(later_candle)]
        }
    ]

    candle_start = datetime(
        2026, 12, 15, 12, 0, tzinfo=timezone.utc
    )

    result = get_mature_candles(
        client,
        "live-market-anomaly-state",
        "BTCUSDT",
        now_epoch=int(candle_start.timestamp()) + 361,
        page_size=1
    )

    assert result == [earlier_candle, later_candle]
    assert client.query.call_count == 2

    second_query = client.query.call_args_list[1].kwargs
    assert "ExclusiveStartKey" in second_query

def test_get_mature_candles_uses_inclusive_cursor():
    from src.processing.dynamodb_store import get_mature_candles

    client = MagicMock()
    client.query.return_value = {"Items": []}

    get_mature_candles(
        client,
        "live-market-anomaly-state",
        "BTCUSDT",
        now_epoch=1797336361,
        after_candle_start="2026-12-15T12:00:00Z"
    )

    query_args = client.query.call_args.kwargs
    values = query_args["ExpressionAttributeValues"]

    assert values[":first_window"]["S"] == (
        "WINDOW#2026-12-15T12:00:00Z"
    )
    assert query_args["ScanIndexForward"] is True


@pytest.mark.parametrize(
    "cursor",
    ["", "   ", 123]
)
def test_get_mature_candles_rejects_invalid_cursor(cursor):
    from src.processing.dynamodb_store import get_mature_candles

    client = MagicMock()

    with pytest.raises(ValueError):
        get_mature_candles(
            client,
            "live-market-anomaly-state",
            "BTCUSDT",
            now_epoch=1797336361,
            after_candle_start=cursor
        )

    client.query.assert_not_called()
