import logging
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

serializer = TypeSerializer()
deserializer = TypeDeserializer()

DEDUPLICATION_TTL_SECONDS = 24 * 60 * 60
CANDLE_TTL_SECONDS = 24 * 60 * 60
ALLOWED_LATENESS_SECONDS = 5 * 60
MAX_CANDLE_RETRIES = 5


def serialize_item(item: dict) -> dict:
    """Serialize a Python dictionary for the low-level DynamoDB client."""
    return {
        key: serializer.serialize(value)
        for key, value in item.items()
    }


def deserialize_item(item: dict) -> dict:
    """Deserialize a DynamoDB item into Python values."""
    return {
        key: deserializer.deserialize(value)
        for key, value in item.items()
    }

def get_recent_candles(
    dynamodb_client,
    table_name: str,
    symbol: str,
    limit: int = 60
) -> list[dict]:
    """Retrieve the most recent minute candles for a market symbol."""

    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("Symbol must be a non-empty string.")

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or limit < 1
        or limit > 1000
    ):
        raise ValueError("Limit must be an integer between 1 and 1000.")

    response = dynamodb_client.query(
        TableName=table_name,
        KeyConditionExpression=(
            "PK = :pk AND begins_with(SK, :window_prefix)"
        ),
        ExpressionAttributeValues=serialize_item({
            ":pk": f"SYMBOL#{symbol.strip().upper()}",
            ":window_prefix": "WINDOW#"
        }),
        ScanIndexForward=False,
        Limit=limit
    )

    return [
        deserialize_item(item)
        for item in response.get("Items", [])
    ]


def get_mature_candles(
    dynamodb_client,
    table_name: str,
    symbol: str,
    now_epoch: int | None = None,
    page_size: int = 100,
    after_candle_start: str | None = None
) -> list[dict]:
    """Retrieve all candles whose allowed-lateness deadline has passed."""

    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("Symbol must be a non-empty string.")

    if (
        isinstance(page_size, bool)
        or not isinstance(page_size, int)
        or page_size < 1
        or page_size > 1000
    ):
        raise ValueError("Page size must be between 1 and 1000.")

    if now_epoch is None:
        now_epoch = int(time.time())

    if (
        isinstance(now_epoch, bool)
        or not isinstance(now_epoch, int)
        or now_epoch < 0
    ):
        raise ValueError("Current epoch must be a non-negative integer.")

    # A candle is mature only when:
    # candle_start + 60 seconds + allowed lateness < now.
    latest_eligible_epoch = (
        (now_epoch - 60 - ALLOWED_LATENESS_SECONDS - 1) // 60
    ) * 60

    latest_eligible_time = datetime.fromtimestamp(
        latest_eligible_epoch,
        tz=timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:00Z")

    if after_candle_start is not None:
        if (
            not isinstance(after_candle_start, str)
            or not after_candle_start.strip()
        ):
            raise ValueError(
                "after_candle_start must be a non-empty timestamp."
            )

        first_window = f"WINDOW#{after_candle_start}"
    else:
        first_window = "WINDOW#0000"

    query_args = {
        "TableName": table_name,
        "KeyConditionExpression": (
            "PK = :pk AND SK BETWEEN :first_window AND :last_window"
        ),
        "ExpressionAttributeValues": serialize_item({
            ":pk": f"SYMBOL#{symbol.strip().upper()}",
            ":first_window": first_window,
            ":last_window": f"WINDOW#{latest_eligible_time}"
        }),
        "ScanIndexForward": True,
        "Limit": page_size
    }

    candles = []

    while True:
        response = dynamodb_client.query(**query_args)

        candles.extend(
            deserialize_item(item)
            for item in response.get("Items", [])
        )

        last_key = response.get("LastEvaluatedKey")

        if not last_key:
            break

        query_args["ExclusiveStartKey"] = last_key

    return candles



def get_candles_before(
    dynamodb_client,
    table_name: str,
    symbol: str,
    before_candle_start: str,
    limit: int = 60
) -> list[dict]:
    """Retrieve the latest candles strictly before a timestamp."""

    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("Symbol must be a non-empty string.")

    if (
        not isinstance(before_candle_start, str)
        or not before_candle_start.strip()
    ):
        raise ValueError("Timestamp must be a non-empty string.")

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or limit < 1
        or limit > 1000
    ):
        raise ValueError("Limit must be between 1 and 1000.")

    try:
        before_time = datetime.fromisoformat(
            before_candle_start.replace("Z", "+00:00")
        )
    except ValueError as error:
        raise ValueError("Invalid candle timestamp.") from error

    if before_time.tzinfo is None:
        raise ValueError("Candle timestamp must include timezone.")

    exclusive_upper_bound = (
        before_time.astimezone(timezone.utc) - timedelta(minutes=1)
    ).strftime("%Y-%m-%dT%H:%M:00Z")

    response = dynamodb_client.query(
        TableName=table_name,
        KeyConditionExpression=(
            "PK = :pk AND SK BETWEEN :first_window AND :last_window"
        ),
        ExpressionAttributeValues=serialize_item({
            ":pk": f"SYMBOL#{symbol.strip().upper()}",
            ":first_window": "WINDOW#0000",
            ":last_window": f"WINDOW#{exclusive_upper_bound}"
        }),
        ScanIndexForward=False,
        Limit=limit
    )

    return [
        deserialize_item(item)
        for item in response.get("Items", [])
    ]

