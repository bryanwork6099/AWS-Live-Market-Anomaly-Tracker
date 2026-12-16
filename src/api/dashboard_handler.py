import json
import logging
import os
import re
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError


logger = logging.getLogger()
logger.setLevel(logging.INFO)

TABLE_NAME = os.environ.get(
    "DYNAMODB_TABLE_NAME",
    "live-market-anomaly-state",
)

MARKET_SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")

DEFAULT_CANDLE_LIMIT = 60
MAX_CANDLE_LIMIT = 240
ANOMALY_LIMIT_PER_SYMBOL = 50

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)


class APIError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def json_default(value):
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        return float(value)

    raise TypeError(
        f"Object of type {type(value).__name__} is not JSON serializable"
    )


def response(status_code: int, body: dict) -> dict:
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
        "body": json.dumps(
            body,
            default=json_default,
            separators=(",", ":"),
        ),
        "isBase64Encoded": False,
    }


def parse_limit(value, default, maximum):
    if value is None:
        return default

    try:
        limit = int(value)
    except (TypeError, ValueError):
        raise APIError(400, "Limit must be an integer.")

    if str(limit) != str(value).strip():
        raise APIError(400, "Limit must be an integer.")

    if limit < 1 or limit > maximum:
        raise APIError(
            400,
            f"Limit must be between 1 and {maximum}.",
        )

    return limit


def validate_symbol(symbol):
    if not isinstance(symbol, str):
        raise APIError(400, "A market symbol is required.")

    normalized = symbol.strip().upper()

    if normalized not in MARKET_SYMBOLS:
        raise APIError(
            400,
            "Unsupported market symbol.",
        )

    return normalized


def query_candles(symbol, limit):
    result = table.query(
        KeyConditionExpression=(
            Key("PK").eq(f"SYMBOL#{symbol}")
            & Key("SK").begins_with("WINDOW#")
        ),
        ScanIndexForward=False,
        Limit=limit,
    )

    items = result.get("Items", [])

    return [
        {
            "symbol": symbol,
            "candle_start": item.get("candle_start"),
            "open_time": item.get("open_time"),
            "close_time": item.get("close_time"),
            "open": item.get("open_price"),
            "high": item.get("high"),
            "low": item.get("low"),
            "close": item.get("close_price"),
            "base_volume": item.get("base_volume"),
            "quote_volume": item.get("quote_volume"),
            "trade_count": item.get("trade_count"),
            "version": item.get("version"),
        }
        for item in items
    ]


def calculate_previous_candle_change(candles):
    if len(candles) < 2:
        return None

    previous_close = candles[1].get("close")
    latest_close = candles[0].get("close")

    if previous_close is None or latest_close is None:
        return None

    previous_close = Decimal(str(previous_close))
    latest_close = Decimal(str(latest_close))

    if previous_close == 0:
        return None

    change = (
        (latest_close - previous_close)
        / previous_close
        * Decimal("100")
    )

    return change


def get_market_summary():
    markets = {}

    for symbol in MARKET_SYMBOLS:
        candles = query_candles(symbol, 2)

        if not candles:
            markets[symbol] = {
                "available": False,
                "latest_candle": None,
                "change_from_previous_candle_percent": None,
            }
            continue

        latest = candles[0]

        markets[symbol] = {
            "available": True,
            "latest_candle": latest,
            "change_from_previous_candle_percent": (
                calculate_previous_candle_change(candles)
            ),
        }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "markets": markets,
    }


def get_market_candles(symbol, limit):
    candles = query_candles(symbol, limit)

    return {
        "symbol": symbol,
        "count": len(candles),
        "candles": list(reversed(candles)),
        "order": "ascending",
    }


def get_recent_anomalies():
    evaluations = []

    for symbol in MARKET_SYMBOLS:
        result = table.query(
            KeyConditionExpression=(
                Key("PK").eq(f"SYMBOL#{symbol}")
                & Key("SK").begins_with("EVALUATION#")
            ),
            ScanIndexForward=False,
            Limit=ANOMALY_LIMIT_PER_SYMBOL,
        )

        for item in result.get("Items", []):
            try:
                anomalies = json.loads(
                    item.get("anomalies_json", "[]")
                )
            except (TypeError, json.JSONDecodeError):
                logger.warning(
                    "Invalid anomalies_json for %s at %s",
                    symbol,
                    item.get("candle_start"),
                )
                anomalies = []

            evaluations.append({
                "symbol": item.get("symbol", symbol),
                "candle_start": item.get("candle_start"),
                "evaluation_status": item.get(
                    "evaluation_status"
                ),
                "anomaly_count": item.get("anomaly_count", 0),
                "anomalies": anomalies,
                "notification_status": item.get(
                    "notification_status"
                ),
            })

    evaluations.sort(
        key=lambda item: item.get("candle_start") or "",
        reverse=True,
    )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(evaluations),
        "evaluations": evaluations,
    }


def get_system_health():
    table.query(
        KeyConditionExpression=(
            Key("PK").eq(f"SYMBOL#{MARKET_SYMBOLS[0]}")
        ),
        Limit=1,
        ProjectionExpression="PK",
    )

    return {
        "status": "available",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "components": {
            "dashboard_api": "available",
            "dynamodb": "available",
            "ingestion": "unknown",
            "evaluation": "unknown",
            "alert_delivery": "unknown",
        },
    }


def route_request(event):
    method = (
        event.get("requestContext", {})
        .get("http", {})
        .get("method", "")
        .upper()
    )

    path = event.get("rawPath", "")
    query_parameters = event.get("queryStringParameters") or {}

    if method != "GET":
        raise APIError(405, "Method not allowed.")

    if path == "/api/market/summary":
        return get_market_summary()

    if path == "/api/anomalies":
        return get_recent_anomalies()

    if path == "/api/system/health":
        return get_system_health()

    candle_match = re.fullmatch(
        r"/api/market/([A-Za-z0-9]+)/candles",
        path,
    )

    if candle_match:
        symbol = validate_symbol(candle_match.group(1))

        limit = parse_limit(
            query_parameters.get("limit"),
            DEFAULT_CANDLE_LIMIT,
            MAX_CANDLE_LIMIT,
        )

        return get_market_candles(symbol, limit)

    raise APIError(404, "Endpoint not found.")


def lambda_handler(event, context):
    try:
        body = route_request(event)
        return response(200, body)

    except APIError as exc:
        return response(
            exc.status_code,
            {
                "error": exc.message,
            },
        )

    except ClientError as exc:
        error_code = exc.response.get(
            "Error", {}
        ).get("Code", "Unknown")

        logger.exception(
            "DynamoDB request failed: %s",
            error_code,
        )

        return response(
            503,
            {
                "error": "The data service is temporarily unavailable.",
            },
        )

    except Exception:
        logger.exception("Unexpected dashboard API error.")

        return response(
            500,
            {
                "error": "An internal server error occurred.",
            },
        )
