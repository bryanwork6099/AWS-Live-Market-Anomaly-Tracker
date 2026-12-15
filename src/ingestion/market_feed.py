import asyncio
import json
import logging
import os
import random
import time
from datetime import datetime, timezone

import boto3
import websockets
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv

load_dotenv()

AWS_REGION = os.getenv("AWS_REGION", "ap-southeast-1")
STREAM_NAME = os.getenv("KINESIS_STREAM_NAME", "").strip()

SYMBOLS = [
    symbol.strip().upper()
    for symbol in os.getenv(
        "MARKET_SYMBOLS",
        "BTCUSDT,ETHUSDT,SOLUSDT"
    ).split(",")
    if symbol.strip()
]

MAX_PUBLISH_ATTEMPTS = 3
MAX_RECONNECT_DELAY = 60

if not STREAM_NAME:
    raise ValueError("KINESIS_STREAM_NAME is required.")

if not SYMBOLS:
    raise ValueError("At least one MARKET_SYMBOLS entry is required.")

STREAMS = "/".join(
    f"{symbol.lower()}@trade"
    for symbol in SYMBOLS
)

WEBSOCKET_URL = (
    "wss://stream.binance.com:9443/stream?streams=" + STREAMS
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger(__name__)

kinesis = boto3.client(
    "kinesis",
    region_name=AWS_REGION
)


def normalize_trade(message: dict) -> dict:
    """Convert a Binance trade into a standardized event."""

    trade = message["data"]

    return {
        "event_type": "market_trade",
        "symbol": trade["s"].upper(),
        "price": str(trade["p"]),
        "quantity": str(trade["q"]),
        "trade_id": str(trade["t"]),
        "trade_time": datetime.fromtimestamp(
            trade["T"] / 1000,
            tz=timezone.utc
        ).isoformat(),
        "exchange_event_time": datetime.fromtimestamp(
            trade["E"] / 1000,
            tz=timezone.utc
        ).isoformat(),
        "ingestion_time": datetime.now(timezone.utc).isoformat(),
        "source": "binance"
    }


def publish_to_kinesis(event: dict) -> dict:
    """Publish one event with bounded retries."""

    for attempt in range(1, MAX_PUBLISH_ATTEMPTS + 1):
        try:
            response = kinesis.put_record(
                StreamName=STREAM_NAME,
                Data=json.dumps(event).encode("utf-8"),
                PartitionKey=event["symbol"]
            )

            logger.info(
                "Published | Symbol: %s | Price: %s | Shard: %s",
                event["symbol"],
                event["price"],
                response["ShardId"]
            )

            return response

        except (ClientError, BotoCoreError) as error:
            if attempt == MAX_PUBLISH_ATTEMPTS:
                logger.exception(
                    "Kinesis publishing failed after %s attempts.",
                    MAX_PUBLISH_ATTEMPTS
                )
                raise

            delay = min(2 ** attempt, 10) + random.uniform(0, 1)

            logger.warning(
                "Kinesis publishing attempt %s failed: %s. "
                "Retrying in %.2f seconds.",
                attempt,
                error,
                delay
            )

            time.sleep(delay)


async def consume_market_feed():
    reconnect_attempt = 0

    while True:
        try:
            logger.info("Connecting to Binance market feed...")
            logger.info("Subscribed symbols: %s", ", ".join(SYMBOLS))
            logger.info("Target Kinesis stream: %s", STREAM_NAME)

            async with websockets.connect(
                WEBSOCKET_URL,
                open_timeout=15,
                ping_interval=20,
                ping_timeout=20
            ) as websocket:

                logger.info("WebSocket connection established.")
                reconnect_attempt = 0

                while True:
                    message = json.loads(await websocket.recv())
                    event = normalize_trade(message)
                    publish_to_kinesis(event)

        except asyncio.CancelledError:
            raise

        except Exception:
            reconnect_attempt += 1

            delay = min(
                2 ** min(reconnect_attempt, 6),
                MAX_RECONNECT_DELAY
            ) + random.uniform(0, 1)

            logger.exception(
                "Market feed disconnected. "
                "Reconnecting in %.2f seconds.",
                delay
            )

            await asyncio.sleep(delay)


if __name__ == "__main__":
    try:
        asyncio.run(consume_market_feed())

    except KeyboardInterrupt:
        logger.info("Market feed stopped by user.")
