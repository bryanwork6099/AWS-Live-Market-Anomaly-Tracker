# AWS Live Market Anomaly Tracker

A real-time cryptocurrency market data ingestion and processing platform built with Python and Amazon Web Services (AWS).

The system consumes public Binance trade events, streams them through Amazon Kinesis Data Streams, processes them using AWS Lambda, maintains event-time minute candles and trade deduplication state in Amazon DynamoDB, and archives raw market events through Amazon Data Firehose to Amazon S3.

---

## 1. Project Overview

The AWS Live Market Anomaly Tracker demonstrates a cloud-native streaming architecture for processing cryptocurrency market data.

It focuses on reliable ingestion, event processing, state management, data consistency, and historical data archival.

### Supported Trading Pairs

- BTCUSDT
- ETHUSDT
- SOLUSDT

Trading pairs are configurable through environment variables.

### Project Objectives

- Ingest real-time cryptocurrency trade events using Binance public WebSocket streams.
- Publish market events to Amazon Kinesis Data Streams.
- Process streaming records using AWS Lambda.
- Maintain trade deduplication and minute-level candle state in Amazon DynamoDB.
- Handle out-of-order and late-arriving trade events.
- Archive raw market events in Amazon S3.
- Apply secure AWS configurations and least-privilege IAM permissions.
- Provide a foundation for market anomaly detection and monitoring.

---

## 2. System Architecture

### High-Level Architecture

```mermaid
flowchart TD
    A["Binance Public WebSocket"] --> B["Python Market Feed Producer"]
    B --> C["Amazon Kinesis Data Streams"]

    C --> D["AWS Lambda Processor"]
    D --> E["Amazon DynamoDB"]

    C --> F["Amazon Data Firehose"]
    F --> G["Amazon S3 Archive"]

    E --> H["Trade Deduplication and Minute Candles"]

    G -.-> I["Amazon Athena Analytics"]
    D -.-> J["Anomaly Detection Engine"]
    J -.-> K["Amazon SNS Notifications"]
    D -.-> L["Amazon CloudWatch Monitoring"]
```

### Architecture Components

| Component | Technology | Purpose |
|---|---|---|
| Market data source | Binance WebSocket | Provides cryptocurrency trade events |
| Ingestion producer | Python | Receives, normalizes, and publishes events |
| Streaming layer | Amazon Kinesis Data Streams | Handles incoming streaming records |
| Processing layer | AWS Lambda | Validates and processes Kinesis records |
| State management | Amazon DynamoDB | Stores deduplication records and minute candles |
| Data archival | Amazon Data Firehose | Delivers streaming records to S3 |
| Object storage | Amazon S3 | Stores historical market events |
| Access control | AWS IAM | Manages service permissions |
| Logging | Amazon CloudWatch | Provides service logging |
| Analytics | Amazon Athena | Supports historical data analysis |
| Notifications | Amazon SNS | Supports event notifications |

---

## 3. Core Features

### 3.1 Real-Time Market Data Ingestion

The Python ingestion producer connects to Binance public WebSocket trade streams.

Implemented capabilities:

- Multiple trading-pair subscriptions.
- JSON message parsing and normalization.
- Extraction of trade identifiers, prices, quantities, and timestamps.
- UTC timestamp handling.
- Exchange event-time and ingestion-time tracking.
- Publishing records to Amazon Kinesis Data Streams.
- Symbol-based partition keys.
- Retry handling with exponential backoff and jitter.

### 3.2 Streaming Data Processing

Amazon Kinesis Data Streams acts as the central streaming layer.

Incoming market events are distributed to two processing paths:

1. AWS Lambda for application processing.
2. Amazon Data Firehose for historical data archival.

The stream uses on-demand capacity mode.

### 3.3 AWS Lambda Processing

The Lambda processing application implements:

- Kinesis record decoding.
- Event validation.
- Timestamp validation.
- Trade identifier validation.
- Duplicate trade handling.
- Late-arriving trade handling.
- Processing summaries.
- Retryable failure tracking.
- Kinesis partial batch failure responses.

Processing summaries distinguish between successfully processed, duplicate, late, rejected, and retryable records.

### 3.4 DynamoDB Trade Deduplication

Amazon DynamoDB maintains trade processing state using a composite partition and sort key design.

Record patterns:

| Record Pattern | Purpose |
|---|---|
| `TRADE#trade_id` | Trade deduplication records |
| `WINDOW#minute` | Minute-level candle records |

Deduplication and candle records use a 24-hour TTL configuration.

