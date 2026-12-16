import math
from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta, timezone

def _to_decimal(value, field_name: str) -> Decimal:
    """Convert a value to a finite Decimal."""
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(f"Invalid {field_name}.") from error

    if not result.is_finite():
        raise ValueError(f"{field_name} must be finite.")

    return result


def validate_detector_config(
    price_change_threshold_percent: float = 3.0,
    z_score_threshold: float = 3.0,
    volume_anomaly_multiplier: float = 3.0,
    minimum_history_points: int = 5
) -> dict:
    """Validate and normalize anomaly detector configuration."""

    price_threshold = _to_decimal(
        price_change_threshold_percent,
        "price change threshold"
    )
    z_threshold = _to_decimal(
        z_score_threshold,
        "Z-score threshold"
    )
    volume_multiplier = _to_decimal(
        volume_anomaly_multiplier,
        "volume anomaly multiplier"
    )

    if price_threshold <= 0:
        raise ValueError("Price change threshold must be positive.")

    if z_threshold <= 0:
        raise ValueError("Z-score threshold must be positive.")

    if volume_multiplier <= 1:
        raise ValueError("Volume multiplier must be greater than 1.")

    if (
        isinstance(minimum_history_points, bool)
        or not isinstance(minimum_history_points, int)
        or minimum_history_points < 2
    ):
        raise ValueError("Minimum history points must be an integer >= 2.")

    return {
        "price_change_threshold_percent": price_threshold,
        "z_score_threshold": z_threshold,
        "volume_anomaly_multiplier": volume_multiplier,
        "minimum_history_points": minimum_history_points
    }

def detect_price_movement(
    current_price,
    reference_price,
    threshold_percent: float = 3.0
) -> dict | None:
    """Detect price movement exceeding the configured percentage."""

    current = _to_decimal(current_price, "current price")
    reference = _to_decimal(reference_price, "reference price")
    threshold = _to_decimal(threshold_percent, "price threshold")

    if current <= 0 or reference <= 0:
        raise ValueError("Prices must be positive.")

    if threshold <= 0:
        raise ValueError("Price threshold must be positive.")

    change_percent = (
        (current - reference) / reference
    ) * Decimal("100")

    if abs(change_percent) < threshold:
        return None

    return {
        "anomaly_type": "price_movement",
        "change_percent": change_percent,
        "direction": "up" if change_percent > 0 else "down",
        "current_price": current,
        "reference_price": reference,
        "threshold_percent": threshold
    }

def detect_z_score(
    current_value,
    historical_values,
    threshold: float = 3.0,
    minimum_history_points: int = 5
) -> dict | None:
    """Detect statistical outliers using the population standard deviation."""

    current = float(_to_decimal(current_value, "current value"))
    history = [
        float(_to_decimal(value, "historical value"))
        for value in historical_values
    ]

    limit = float(_to_decimal(threshold, "Z-score threshold"))

    if limit <= 0:
        raise ValueError("Z-score threshold must be positive.")

    if (
        isinstance(minimum_history_points, bool)
        or not isinstance(minimum_history_points, int)
        or minimum_history_points < 2
    ):
        raise ValueError("Minimum history points must be an integer >= 2.")

    if len(history) < minimum_history_points:
        return None

    mean = sum(history) / len(history)

    variance = sum(
        (value - mean) ** 2 for value in history
    ) / len(history)

    standard_deviation = math.sqrt(variance)

    if standard_deviation == 0:
        return None

    z_score = (current - mean) / standard_deviation

    if abs(z_score) < limit:
        return None

    return {
        "anomaly_type": "statistical_outlier",
        "current_value": current,
        "historical_mean": mean,
        "historical_stddev": standard_deviation,
        "z_score": z_score,
        "threshold": limit,
        "direction": "up" if z_score > 0 else "down"
    }

