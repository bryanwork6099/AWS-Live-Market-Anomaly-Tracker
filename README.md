# AWS Live Market Anomaly Tracker

A Python-based cryptocurrency market data ingestion, processing, and anomaly-detection platform designed around Amazon Web Services (AWS).

The application consumes public Binance trade events, publishes normalized records to Amazon Kinesis Data Streams, maintains market processing state using Amazon DynamoDB, and archives streaming records independently through Amazon Data Firehose to Amazon S3.

The repository includes Python ingestion and processing applications, anomaly-detection logic, Lambda deployment packages, IAM policy definitions, infrastructure configuration, automated tests, and operational documentation.

---

## 1. Project Overview

The AWS Live Market Anomaly Tracker demonstrates a cloud-native architecture for processing cryptocurrency market data.

Core engineering capabilities include:

- Real-time market data ingestion.
- Event validation and normalization.
- Streaming data distribution.
- Trade deduplication and minute-level candle aggregation.
- Event-time processing and late-arriving event handling.
- Historical data archival.
- Statistical market anomaly evaluation.
- AWS identity and access management.
- Operational monitoring and deployment design.

The application monitors market data. It does not execute trades or provide automated investment decisions.

### Supported Trading Pairs

- BTCUSDT
- ETHUSDT
- SOLUSDT

Trading pairs are configurable through environment variables.

### Application Objectives

- Ingest public cryptocurrency trade events using Binance WebSocket streams.
- Publish normalized market events to Amazon Kinesis Data Streams.
- Process Kinesis records using AWS Lambda application code.
- Maintain trade deduplication and minute-level candle state in Amazon DynamoDB.
- Handle out-of-order and late-arriving trade events.
- Archive raw market events through Amazon Data Firehose to Amazon S3.
- Evaluate market candles for potential anomalies.
- Apply resource-scoped IAM permissions and service-specific execution roles.
- Define deployment, monitoring, and operational procedures.

---

## 2. System Architecture

### High-Level Architecture

Amazon Kinesis Data Streams provides two independent downstream processing paths:

1. An ingestion Lambda application consumes Kinesis records and maintains DynamoDB market state.
2. Amazon Data Firehose independently delivers Kinesis records to Amazon S3.

A separate evaluation Lambda application processes mature market candles. EventBridge Scheduler provides the scheduled invocation mechanism in the reference architecture.

```mermaid
flowchart TD
    A["Binance Public WebSocket"] --> B["Python Market Feed Producer"]
    B --> C["Amazon Kinesis Data Streams"]

    C --> D["Ingestion Lambda"]
    D --> E["Amazon DynamoDB"]

    C --> F["Amazon Data Firehose"]
    F --> G["Amazon S3 Archive"]

    E --> H["Market State and Minute Candles"]
    H --> I["Evaluation Lambda"]
    I --> J["Amazon SNS Notifications"]

    K["EventBridge Scheduler"] -.-> I
    K -.-> L["Amazon SQS Dead-Letter Queue"]

    G -.-> M["Future Athena Analytics"]
    D -.-> N["Amazon CloudWatch Logs"]
    I -.-> N
```

**Architecture note:** This diagram describes the reference system design. The deployed AWS resource inventory and the local application/deployment artifacts are identified separately below. A component shown in the diagram must not be assumed to exist as a deployed AWS resource.

### Architecture Components

| Component | Technology | Responsibility |
|---|---|---|
| Market data source | Binance WebSocket | Provides public cryptocurrency trade events |
| Ingestion producer | Python | Receives, normalizes, and publishes events |
| Streaming layer | Amazon Kinesis Data Streams | Buffers and distributes incoming records |
| Ingestion processing | AWS Lambda | Validates and processes Kinesis records |
| State management | Amazon DynamoDB | Stores trade and candle processing state |
| Data archival | Amazon Data Firehose | Independently delivers streaming records |
| Object storage | Amazon S3 | Stores archived market events |
| Evaluation processing | AWS Lambda | Evaluates mature candles for anomalies |
| Scheduling | EventBridge Scheduler | Invokes evaluation on a recurring schedule |
| Notifications | Amazon SNS | Delivers anomaly notifications |
| Failed invocation handling | Amazon SQS | Receives failed scheduled target-delivery messages |
| Access control | AWS IAM | Controls service permissions |
| Logging and monitoring | Amazon CloudWatch | Supports operational observability |