def parse_trade_time(trade_time: str) -> datetime:
    """Parse a timezone-aware trade timestamp and normalize it to UTC."""

    if not isinstance(trade_time, str) or not trade_time.strip():
        raise ValueError("Trade timestamp must be a non-empty string.")

    try:
        parsed = datetime.fromisoformat(
            trade_time.replace("Z", "+00:00")
        )
    except ValueError as error:
        raise ValueError("Invalid trade timestamp.") from error

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(
            "Trade timestamp must include timezone information."
        )

    return parsed.astimezone(timezone.utc)


def trade_order_key(trade_time: datetime, trade_id: str) -> tuple:
    """Order trades by event time, then numeric Binance trade ID."""
    try:
        return trade_time, 0, int(trade_id)
    except ValueError:
        return trade_time, 1, trade_id

def format_utc_timestamp(value: datetime) -> str:
    """Format a UTC timestamp consistently for candle storage."""
    return value.astimezone(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )


def get_minute_bucket(trade_time: str) -> str:
    """Convert a trade timestamp into a UTC minute bucket."""

    utc_time = parse_trade_time(trade_time)

    return utc_time.strftime("%Y-%m-%dT%H:%M:00Z")


def _make_trade_item(
    symbol: str,
    trade_id: str,
    trade_time: str,
    price: Decimal,
    quantity: Decimal,
    ttl: int
) -> dict:
    """Build the idempotency marker for an individual trade."""

    return {
        "PK": f"SYMBOL#{symbol}",
        "SK": f"TRADE#{trade_id}",
        "ttl": ttl,
        "trade_time": trade_time,
        "price": price,
        "quantity": quantity
    }


def _is_duplicate_cancellation(error: ClientError) -> bool:
    """Identify a failed conditional write on the trade marker."""

    reasons = error.response.get("CancellationReasons", [])

    return (
        bool(reasons)
        and reasons[0].get("Code") == "ConditionalCheckFailed"
    )


def _is_candle_version_conflict(error: ClientError) -> bool:
    """Identify a failed conditional write on the candle item."""

    reasons = error.response.get("CancellationReasons", [])

    return (
        len(reasons) > 1
        and reasons[1].get("Code") == "ConditionalCheckFailed"
    )


def _build_candle(
    symbol: str,
    minute_bucket: str,
    trade_time: datetime,
    trade_id: str,
    price: Decimal,
    quantity: Decimal,
    now_epoch: int,
    existing: dict | None
) -> dict:
    """Calculate an event-time ordered candle."""

    timestamp = format_utc_timestamp(trade_time)
    quote_quantity = price * quantity

    if existing is None:
        return {
            "PK": f"SYMBOL#{symbol}",
            "SK": f"WINDOW#{minute_bucket}",
            "ttl": now_epoch + CANDLE_TTL_SECONDS,
            "candle_start": minute_bucket,
            "open_time": timestamp,
            "open_trade_id": trade_id,
            "open_price": price,
            "high": price,
            "low": price,
            "close_time": timestamp,
            "close_trade_id": trade_id,
            "close_price": price,
            "base_volume": quantity,
            "quote_volume": quote_quantity,
            "trade_count": 1,
            "version": 1
        }

    candle = dict(existing)

    open_time = parse_trade_time(candle["open_time"])
    close_time = parse_trade_time(candle["close_time"])

    if trade_order_key(trade_time, trade_id) < trade_order_key(
        open_time,
        candle["open_trade_id"]
    ):
        candle["open_time"] = timestamp
        candle["open_trade_id"] = trade_id
        candle["open_price"] = price

    if trade_order_key(trade_time, trade_id) > trade_order_key(
        close_time,
        candle["close_trade_id"]
    ):
        candle["close_time"] = timestamp
        candle["close_trade_id"] = trade_id
        candle["close_price"] = price

    candle["high"] = max(candle["high"], price)
    candle["low"] = min(candle["low"], price)
    candle["base_volume"] += quantity
    candle["quote_volume"] += quote_quantity
    candle["trade_count"] += 1
    candle["ttl"] = now_epoch + CANDLE_TTL_SECONDS
    candle["version"] += 1

    return candle


