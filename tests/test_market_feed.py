from datetime import datetime, timezone
from unittest.mock import patch

from botocore.exceptions import ClientError

from src.ingestion.market_feed import (
    normalize_trade,
    publish_to_kinesis,
)


def sample_message():
    return {
        "stream": "btcusdt@trade",
        "data": {
            "e": "trade",
            "E": 1797233703290,
            "T": 1797233703000,
            "s": "BTCUSDT",
            "t": 7025589048,
            "p": "47419.18000000",
            "q": "0.00012000"
        }
    }


def test_normalize_trade():
    event = normalize_trade(sample_message())

    assert event["event_type"] == "market_trade"
    assert event["symbol"] == "BTCUSDT"
    assert event["price"] == "47419.18000000"
    assert event["quantity"] == "0.00012000"
    assert event["trade_id"] == "7025589048"
    assert event["source"] == "binance"

    trade_time = datetime.fromisoformat(
        event["trade_time"]
    )

    exchange_time = datetime.fromisoformat(
        event["exchange_event_time"]
    )

    ingestion_time = datetime.fromisoformat(
        event["ingestion_time"]
    )

    assert trade_time.utcoffset() == timezone.utc.utcoffset(trade_time)
    assert exchange_time.utcoffset() == timezone.utc.utcoffset(exchange_time)
    assert ingestion_time.utcoffset() == timezone.utc.utcoffset(ingestion_time)

    assert trade_time < exchange_time


@patch("src.ingestion.market_feed.kinesis")
def test_publish_to_kinesis_success(mock_kinesis):
    mock_kinesis.put_record.return_value = {
        "ShardId": "shardId-000000000000",
        "SequenceNumber": "123456789"
    }

    event = normalize_trade(sample_message())

    response = publish_to_kinesis(event)

    assert response["ShardId"] == "shardId-000000000000"

    mock_kinesis.put_record.assert_called_once()

    call_arguments = mock_kinesis.put_record.call_args.kwargs

    assert call_arguments["StreamName"] == "live-market-anomaly-stream"
    assert call_arguments["PartitionKey"] == "BTCUSDT"


@patch("src.ingestion.market_feed.time.sleep")
@patch("src.ingestion.market_feed.kinesis")
def test_publish_to_kinesis_retries_then_succeeds(
    mock_kinesis,
    mock_sleep
):
    mock_kinesis.put_record.side_effect = [
        ClientError(
            {
                "Error": {
                    "Code": "ProvisionedThroughputExceededException",
                    "Message": "Temporary throttling"
                }
            },
            "PutRecord"
        ),
        {
            "ShardId": "shardId-000000000000",
            "SequenceNumber": "123456789"
        }
    ]

    event = normalize_trade(sample_message())

    response = publish_to_kinesis(event)

    assert response["ShardId"] == "shardId-000000000000"
    assert mock_kinesis.put_record.call_count == 2
    assert mock_sleep.call_count == 1


@patch("src.ingestion.market_feed.time.sleep")
@patch("src.ingestion.market_feed.kinesis")
def test_publish_to_kinesis_fails_after_max_retries(
    mock_kinesis,
    mock_sleep
):
    mock_kinesis.put_record.side_effect = ClientError(
        {
            "Error": {
                "Code": "ProvisionedThroughputExceededException",
                "Message": "Temporary throttling"
            }
        },
        "PutRecord"
    )

    event = normalize_trade(sample_message())

    try:
        publish_to_kinesis(event)
        assert False, "Expected ClientError was not raised"

    except ClientError:
        pass

    assert mock_kinesis.put_record.call_count == 3
    assert mock_sleep.call_count == 2