### Processing Independence

The Kinesis stream feeds independent application-processing and archival paths.

Successful Firehose archival does not prove successful Lambda processing. Similarly, successful Lambda processing does not prove successful archival.

These paths have separate delivery, retry, monitoring, and failure-handling considerations.

---

## 3. Core Features

### 3.1 Real-Time Market Data Ingestion

The Python ingestion producer connects to Binance public WebSocket trade streams.

Capabilities include:

- Multiple trading-pair subscriptions.
- JSON message parsing and normalization.
- Extraction of trade identifiers, prices, quantities, and timestamps.
- UTC timestamp handling.
- Exchange event-time and ingestion-time tracking.
- Publishing records to Amazon Kinesis Data Streams.
- Symbol-based partition keys.
- Retry handling with exponential backoff and jitter.
- WebSocket reconnect handling.

The producer does not require authenticated Binance trading credentials.

### 3.2 Canonical Market Event Schema

The producer normalizes market events into a consistent JSON structure.

| Field | Description |
|---|---|
| `event_type` | Market event classification |
| `symbol` | Trading pair |
| `price` | Trade price represented as a string |
| `quantity` | Trade quantity represented as a string |
| `trade_id` | Trade identifier represented as a string |
| `trade_time` | Exchange trade timestamp |
| `exchange_event_time` | Exchange event timestamp |
| `ingestion_time` | Application ingestion timestamp |
| `source` | Market data provider |

The processing application validates required fields, timestamps, identifiers, and numeric values before storing market state.

Historical records created under an earlier schema may not satisfy the canonical validation contract. The application retains strict validation rather than weakening the current schema to accept incompatible historical records.

### 3.3 Streaming Data Processing

Amazon Kinesis Data Streams acts as the central streaming layer.

The stream uses on-demand capacity mode and distributes records to independent consumers:

- AWS Lambda for application processing.
- Amazon Data Firehose for historical archival.

The independent consumers have separate processing and delivery behavior.

### 3.4 Trade Deduplication

Amazon DynamoDB maintains trade processing state using a composite partition and sort key design.

| Record pattern | Purpose |
|---|---|
| `TRADE#trade_id` | Trade deduplication records |
| `WINDOW#minute` | Minute-level candle records |

The application uses DynamoDB transactional operations and conditional writes to maintain consistency.

Deduplication and candle records use a 24-hour TTL configuration.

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

This allows out-of-order events to update candle values correctly without relying exclusively on arrival order.

### 3.6 Late-Arriving Event Handling

The implementation uses a five-minute allowed lateness window.

For a candle ending at 01:18 UTC:

- Events are accepted through 01:23 UTC inclusive.
- Events arriving after the allowed deadline are excluded from candle aggregation.
- Late trades are still deduplicated.
- Raw events remain eligible for archival through the independent Firehose delivery path.
- Late events do not revise previously finalized candle values.

### 3.7 Concurrent DynamoDB Updates

The candle update implementation uses optimistic concurrency control.

Safeguards include:

- Consistent reads.
- Candle version tracking.
- Conditional writes.
- Transaction cancellation handling.
- Retry handling for version conflicts.
- A maximum of five concurrency attempts.

These safeguards help prevent concurrent processing operations from silently overwriting newer candle state.

### 3.8 Lambda Partial Batch Failure Handling

The ingestion Lambda application implements:

- Kinesis record decoding.
- Event validation.
- Timestamp validation.
- Trade identifier validation.
- Duplicate trade handling.
- Late-arriving trade handling.
- Processing summaries.
- Retryable failure tracking.
- Kinesis partial batch failure responses.

Invalid records are logged and acknowledged rather than repeatedly retried.

Transient storage failures are reported through `batchItemFailures`.

The corresponding Kinesis event source mapping must enable `ReportBatchItemFailures` for Lambda to process these partial batch failure responses.

### 3.9 Anomaly Evaluation

