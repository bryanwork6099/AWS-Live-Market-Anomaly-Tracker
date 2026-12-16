import json
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from src.api import dashboard_handler as handler


@pytest.fixture
def mock_table(monkeypatch):
    table = MagicMock()
    monkeypatch.setattr(handler, "table", table)
    return table


def make_candle(
    symbol="BTCUSDT",
    close="50100",
    candle_start="2026-12-15T01:17:00Z",
):
    return {
        "PK": f"SYMBOL#{symbol}",
        "SK": f"WINDOW#{candle_start}",
        "candle_start": candle_start,
        "open_time": candle_start,
        "close_time": candle_start,
        "open_price": Decimal("50000"),
        "high": Decimal("50200"),
        "low": Decimal("49900"),
        "close_price": Decimal(close),
        "base_volume": Decimal("1.5"),
        "quote_volume": Decimal("75150"),
        "trade_count": 25,
        "version": 10,
    }


def make_event(path, method="GET", query=None):
    return {
        "rawPath": path,
        "queryStringParameters": query or {},
        "requestContext": {
            "http": {
                "method": method,
            },
        },
    }


def test_market_summary_returns_latest_candles(
    mock_table,
):
    latest = make_candle(close="50100")
    previous = make_candle(
        close="50000",
        candle_start="2026-12-15T01:16:00Z",
    )

    mock_table.query.side_effect = [
        {"Items": [latest, previous]},
        {"Items": []},
        {"Items": []},
    ]

    result = handler.lambda_handler(
        make_event("/api/market/summary"),
        None,
    )

    assert result["statusCode"] == 200

    body = json.loads(result["body"])

    assert body["markets"]["BTCUSDT"]["available"] is True
    assert body["markets"]["BTCUSDT"]["latest_candle"]["close"] == 50100
    assert (
        body["markets"]["BTCUSDT"]
        ["change_from_previous_candle_percent"]
        == 0.2
    )

    assert body["markets"]["ETHUSDT"]["available"] is False
    assert body["markets"]["SOLUSDT"]["available"] is False

    assert mock_table.query.call_count == 3


def test_market_summary_handles_zero_previous_close(
    mock_table,
):
    latest = make_candle(close="50100")
    previous = make_candle(
        close="0",
        candle_start="2026-12-15T01:16:00Z",
    )

    mock_table.query.side_effect = [
        {"Items": [latest, previous]},
        {"Items": []},
        {"Items": []},
    ]

    result = handler.lambda_handler(
        make_event("/api/market/summary"),
        None,
    )

    body = json.loads(result["body"])

    assert result["statusCode"] == 200
    assert (
        body["markets"]["BTCUSDT"]
        ["change_from_previous_candle_percent"]
        is None
    )


def test_market_candles_returns_ascending_order(
    mock_table,
):
    newest = make_candle(
        close="50100",
        candle_start="2026-12-15T01:17:00Z",
    )
    oldest = make_candle(
        close="50000",
        candle_start="2026-12-15T01:16:00Z",
    )

    mock_table.query.return_value = {
        "Items": [newest, oldest],
    }

    result = handler.lambda_handler(
        make_event(
            "/api/market/BTCUSDT/candles",
            query={"limit": "2"},
        ),
        None,
    )

    body = json.loads(result["body"])

    assert result["statusCode"] == 200
    assert body["symbol"] == "BTCUSDT"
    assert body["count"] == 2
    assert body["order"] == "ascending"

    assert (
        body["candles"][0]["candle_start"]
        == "2026-12-15T01:16:00Z"
    )

    assert (
        body["candles"][1]["candle_start"]
        == "2026-12-15T01:17:00Z"
    )

    assert mock_table.query.call_args.kwargs["Limit"] == 2


def test_market_candles_normalizes_symbol(
    mock_table,
):
    mock_table.query.return_value = {"Items": []}

    result = handler.lambda_handler(
        make_event("/api/market/btcusdt/candles"),
        None,
    )

    body = json.loads(result["body"])

    assert result["statusCode"] == 200
    assert body["symbol"] == "BTCUSDT"


@pytest.mark.parametrize(
    "symbol",
    [
        "DOGEUSDT",
        "BTC",
    ],
)
def test_market_candles_rejects_unsupported_symbols(
    mock_table,
    symbol,
):
    result = handler.lambda_handler(
        make_event(f"/api/market/{symbol}/candles"),
        None,
    )

    assert result["statusCode"] == 400
    assert mock_table.query.call_count == 0


@pytest.mark.parametrize(
    "path",
    [
        "/api/market//candles",
        "/api/market/BTCUSDT;DELETE/candles",
    ],
)
def test_market_candles_rejects_malformed_routes(
    mock_table,
    path,
):
    result = handler.lambda_handler(
        make_event(path),
        None,
    )

    assert result["statusCode"] == 404
    assert mock_table.query.call_count == 0
    