def record_trade(
    dynamodb_client,
    table_name: str,
    market_event: dict,
    now_epoch: int | None = None
) -> dict:
    """
    Record a trade and update its event-time ordered minute candle.

    A conditional Put prevents duplicate trades.
    A version condition prevents concurrent candle updates from
    overwriting one another.

    Trades arriving after the five-minute allowed lateness deadline
    are deduplicated but do not modify the candle.
    """

    symbol = market_event["symbol"]
    trade_id = market_event["trade_id"]

    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("Symbol must be a non-empty string.")

    symbol = symbol.strip().upper()

    if not isinstance(trade_id, str) or not trade_id.strip():
        raise ValueError("Trade ID must be a non-empty string.")

    trade_id = trade_id.strip()

    price = Decimal(str(market_event["price"]))
    quantity = Decimal(str(market_event["quantity"]))

    if not price.is_finite() or price <= 0:
        raise ValueError("Price must be a positive finite number.")

    if not quantity.is_finite() or quantity <= 0:
        raise ValueError("Quantity must be a positive finite number.")

    trade_time = parse_trade_time(market_event["trade_time"])
    minute_bucket = get_minute_bucket(market_event["trade_time"])

    if now_epoch is None:
        now_epoch = int(time.time())

    minute_end = (
        trade_time.replace(second=0, microsecond=0)
        + timedelta(minutes=1)
    )

    deadline_epoch = int(
        (minute_end + timedelta(
            seconds=ALLOWED_LATENESS_SECONDS
        )).timestamp()
    )

    deduplication_ttl = now_epoch + DEDUPLICATION_TTL_SECONDS

    trade_item = _make_trade_item(
        symbol=symbol,
        trade_id=trade_id,
        trade_time=format_utc_timestamp(trade_time),
        price=price,
        quantity=quantity,
        ttl=deduplication_ttl
    )

    trade_put = {
        "Put": {
            "TableName": table_name,
            "Item": serialize_item(trade_item),
            "ConditionExpression": (
                "attribute_not_exists(PK) "
                "AND attribute_not_exists(SK)"
            )
        }
    }

    # Late trades are deduplicated but cannot alter candle aggregates.
    if now_epoch > deadline_epoch:
        try:
            dynamodb_client.transact_write_items(
                TransactItems=[trade_put]
            )

            logger.info(
                "Late trade excluded from candle | symbol=%s | "
                "trade_id=%s | bucket=%s",
                symbol,
                trade_id,
                minute_bucket
            )

            return {
                "status": "late",
                "symbol": symbol,
                "trade_id": trade_id,
                "minute_bucket": minute_bucket
            }

        except ClientError as error:
            if (
                error.response.get("Error", {}).get("Code")
                == "TransactionCanceledException"
                and _is_duplicate_cancellation(error)
            ):
                return {
                    "status": "duplicate",
                    "symbol": symbol,
                    "trade_id": trade_id
                }

            raise

    partition_key = f"SYMBOL#{symbol}"
    window_key = f"WINDOW#{minute_bucket}"

    for attempt in range(MAX_CANDLE_RETRIES):
        response = dynamodb_client.get_item(
            TableName=table_name,
            Key=serialize_item({
                "PK": partition_key,
                "SK": window_key
            }),
            ConsistentRead=True
        )

        existing_raw = response.get("Item")
        existing = (
            deserialize_item(existing_raw)
            if existing_raw
            else None
        )

        candle = _build_candle(
            symbol=symbol,
            minute_bucket=minute_bucket,
            trade_time=trade_time,
            trade_id=trade_id,
            price=price,
            quantity=quantity,
            now_epoch=now_epoch,
            existing=existing
        )

        candle_put = {
            "Put": {
                "TableName": table_name,
                "Item": serialize_item(candle)
            }
        }

        if existing is None:
            candle_put["Put"]["ConditionExpression"] = (
                "attribute_not_exists(PK) "
                "AND attribute_not_exists(SK)"
            )
        else:
            candle_put["Put"]["ConditionExpression"] = (
                "#version = :expected_version"
            )
            candle_put["Put"]["ExpressionAttributeNames"] = {
                "#version": "version"
            }
            candle_put["Put"]["ExpressionAttributeValues"] = (
                serialize_item({
                    ":expected_version": existing["version"]
                })
            )

        try:
            dynamodb_client.transact_write_items(
                TransactItems=[
                    trade_put,
                    candle_put
                ]
            )

            logger.info(
                "Candle updated | symbol=%s | bucket=%s | "
                "trade_id=%s | version=%s",
                symbol,
                minute_bucket,
                trade_id,
                candle["version"]
            )

            return {
                "status": "processed",
                "symbol": symbol,
                "trade_id": trade_id,
                "minute_bucket": minute_bucket,
                "candle_version": candle["version"]
            }

        except ClientError as error:
            error_code = error.response.get(
                "Error", {}
            ).get("Code")

            if error_code == "TransactionCanceledException":
                if _is_duplicate_cancellation(error):
                    return {
                        "status": "duplicate",
                        "symbol": symbol,
                        "trade_id": trade_id
                    }

                if _is_candle_version_conflict(error):
                    logger.warning(
                        "Candle concurrency conflict; retrying | "
                        "symbol=%s | bucket=%s | attempt=%s",
                        symbol,
                        minute_bucket,
                        attempt + 1
                    )
                    continue

            raise

    raise RuntimeError(
        "Unable to update candle after maximum concurrency retries."
    )