A separate evaluation Lambda application evaluates mature market candles.

Detection configuration includes:

- Price-change threshold.
- Z-score threshold.
- Abnormal-volume multiplier.
- Minimum historical observations.
- Configurable evaluation window.
- Evaluation history and processing cursor.

The evaluation workflow includes notification state management and conditional notification claims.

Notification delivery uses at-least-once semantics. A failure after SNS accepts a notification but before the application records it as sent can result in duplicate notifications.

### 3.10 Historical Data Archival

Amazon Data Firehose independently delivers incoming Kinesis records to Amazon S3.

The delivery configuration defines:

- GZIP compression.
- Newline-delimited JSON records.
- Five-megabyte buffering.
- A 300-second buffering interval.
- Date-based S3 partitioning.
- Dedicated error-output configuration.
- CloudWatch delivery logging.

The S3 bucket configuration includes public-access blocking and bucket-owner-enforced object ownership.

A synthetic smoke-test record has been delivered, decompressed, and validated in S3. This verifies the tested archival path for that record. It does not establish that genuine Binance records have been archived successfully.

---

## 4. Security Architecture

Security considerations apply to the application, infrastructure configuration, and AWS deployment design.

### IAM Security

The IAM design separates permissions by service responsibility.

- Separate execution roles for ingestion and evaluation Lambda functions.
- Separate EventBridge Scheduler execution role.
- Service-specific trust policies.
- Resource-scoped permissions where applicable.
- Separate DynamoDB permission sets.
- Dedicated Kinesis read permissions.
- SNS publishing permissions scoped to the intended topic.
- Scheduler permissions scoped to the evaluation Lambda and dedicated DLQ.
- IAM policy validation using AWS IAM Access Analyzer.

The Lambda and Scheduler role definitions are maintained separately from their permission policies.

### S3 Security

The S3 security configuration includes:

- All four S3 Block Public Access settings.
- Bucket-owner-enforced object ownership.
- Server-side encryption configuration.
- Lifecycle management for stored market data.

### Application Security

Application security practices include:

- Environment-based configuration.
- No embedded AWS credentials.
- Local environment files excluded from Git.
- Secret scanning using Gitleaks.
- Dependency version pinning.
- Automated application testing.
- Separate deployment packages for Lambda functions.

---

## 5. Testing and Validation

The repository uses automated tests, local deployment-package checks, IAM policy validation, and AWS service verification.

### Automated Testing

Run the automated test suite with:

```powershell
python -m pytest -v
```

Validate dependency consistency with:

```powershell
python -m pip check
```

Automated tests primarily use mocked AWS service clients. They validate application behavior but do not independently establish that a complete deployed AWS workflow operates correctly.

### Lambda Packaging

The repository defines separate deployment packages:

- `ingestion-lambda.zip`
- `evaluation-lambda.zip`

Package verification covers:

- Required application modules.
- Required Python dependencies.
- Package-root structure.
- Dependency versions.
- Imports from extracted deployment packages.
- Callable Lambda handler functions.

### AWS Infrastructure Verification

The AWS environment uses the Singapore region (`ap-southeast-1`).

| Resource or operation | Technical observation |
|---|---|
| AWS caller identity | Verified |
| Kinesis stream `live-market-anomaly-stream` | ACTIVE |
| Kinesis historical record read-back | Genuine Binance records sampled |
| DynamoDB table `live-market-anomaly-state` | ACTIVE |
| Firehose stream `live-market-anomaly-archive` | ACTIVE |
| S3 archive bucket | Accessible |
| S3 public-access block | Verified |
| S3 object ownership controls | Verified |
| Firehose synthetic smoke-test delivery | Verified |
| GZIP decompression | Verified |
| Synthetic archived JSON record | Validated |

### Integration Boundaries

The following distinctions are important when interpreting test evidence:

- Genuine Binance records have been observed in Kinesis.
- A synthetic smoke-test record has been verified in S3.
- Genuine Binance record delivery to S3 has not been established by that synthetic test.
- Lambda application behavior has been tested locally; a deployed Kinesis event source mapping is a separate integration requirement.
- DynamoDB application behavior has been unit-tested; unit tests do not prove the complete deployed processing workflow.
- SNS notification delivery and scheduled evaluation require their corresponding AWS resources and integration configuration.