Trade deduplication and candle updates are performed using DynamoDB transactions.

### 3.5 Event-Time Minute Candle Aggregation

The application uses exchange trade timestamps rather than ingestion timestamps to maintain minute candles.

Each candle contains:

- Open price.
- High price.
- Low price.
- Close price.
- Base volume.
- Quote volume.
- Trade count.
- Candle version.
- Expiration timestamp.

Trade ordering uses event timestamps and numeric Binance trade identifiers as a tie-breaker.

This ensures that out-of-order events can update candle values correctly without relying on arrival order.

### 3.6 Late-Arriving Event Handling

The implementation uses a five-minute allowed lateness window.

For a candle ending at 01:18 UTC:

- Events are accepted through 01:23 UTC inclusive.
- Events arriving after the allowed deadline are excluded from candle aggregation.
- Late trades are still deduplicated.
- Raw events remain eligible for archival through the Firehose delivery path.
- Late events do not revise previously finalized candle values.

### 3.7 Concurrent DynamoDB Updates

The candle update implementation uses optimistic concurrency control.

Implemented safeguards:

- Consistent reads.
- Candle version tracking.
- Conditional writes.
- Transaction cancellation handling.
- Retry handling for version conflicts.
- Maximum of five concurrency attempts.

This helps prevent concurrent processing operations from silently overwriting newer candle state.

### 3.8 Historical Data Archival

Amazon Data Firehose delivers incoming Kinesis records to Amazon S3.

Configuration includes:

- GZIP compression.
- Newline-delimited JSON records.
- Five-megabyte buffering.
- 300-second buffering interval.
- Date-based S3 partitioning.
- Dedicated error-output prefix.
- CloudWatch delivery logging.

S3 security configuration includes:

- All four S3 Block Public Access settings enabled.
- Bucket-owner-enforced object ownership.
- Server-side encryption using AES-256.
- Lifecycle configuration for historical data.

---

## 4. Security Implementation

Security is incorporated into the infrastructure and application configuration.

### IAM Security

- Dedicated service roles for Lambda and Firehose.
- Service-specific trust policies.
- Resource-scoped permissions where applicable.
- Separate permissions for Kinesis access, DynamoDB state management, and S3 archival.
- IAM policies validated using AWS IAM Access Analyzer.

### S3 Security

- Public access blocked.
- Bucket-owner-enforced ownership.
- Default server-side encryption.
- Lifecycle management for stored market data.

### Application Security

- Environment-based configuration.
- No hardcoded AWS credentials.
- Local environment files excluded from Git.
- Secret scanning using Gitleaks.
- Dependency version pinning.
- Automated application testing.

---

## 5. Testing and Validation

The application has undergone automated testing and selected AWS integration checks.

### Automated Test Results

| Test Suite | Tests Passed |
|---|---:|
| Market feed ingestion | 4 |
| Lambda processing | 26 |
| DynamoDB state management | 20 |
| **Total** | **50** |

### Additional Validation

| Validation | Result |
|---|---|
| Python compilation | Passed |
| Dependency consistency (`pip check`) | Passed |
| Gitleaks targeted scans | No leaks found |
| IAM policy validation | Passed |
| S3 security configuration | Verified |
| Kinesis stream read-back | 628 records retrieved |
| Firehose delivery to S3 | Verified |
| Archived GZIP object decompression | Verified |
| Archived JSON record validation | Passed |

**Testing scope:** Automated tests primarily use mocked AWS service clients. AWS integration checks independently validate selected infrastructure and archival operations.

---

## 6. Repository Structure

```text
AWS-Live-Market-Anomaly-Tracker/
│
├── .env.example
├── .gitignore
├── requirements.txt
├── README.md
│
├── infra/
│   ├── firehose-delivery-config.json
│   ├── s3-lifecycle-policy.json
│   │
│   └── iam/
│       ├── dynamodb-state-policy.json
│       ├── firehose-access-policy.json
│       ├── firehose-trust-policy.json
│       ├── kinesis-read-policy.json
│       ├── lambda-s3-write-policy.json
│       └── lambda-trust-policy.json
│
├── src/
│   ├── ingestion/
│   │   └── market_feed.py
│   │
│   └── processing/
│       ├── __init__.py
│       ├── dynamodb_store.py
│       └── lambda_function.py
│
├── tests/
│   ├── test_dynamodb_store.py
│   ├── test_lambda_function.py
│   └── test_market_feed.py
│
├── docs/
│
└── data/
```

---

## 7. Technology Stack

