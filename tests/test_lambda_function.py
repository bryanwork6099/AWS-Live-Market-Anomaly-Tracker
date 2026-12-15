import base64
import json
from decimal import Decimal
from unittest.mock import patch
from botocore.exceptions import ClientError
from src.processing.lambda_function import lambda_handler

import pytest

from src.processing.lambda_function import (
    decode_kinesis_record,
    validate_market_event,
)


def sample_market_event(price="50000", quantity="0.01"):
    return {
        "event_type": "market_trade",
        "symbol": "BTCUSDT",
        "price": price,
        "quantity": quantity,
        "trade_id": "123456",
        "trade_time": "2026-12-14T08:00:00+00:00",
        "exchange_event_time": "2026-12-14T08:00:01+00:00",
        "ingestion_time": "2026-12-14T08:00:02+00:00",
        "source": "binance"
    }


def make_kinesis_record(event):
    encoded = base64.b64encode(
        json.dumps(event).encode("utf-8")
    ).decode("utf-8")

    return {
        "kinesis": {
            "data": encoded
        }
    }


def test_decode_kinesis_record():
    event = sample_market_event()
    record = make_kinesis_record(event)

    decoded = decode_kinesis_record(record)

    assert decoded["symbol"] == "BTCUSDT"
    assert decoded["price"] == "50000"
    assert decoded["trade_id"] == "123456"


def test_validate_market_event():
    validated = validate_market_event(
        sample_market_event()
    )

    assert validated["symbol"] == "BTCUSDT"
    assert validated["price"] == Decimal("50000")
    assert validated["quantity"] == Decimal("0.01")
    assert validated["trade_id"] == "123456"
    assert validated["trade_time"] == "2026-12-14T08:00:00+00:00"


def test_symbol_is_normalized():
    event = sample_market_event()
    event["symbol"] = " btcusdt "

    validated = validate_market_event(event)

    assert validated["symbol"] == "BTCUSDT"


def test_reject_missing_required_field():
    event = sample_market_event()
    del event["trade_id"]

    with pytest.raises(ValueError):
        validate_market_event(event)


@pytest.mark.parametrize(
    "price,quantity",
    [
        ("0", "0.01"),
        ("-10", "0.01"),
        ("NaN", "0.01"),
        ("Infinity", "0.01"),
        ("50000", "0"),
        ("50000", "-1"),
        ("50000", "Infinity")
    ]
)
def test_reject_invalid_price_or_quantity(price, quantity):
    with pytest.raises(ValueError):
        validate_market_event(
            sample_market_event(price, quantity)
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("trade_time", "invalid"),
        ("exchange_event_time", "invalid"),
        ("ingestion_time", "invalid"),
        ("trade_time", "2026-12-14T08:00:00"),
        ("exchange_event_time", "2026-12-14T08:00:00"),
        ("ingestion_time", "2026-12-14T08:00:00")
    ]
)
def test_reject_invalid_or_timezone_naive_timestamps(field, value):
    event = sample_market_event()
    event[field] = value

    with pytest.raises(ValueError):
        validate_market_event(event)


@pytest.mark.parametrize(
    "trade_id",
    ["", " ", None, 123456]
)
def test_reject_invalid_trade_id(trade_id):
    event = sample_market_event()
    event["trade_id"] = trade_id

    with pytest.raises(ValueError):
        validate_market_event(event)

def make_kinesis_record_with_sequence(event, sequence_number="100"):
    record = make_kinesis_record(event)
    record["kinesis"]["sequenceNumber"] = sequence_number
    return record

def test_lambda_handler_processes_valid_record():
    record = make_kinesis_record_with_sequence(
        sample_market_event(),
        "100"
    )
    mock_client = object()

    with patch(
        "src.processing.lambda_function.record_trade"
    ) as mocked_record_trade:

        mocked_record_trade.return_value = {
            "status": "processed",
            "symbol": "BTCUSDT",
            "trade_id": "123456"
        }

        result = lambda_handler(
            {"Records": [record]},
            None,
            dynamodb_client=mock_client
        )

    assert result == {"batchItemFailures": []}

    mocked_record_trade.assert_called_once()

    call_kwargs = mocked_record_trade.call_args.kwargs

    assert call_kwargs["table_name"] == "live-market-anomaly-state"
    assert call_kwargs["dynamodb_client"] is mock_client
    assert call_kwargs["market_event"]["symbol"] == "BTCUSDT"

def test_lambda_handler_acknowledges_duplicate_record():
    record = make_kinesis_record_with_sequence(
        sample_market_event(),
        "101"
    )

    with patch(
        "src.processing.lambda_function.record_trade"
    ) as mocked_record_trade:

        mocked_record_trade.return_value = {
            "status": "duplicate",
            "symbol": "BTCUSDT",
            "trade_id": "123456"
        }

        result = lambda_handler(
            {"Records": [record]},
            None,
            dynamodb_client=object()
        )

    assert result == {"batchItemFailures": []}
    mocked_record_trade.assert_called_once()

def test_lambda_handler_rejects_invalid_record_without_retry():
    event = sample_market_event()
    del event["trade_id"]

    record = make_kinesis_record_with_sequence(
        event,
        "102"
    )

    with patch(
        "src.processing.lambda_function.record_trade"
    ) as mocked_record_trade:

        result = lambda_handler(
            {"Records": [record]},
            None,
            dynamodb_client=object()
        )

    assert result == {"batchItemFailures": []}
    mocked_record_trade.assert_not_called()

def test_lambda_handler_returns_retryable_storage_failure():
    record = make_kinesis_record_with_sequence(
        sample_market_event(),
        "103"
    )

    with patch(
        "src.processing.lambda_function.record_trade"
    ) as mocked_record_trade:

        mocked_record_trade.side_effect = RuntimeError(
            "Simulated DynamoDB failure"
        )

        result = lambda_handler(
            {"Records": [record]},
            None,
            dynamodb_client=object()
        )

    assert result == {
        "batchItemFailures": [
            {"itemIdentifier": "103"}
        ]
    }

    mocked_record_trade.assert_called_once()

def test_lambda_handler_acknowledges_late_record():
    record = make_kinesis_record_with_sequence(
        sample_market_event(),
        sequence_number="200"
    )

    with patch(
        "src.processing.lambda_function.record_trade",
        return_value={
            "status": "late",
            "symbol": "BTCUSDT",
            "trade_id": "123456",
            "minute_bucket": "2026-12-15T01:17:00Z"
        }
    ) as mock_record_trade:

        result = lambda_handler(
            {"Records": [record]},
            None,
            dynamodb_client=object()
        )

    assert result == {"batchItemFailures": []}
    mock_record_trade.assert_called_once()