---

## 6. Repository Structure

The repository is organized around application source code, automated tests, infrastructure configuration, IAM policies, and operational documentation.

```text
AWS-Live-Market-Anomaly-Tracker/
|
+-- README.md
+-- requirements.txt
+-- .env.example
+-- .gitignore
|
+-- infra/
|   +-- architecture-decisions.md
|   +-- cost-estimate.md
|   +-- deployment-checklist.md
|   +-- deployment-plan.md
|   +-- eventbridge-scheduler-config.json
|   +-- firehose-delivery-config.json
|   +-- lambda-deployment-config.json
|   +-- monitoring-plan.md
|   +-- operations-runbook.md
|   +-- s3-lifecycle-policy.json
|   +-- sns-topic-config.json
|   +-- sqs-dlq-config.json
|   |
|   +-- iam/
|       +-- dynamodb-state-policy.json
|       +-- evaluation-logging-policy.json
|       +-- firehose-access-policy.json
|       +-- firehose-trust-policy.json
|       +-- ingestion-dynamodb-policy.json
|       +-- ingestion-logging-policy.json
|       +-- kinesis-read-policy.json
|       +-- lambda-s3-write-policy.json
|       +-- lambda-trust-policy.json
|       +-- role-mapping.md
|       +-- scheduler-invoke-policy.json
|       +-- scheduler-trust-policy.json
|       +-- sns-publish-policy.json
|
+-- src/
|   +-- ingestion/
|   |   +-- market_feed.py
|   |
|   +-- processing/
|       +-- __init__.py
|       +-- anomaly_detector.py
|       +-- dynamodb_store.py
|       +-- evaluation_handler.py
|       +-- lambda_function.py
|
+-- tests/
    +-- test_anomaly_detector.py
    +-- test_dynamodb_store.py
    +-- test_evaluation_handler.py
    +-- test_lambda_function.py
    +-- test_market_feed.py
```

The local `build/` directory contains packaging and verification artifacts. It is excluded from Git.

Python bytecode caches and local backup files are not application source files and are excluded from the repository structure shown above.

---

## 7. Technology Stack

| Technology | Usage |
|---|---|
| Python | Application development |
| Boto3 | AWS SDK integration |
| WebSockets | Real-time market data ingestion |
| Binance WebSocket API | Cryptocurrency trade data |
| Amazon Kinesis Data Streams | Real-time streaming |
| AWS Lambda | Event processing and anomaly evaluation |
| Amazon DynamoDB | Deduplication and candle state |
| Amazon Data Firehose | Data delivery |
| Amazon S3 | Historical data archival |
| AWS IAM | Access control |
| Amazon CloudWatch | Logging and monitoring |
| Amazon EventBridge Scheduler | Scheduled evaluation |
| Amazon SNS | Anomaly notifications |
| Amazon SQS | Dead-letter handling |
| Pytest | Automated testing |
| Gitleaks | Secret detection |
| PowerShell | Local development and AWS administration |
| AWS CLI | AWS resource administration and validation |

---

## 8. Configuration

The project uses environment variables for application configuration.

Copy `.env.example` to `.env` and configure the required values.

Example:

```dotenv
AWS_REGION=ap-southeast-1

KINESIS_STREAM_NAME=live-market-anomaly-stream
DYNAMODB_TABLE_NAME=live-market-anomaly-state

MARKET_SYMBOLS=BTCUSDT,ETHUSDT,SOLUSDT

PRICE_CHANGE_THRESHOLD_PERCENT=3.0
ANOMALY_WINDOW_MINUTES=5
Z_SCORE_THRESHOLD=3.0
VOLUME_ANOMALY_MULTIPLIER=3.0
MINIMUM_HISTORY_POINTS=5

SNS_TOPIC_ARN=
```

The producer and processing components use environment-based configuration.

`SNS_TOPIC_ARN` must contain the verified SNS topic ARN when notification delivery is configured.

The Lambda runtime supplies reserved environment variables such as `AWS_REGION`. These should not be manually overridden in Lambda configuration.