def detect_volume_anomaly(
    current_volume,
    historical_volumes,
    multiplier: float = 3.0,
    minimum_history_points: int = 5
) -> dict | None:
    """Detect volume significantly above its historical average."""

    current = _to_decimal(current_volume, "current volume")

    history = [
        _to_decimal(value, "historical volume")
        for value in historical_volumes
    ]

    threshold = _to_decimal(multiplier, "volume multiplier")

    if current < 0 or any(value < 0 for value in history):
        raise ValueError("Volumes cannot be negative.")

    if threshold <= 1:
        raise ValueError("Volume multiplier must be greater than 1.")

    if (
        isinstance(minimum_history_points, bool)
        or not isinstance(minimum_history_points, int)
        or minimum_history_points < 2
    ):
        raise ValueError("Minimum history points must be an integer >= 2.")

    if len(history) < minimum_history_points:
        return None

    average_volume = sum(history) / Decimal(len(history))

    if average_volume <= 0:
        return None

    volume_ratio = current / average_volume

    if volume_ratio < threshold:
        return None

    return {
        "anomaly_type": "volume_spike",
        "current_volume": current,
        "historical_average_volume": average_volume,
        "volume_ratio": volume_ratio,
        "threshold_multiplier": threshold
    }

def evaluate_candle_anomalies(
    current_candle: dict,
    historical_candles: list[dict],
    config: dict | None = None,
    window_minutes: int = 5
) -> list[dict]:
    """Evaluate a current candle against earlier historical candles."""

    if config is None:
        config = validate_detector_config()

    if (
        isinstance(window_minutes, bool)
        or not isinstance(window_minutes, int)
        or window_minutes < 1
    ):
        raise ValueError("Window minutes must be a positive integer.")

    required_fields = {
        "candle_start",
        "close_price",
        "base_volume"
    }

    if not isinstance(current_candle, dict):
        raise ValueError("Current candle must be a dictionary.")

    if not required_fields.issubset(current_candle):
        raise ValueError("Current candle is missing required fields.")

    if not isinstance(historical_candles, list):
        raise ValueError("Historical candles must be a list.")

    current_time = datetime.fromisoformat(
        current_candle["candle_start"].replace("Z", "+00:00")
    )

    if current_time.tzinfo is None:
        raise ValueError("Current candle timestamp must include timezone.")

    current_time = current_time.astimezone(timezone.utc)

    current_price = current_candle["close_price"]
    current_volume = current_candle["base_volume"]

    anomalies = []

    valid_history = []

    for candle in historical_candles:
        if not isinstance(candle, dict):
            raise ValueError("Historical candle must be a dictionary.")

        if not required_fields.issubset(candle):
            raise ValueError("Historical candle is missing required fields.")

        candle_time = datetime.fromisoformat(
            candle["candle_start"].replace("Z", "+00:00")
        )

        if candle_time.tzinfo is None:
            raise ValueError(
                "Historical candle timestamp must include timezone."
            )

        candle_time = candle_time.astimezone(timezone.utc)

        if candle_time >= current_time:
            continue

        valid_history.append((candle_time, candle))

    valid_history.sort(key=lambda item: item[0])

    historical_prices = [
        candle["close_price"]
        for _, candle in valid_history
    ]

    historical_volumes = [
        candle["base_volume"]
        for _, candle in valid_history
    ]

    target_time = current_time - timedelta(minutes=window_minutes)

    reference_candle = next(
        (
            candle
            for candle_time, candle in reversed(valid_history)
            if candle_time == target_time
        ),
        None
    )

    if reference_candle is not None:
        price_anomaly = detect_price_movement(
            current_price,
            reference_candle["close_price"],
            config["price_change_threshold_percent"]
        )

        if price_anomaly is not None:
            anomalies.append(price_anomaly)

    z_score_anomaly = detect_z_score(
        current_price,
        historical_prices,
        config["z_score_threshold"],
        config["minimum_history_points"]
    )

    if z_score_anomaly is not None:
        anomalies.append(z_score_anomaly)

    volume_anomaly = detect_volume_anomaly(
        current_volume,
        historical_volumes,
        config["volume_anomaly_multiplier"],
        config["minimum_history_points"]
    )

    if volume_anomaly is not None:
        anomalies.append(volume_anomaly)

    return anomalies
