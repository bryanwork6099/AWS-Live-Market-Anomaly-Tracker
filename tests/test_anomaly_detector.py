import pytest
from decimal import Decimal
from src.processing.anomaly_detector import evaluate_candle_anomalies

from src.processing.anomaly_detector import (
    validate_detector_config,
    detect_price_movement,
    detect_z_score,
    detect_volume_anomaly,
)


def test_default_configuration():
    config = validate_detector_config()

    assert config["price_change_threshold_percent"] == Decimal("3.0")
    assert config["z_score_threshold"] == Decimal("3.0")
    assert config["volume_anomaly_multiplier"] == Decimal("3.0")
    assert config["minimum_history_points"] == 5


@pytest.mark.parametrize(
    "kwargs",
    [
        {"price_change_threshold_percent": 0},
        {"z_score_threshold": 0},
        {"volume_anomaly_multiplier": 1},
        {"minimum_history_points": 1},
    ],
)
def test_invalid_configuration(kwargs):
    with pytest.raises(ValueError):
        validate_detector_config(**kwargs)


def test_price_increase_detected():
    result = detect_price_movement("52000", "50000")

    assert result["direction"] == "up"
    assert result["change_percent"] == Decimal("4.00")


def test_price_decrease_detected():
    result = detect_price_movement("48000", "50000")

    assert result["direction"] == "down"
    assert result["change_percent"] == Decimal("-4.00")


def test_normal_price_movement_ignored():
    assert detect_price_movement("51000", "50000") is None


def test_price_threshold_boundary_detected():
    assert detect_price_movement("51500", "50000") is not None


@pytest.mark.parametrize(
    "current,reference",
    [
        ("0", "50000"),
        ("50000", "0"),
        ("-1", "50000"),
    ],
)
def test_invalid_prices_rejected(current, reference):
    with pytest.raises(ValueError):
        detect_price_movement(current, reference)


def test_z_score_outlier_detected():
    history = [100, 101, 99, 100, 100, 101, 99, 100]

    result = detect_z_score(120, history)

    assert result["anomaly_type"] == "statistical_outlier"
    assert result["z_score"] > 3


def test_normal_z_score_ignored():
    history = [100, 101, 99, 100, 100, 101, 99, 100]

    assert detect_z_score(101, history) is None


def test_z_score_insufficient_history():
    assert detect_z_score(120, [100, 101, 99]) is None


def test_z_score_zero_variance_ignored():
    assert detect_z_score(120, [100, 100, 100, 100, 100]) is None


def test_z_score_invalid_history_rejected():
    with pytest.raises(ValueError):
        detect_z_score(120, [100, 101, "invalid", 100, 100])


def test_volume_spike_detected():
    result = detect_volume_anomaly(
        500,
        [100, 110, 90, 100, 100, 105]
    )

    assert result["anomaly_type"] == "volume_spike"
    assert result["volume_ratio"] >= 3


def test_normal_volume_ignored():
    assert detect_volume_anomaly(
        150,
        [100, 110, 90, 100, 100, 105]
    ) is None


def test_volume_insufficient_history():
    assert detect_volume_anomaly(500, [100, 110, 90]) is None


def test_zero_average_volume_ignored():
    assert detect_volume_anomaly(
        500,
        [0, 0, 0, 0, 0]
    ) is None


def test_negative_volume_rejected():
    with pytest.raises(ValueError):
        detect_volume_anomaly(500, [100, 100, -10, 100, 100])


def test_invalid_volume_multiplier_rejected():
    with pytest.raises(ValueError):
        detect_volume_anomaly(
            500,
            [100, 100, 100, 100, 100],
            multiplier=1
        )

def make_candle(minute, price, volume):
    return {
        "candle_start": f"2026-12-15T10:{minute:02d}:00Z",
        "close_price": Decimal(str(price)),
        "base_volume": Decimal(str(volume)),
    }


def test_evaluate_candle_detects_all_three_anomalies():
    history = [
        make_candle(0, 100, 100),
        make_candle(1, 101, 110),
        make_candle(2, 99, 90),
        make_candle(3, 100, 100),
        make_candle(4, 100, 100),
        make_candle(5, 101, 105),
        make_candle(6, 99, 95),
        make_candle(7, 100, 100),
    ]

    current = make_candle(8, 120, 500)

    result = evaluate_candle_anomalies(current, history)

    anomaly_types = {item["anomaly_type"] for item in result}

    assert anomaly_types == {
        "price_movement",
        "statistical_outlier",
        "volume_spike",
    }


def test_evaluate_candle_ignores_normal_market_conditions():
    history = [
        make_candle(0, 100, 100),
        make_candle(1, 101, 110),
        make_candle(2, 99, 90),
        make_candle(3, 100, 100),
        make_candle(4, 100, 100),
        make_candle(5, 101, 105),
        make_candle(6, 99, 95),
        make_candle(7, 100, 100),
    ]

    current = make_candle(8, 101, 105)

    assert evaluate_candle_anomalies(current, history) == []


def test_evaluate_candle_excludes_current_and_future_history():
    history = [
        make_candle(0, 100, 100),
        make_candle(1, 101, 110),
        make_candle(2, 99, 90),
        make_candle(3, 100, 100),
        make_candle(4, 100, 100),
        make_candle(5, 101, 105),
        make_candle(6, 99, 95),
        make_candle(7, 100, 100),
        make_candle(8, 1000, 10000),
        make_candle(9, 2000, 20000),
    ]

    current = make_candle(8, 101, 105)

    assert evaluate_candle_anomalies(current, history) == []


def test_evaluate_candle_without_exact_five_minute_reference():
    history = [
        make_candle(0, 100, 100),
        make_candle(1, 101, 110),
        make_candle(2, 99, 90),
        make_candle(4, 100, 100),
        make_candle(5, 100, 100),
        make_candle(6, 101, 105),
        make_candle(7, 99, 95),
    ]

    current = make_candle(8, 120, 500)

    result = evaluate_candle_anomalies(current, history)

    anomaly_types = {item["anomaly_type"] for item in result}

    assert "price_movement" not in anomaly_types
    assert "statistical_outlier" in anomaly_types
    assert "volume_spike" in anomaly_types


def test_evaluate_candle_rejects_missing_fields():
    with pytest.raises(ValueError):
        evaluate_candle_anomalies(
            {"close_price": Decimal("100")},
            []
        )