Never commit `.env` files or AWS credentials to Git.

---

## 9. Local Development

### Prerequisites

- Python 3.15 for the local development and deployment-package configuration.
- AWS CLI.
- Git.
- Configured AWS credentials with appropriate permissions.
- Access to the required AWS resources for integration checks.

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

Update `.env` with the appropriate application configuration.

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

## 10. AWS Resource and Deployment Boundaries

The AWS resource configuration uses the Singapore region (`ap-southeast-1`).

### Existing AWS Infrastructure

| Resource | AWS identifier |
|---|---|
| Kinesis stream | `live-market-anomaly-stream` |
| DynamoDB table | `live-market-anomaly-state` |
| Firehose delivery stream | `live-market-anomaly-archive` |
| S3 archive bucket | `live-market-anomaly-366554472163-ap-southeast-1` |

### Application and Deployment Artifacts

The repository also contains:

| Artifact | Responsibility |
|---|---|
| Ingestion Lambda application | Kinesis event decoding, validation, and DynamoDB processing |
| Evaluation Lambda application | Candle evaluation and notification orchestration |
| Ingestion deployment package | Lambda application and Python dependencies |
| Evaluation deployment package | Evaluation application and Python dependencies |
| Lambda IAM policies | Service-specific execution permissions |
| Scheduler IAM policies | Scheduled invocation and DLQ permissions |
| Kinesis event source mapping configuration | Stream-to-Lambda integration settings |
| EventBridge Scheduler configuration | Recurring evaluation invocation |
| SNS topic configuration | Anomaly notification destination |
| SQS DLQ configuration | Failed scheduled target-delivery handling |
| Monitoring plan | Metrics, alarms, and observability design |
| Operations runbook | Operational procedures and troubleshooting |

These artifacts describe application and deployment configuration. Their presence in the repository does not itself create AWS resources or activate event processing.

### Deployment Safety

Deployment procedures must account for:

- Existing AWS resource identifiers and configuration.
- Dedicated IAM execution roles.
- Pre-created Lambda log groups where required.
- Kinesis event source mapping behavior.
- `ReportBatchItemFailures` configuration.
- Kinesis starting position and historical schema compatibility.
- SNS topic ARN and publishing permissions.
- SQS DLQ creation and Scheduler permissions.
- Disabled event sources and schedules during initial configuration.
- Explicit authorization before AWS resource changes or trigger activation.

A deployment configuration file is not an authorization to deploy or modify AWS resources.

---

## 11. Cost Considerations

Potential AWS cost contributors include:

- Kinesis Data Streams capacity mode, ingestion, and retrieval.
- DynamoDB read and write requests.
- Data Firehose ingestion and delivery.
- S3 storage, requests, and lifecycle transitions.
- Lambda invocations and execution duration.
- EventBridge Scheduler invocations.
- SNS publication and delivery.
- SQS requests and message retention.
- CloudWatch log ingestion, retention, alarms, and dashboards.

Cost-control practices include:

- Monitoring Kinesis usage and capacity.
- Avoiding unnecessary Lambda invocations.
- Using appropriate Firehose buffering.
- Applying S3 lifecycle policies.
- Setting explicit CloudWatch log retention.
- Monitoring DynamoDB request consumption.
- Reviewing AWS billing regularly.
- Verifying actual service pricing modes before calculating monthly costs.

The detailed cost assumptions and calculation methodology are documented in `infra/cost-estimate.md`.

Actual costs depend on traffic volume, resource configuration, data retention, and service usage.

---

## 12. Disclaimer

This project is developed for educational, engineering, and portfolio demonstration purposes.

It monitors cryptocurrency market data and is not designed to execute trades, provide investment recommendations, or guarantee the detection of market anomalies.

The Binance public WebSocket feed is used as the market data source. Availability and completeness of external market data are subject to the provider's service conditions.

Anomaly detection results are technical signals generated by configurable algorithms, not financial recommendations.

---

## Author

GitHub: [@bryanwork6099](https://github.com/bryanwork6099)

Repository: [AWS Live Market Anomaly Tracker](https://github.com/bryanwork6099/AWS-Live-Market-Anomaly-Tracker)