@pytest.mark.parametrize(
    "limit",
    [
        "0",
        "-1",
        "241",
        "abc",
        "1.5",
    ],
)
def test_market_candles_rejects_invalid_limits(
    mock_table,
    limit,
):
    result = handler.lambda_handler(
        make_event(
            "/api/market/BTCUSDT/candles",
            query={"limit": limit},
        ),
        None,
    )

    assert result["statusCode"] == 400
    assert mock_table.query.call_count == 0


def test_anomalies_returns_evaluation_records(
    mock_table,
):
    evaluation = {
        "symbol": "BTCUSDT",
        "candle_start": "2026-12-15T01:17:00Z",
        "evaluation_status": "EVALUATED",
        "anomaly_count": Decimal("1"),
        "anomalies_json": json.dumps([
            {
                "type": "price_movement",
                "change_percent": 3.5,
                "direction": "up",
            }
        ]),
        "notification_status": "PENDING",
    }

    mock_table.query.side_effect = [
        {"Items": [evaluation]},
        {"Items": []},
        {"Items": []},
    ]

    result = handler.lambda_handler(
        make_event("/api/anomalies"),
        None,
    )

    body = json.loads(result["body"])

    assert result["statusCode"] == 200
    assert body["count"] == 1

    item = body["evaluations"][0]

    assert item["symbol"] == "BTCUSDT"
    assert item["evaluation_status"] == "EVALUATED"
    assert item["notification_status"] == "PENDING"
    assert item["anomalies"][0]["type"] == "price_movement"


def test_anomalies_handles_invalid_json(
    mock_table,
):
    evaluation = {
        "symbol": "BTCUSDT",
        "candle_start": "2026-12-15T01:17:00Z",
        "anomaly_count": Decimal("1"),
        "anomalies_json": "{invalid",
        "notification_status": "PENDING",
    }

    mock_table.query.side_effect = [
        {"Items": [evaluation]},
        {"Items": []},
        {"Items": []},
    ]

    result = handler.lambda_handler(
        make_event("/api/anomalies"),
        None,
    )

    body = json.loads(result["body"])

    assert result["statusCode"] == 200
    assert body["evaluations"][0]["anomalies"] == []


def test_anomalies_merges_and_sorts_symbols(
    mock_table,
):
    btc = {
        "symbol": "BTCUSDT",
        "candle_start": "2026-12-15T01:16:00Z",
        "anomalies_json": "[]",
    }

    eth = {
        "symbol": "ETHUSDT",
        "candle_start": "2026-12-15T01:18:00Z",
        "anomalies_json": "[]",
    }

    mock_table.query.side_effect = [
        {"Items": [btc]},
        {"Items": [eth]},
        {"Items": []},
    ]

    result = handler.lambda_handler(
        make_event("/api/anomalies"),
        None,
    )

    body = json.loads(result["body"])

    assert result["statusCode"] == 200
    assert body["evaluations"][0]["symbol"] == "ETHUSDT"
    assert body["evaluations"][1]["symbol"] == "BTCUSDT"


def test_system_health_checks_dynamodb(
    mock_table,
):
    mock_table.query.return_value = {"Items": []}

    result = handler.lambda_handler(
        make_event("/api/system/health"),
        None,
    )

    body = json.loads(result["body"])

    assert result["statusCode"] == 200
    assert body["status"] == "available"
    assert body["components"]["dashboard_api"] == "available"
    assert body["components"]["dynamodb"] == "available"
    assert body["components"]["ingestion"] == "unknown"
    assert body["components"]["evaluation"] == "unknown"
    assert body["components"]["alert_delivery"] == "unknown"

    mock_table.query.assert_called_once()


def test_dynamodb_error_returns_service_unavailable(
    mock_table,
):
    mock_table.query.side_effect = ClientError(
        {
            "Error": {
                "Code": "AccessDeniedException",
                "Message": "Access denied",
            }
        },
        "Query",
    )

    result = handler.lambda_handler(
        make_event("/api/system/health"),
        None,
    )

    body = json.loads(result["body"])

    assert result["statusCode"] == 503
    assert "AccessDeniedException" not in result["body"]
    assert "Access denied" not in result["body"]
    assert "error" in body


def test_unknown_endpoint_returns_404(
    mock_table,
):
    result = handler.lambda_handler(
        make_event("/api/unknown"),
        None,
    )

    assert result["statusCode"] == 404
    assert mock_table.query.call_count == 0


def test_non_get_method_returns_405(
    mock_table,
):
    result = handler.lambda_handler(
        make_event(
            "/api/market/summary",
            method="POST",
        ),
        None,
    )

    assert result["statusCode"] == 405
    assert mock_table.query.call_count == 0


def test_response_contains_security_headers():
    result = handler.response(
        200,
        {"status": "ok"},
    )

    assert result["headers"]["Cache-Control"] == "no-store"
    assert (
        result["headers"]["X-Content-Type-Options"]
        == "nosniff"
    )
    assert (
        result["headers"]["Referrer-Policy"]
        == "no-referrer"
    )