| Technology | Usage |
|---|---|
| Python | Application development |
| Boto3 | AWS SDK integration |
| WebSockets | Real-time market data ingestion |
| Binance WebSocket API | Cryptocurrency trade data |
| Amazon Kinesis Data Streams | Real-time streaming |
| AWS Lambda | Event processing |
| Amazon DynamoDB | Deduplication and candle state |
| Amazon Data Firehose | Data delivery |
| Amazon S3 | Historical data archival |
| AWS IAM | Access control |
| Amazon CloudWatch | Service logging |
| Pytest | Automated testing |
| Gitleaks | Secret detection |
| PowerShell | Local development and AWS administration |

---

## 8. Configuration

The project uses environment variables for application configuration.

Copy `.env.example` to `.env` and configure the required values.

Example:

```dotenv
AWS_REGION=ap-southeast-1

KINESIS_STREAM_NAME=live-market-anomaly-stream
DYNAMODB_TABLE_NAME=live-market-anomaly-state

S3_BUCKET_NAME=
SNS_TOPIC_ARN=

MARKET_SYMBOLS=BTCUSDT,ETHUSDT,SOLUSDT

PRICE_CHANGE_THRESHOLD_PERCENT=3.0
ANOMALY_WINDOW_MINUTES=5
Z_SCORE_THRESHOLD=3.0
VOLUME_ANOMALY_MULTIPLIER=3.0
```

The anomaly-related variables provide configuration values for detection capabilities.

Never commit `.env` files or AWS credentials to Git.

---

## 9. Local Development

### Prerequisites

- Python 3.12 or compatible runtime.
- AWS CLI.
- Configured AWS credentials with appropriate permissions.
- Access to the required AWS resources.
- Git.

### Create a Virtual Environment

```powershell
python -m venv .venv

.\.venv\Scripts\Activate.ps1
```

### Install Dependencies

```powershell
python -m pip install -r requirements.txt
```

### Configure Environment Variables

```powershell
Copy-Item .env.example .env
```

Update `.env` with the appropriate configuration.

### Run Automated Tests

```powershell
python -m pytest -v
```

### Validate Dependencies

```powershell
python -m pip check
```

### Compile Application Code

```powershell
python -m compileall -q src tests
```

---

## 10. AWS Infrastructure

The project uses AWS resources deployed in the Singapore region (`ap-southeast-1`).

Infrastructure components include:

- Amazon Kinesis Data Streams.
- Amazon DynamoDB.
- Amazon Data Firehose.
- Amazon S3.
- Dedicated IAM service roles and policies.
- CloudWatch logging for Firehose.

The Lambda application processor is implemented as Python code and has been tested locally. Its deployment and integration with the Kinesis event source are separate infrastructure operations.

The repository contains service configuration and IAM policy JSON files for the relevant AWS components.

---

## 11. Cost Considerations

The architecture uses managed AWS services with usage-based pricing.

Potential cost contributors include:

- Kinesis Data Streams ingestion and stream capacity.
- DynamoDB read and write requests.
- Data Firehose ingestion and delivery.
- S3 storage and requests.
- Lambda execution.
- CloudWatch log ingestion and retention.
- Athena query processing.

Cost optimization considerations:

- Monitor Kinesis throughput and capacity.
- Avoid unnecessary Lambda invocations.
- Use appropriate Firehose buffering.
- Apply S3 lifecycle policies.
- Set CloudWatch log retention.
- Monitor DynamoDB request consumption.
- Review AWS billing regularly.

Actual costs depend on traffic volume, data retention, and service usage.

---

## 12. Future Technical Enhancements

Potential extensions include:

- Price movement anomaly detection.
- Statistical Z-score detection.
- Abnormal trading-volume detection.
- Configurable alert severity levels.
- Duplicate alert suppression.
- Amazon SNS notifications.
- Historical market analytics using Athena.
- CloudWatch dashboards and custom alarms.
- Automated infrastructure deployment.
- Extended integration and resilience testing.
- Cost monitoring and resource lifecycle automation.

---

## 13. Disclaimer

This project is developed for educational, engineering, and portfolio demonstration purposes.

It monitors cryptocurrency market data and is not designed to execute trades, provide investment recommendations, or guarantee the detection of market anomalies.

The Binance public WebSocket feed is used as the market data source. Availability and completeness of external market data are subject to the provider's service conditions.

---

## Author

**Bryan**

GitHub: [@bryanwork6099](https://github.com/bryanwork6099)

Repository: [AWS Live Market Anomaly Tracker](https://github.com/bryanwork6099/AWS-Live-Market-Anomaly-Tracker)
