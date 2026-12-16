# AWS Live Market Anomaly Tracker

A cloud-native, Python-based cryptocurrency market data ingestion,
stream processing, anomaly detection, and historical archival platform
built on Amazon Web Services (AWS).

The **AWS Live Market Anomaly Tracker** demonstrates how real-time
external market data can be collected, validated, normalized, streamed,
processed, analyzed, and archived using managed AWS services.

The application consumes public cryptocurrency trade events from Binance
WebSocket streams and publishes normalized market records to Amazon
Kinesis Data Streams. AWS Lambda processes incoming records and
maintains market state in Amazon DynamoDB, while Amazon Data Firehose
independently delivers streaming records to Amazon S3 for historical
storage and future analytics.

A separate evaluation workflow analyzes mature market candles using
configurable statistical thresholds and can distribute anomaly
notifications through Amazon SNS.

The project emphasizes reliable stream processing, event-time data
management, application-level consistency, least-privilege access
control, independent data archival, and operational observability.

**The application monitors market conditions. It does not execute
trades, manage cryptocurrency portfolios, or provide automated
investment recommendations.**

------------------------------------------------------------------------

## Table of Contents

1.  [Project Overview](#1-project-overview)
2.  [System Architecture](#2-system-architecture)
3.  [Core Features and Processing
    Logic](#3-core-features-and-processing-logic)
4.  [Security Architecture](#4-security-architecture)
5.  [Testing and Validation](#5-testing-and-validation)
6.  [Repository Structure](#6-repository-structure)
7.  [Technology Stack](#7-technology-stack)
8.  [Configuration and Environment
    Variables](#8-configuration-and-environment-variables)
9.  [Local Development and
    Execution](#9-local-development-and-execution)
10. [AWS Infrastructure and
    Deployment](#10-aws-infrastructure-and-deployment)
11. [Monitoring, Reliability and Cost
    Management](#11-monitoring-reliability-and-cost-management)
12. [Limitations and Future
    Enhancements](#12-limitations-and-future-enhancements)
13. [Disclaimer](#13-disclaimer)
14. [Author](#14-author)
15. [Application Screenshots](#15-application-screenshots)

------------------------------------------------------------------------

# 1. Project Overview

## 1.1 Introduction

The AWS Live Market Anomaly Tracker is a real-time cloud data
engineering project designed to demonstrate the integration of AWS
streaming, serverless computing, NoSQL storage, object storage, and
event-driven processing services.

Cryptocurrency markets generate continuous streams of trade events.
Processing these events requires an architecture capable of accepting
high-frequency data, validating incoming records, maintaining consistent
market state, handling duplicate and out-of-order events, and
identifying potentially unusual market behavior.

This project addresses these engineering requirements through an
event-driven architecture using managed AWS services.

The solution separates the ingestion, processing, evaluation, and
archival responsibilities into independent application components.

Its primary processing workflow is:

1.  Receive live cryptocurrency trade events from Binance.
2.  Validate and normalize incoming market data.
3.  Publish normalized events to Amazon Kinesis Data Streams.
4.  Consume Kinesis records using an AWS Lambda ingestion application.
5.  Maintain trade deduplication and minute-level market candles in
    Amazon DynamoDB.
6.  Independently archive streaming records through Amazon Data
    Firehose.
7.  Store historical market events in Amazon S3.
8.  Evaluate mature market candles using a separate Lambda application.
9.  Distribute anomaly notifications through Amazon SNS when
    notification infrastructure is configured.

## 1.2 Project Objectives

The project demonstrates the following cloud engineering capabilities:

  -----------------------------------------------------------------------
  Engineering area                    Objective
  ----------------------------------- -----------------------------------
  Data ingestion                      Collect real-time cryptocurrency
                                      trade events

  Data validation                     Enforce a canonical market event
                                      schema

  Stream processing                   Distribute market records through
                                      Kinesis

  Serverless computing                Process streaming events using
                                      Lambda

  State management                    Maintain deduplication and candle
                                      state in DynamoDB

  Event-time processing               Aggregate trades according to
                                      exchange timestamps

  Concurrency management              Protect shared candle state against
                                      conflicting updates

  Late-event handling                 Apply an explicit event-time
                                      lateness policy

  Data archival                       Independently deliver streaming
                                      records to S3

  Anomaly detection                   Identify unusual price and volume
                                      behavior

  Notifications                       Provide an SNS-based notification
                                      integration

  Security                            Apply service-specific IAM
                                      permissions

  Observability                       Support operational logging and
                                      monitoring

  Testing                             Validate application logic and
                                      deployment artifacts
  -----------------------------------------------------------------------

## 1.3 Supported Trading Pairs

The application currently supports:

-   BTCUSDT
-   ETHUSDT
-   SOLUSDT

Trading pairs are configurable through environment variables.

The application is designed to support additional Binance trading pairs
without requiring changes to the underlying AWS architecture.

## 1.4 Design Principles

The architecture follows several core engineering principles.

**Separation of responsibilities**

Market ingestion, stream processing, archival, and anomaly evaluation
are separate responsibilities. Each component has a clearly defined
function.

**Independent data distribution**

Application processing and historical archival consume the same Kinesis
stream through independent downstream paths.

**Idempotent processing**

Duplicate trade events must not silently increase candle volume or trade
counts.

**Event-time correctness**

Market candles are calculated using exchange trade timestamps rather
than relying exclusively on record arrival time.

**Controlled concurrency**

Conditional writes and version checks protect DynamoDB candle records
from conflicting updates.

**Least-privilege security**

AWS services receive only the permissions necessary to perform their
designated functions.

**Verifiable deployment**

The existence of application code or configuration files is not treated
as proof that corresponding AWS resources have been deployed.

------------------------------------------------------------------------

# 2. System Architecture

## 2.1 High-Level Architecture

The platform uses Amazon Kinesis Data Streams as its central streaming
infrastructure.

Kinesis provides two independent downstream processing paths:

-   **Application processing path:** AWS Lambda consumes Kinesis
    records, validates trade events, performs deduplication, and updates
    DynamoDB.
-   **Historical archival path:** Amazon Data Firehose independently
    consumes Kinesis records and delivers them to Amazon S3.

A separate evaluation Lambda processes mature market candles stored in
DynamoDB. Amazon EventBridge Scheduler provides the scheduled invocation
mechanism in the reference architecture.

Amazon SNS provides the notification integration, while Amazon SQS
serves as the scheduled target-delivery dead-letter queue.

### Architecture Diagram

``` mermaid
flowchart TD
    A["Binance Public WebSocket"]
    B["Python Market Feed Producer"]
    C["Amazon Kinesis Data Streams"]

    D["Ingestion Lambda"]
    E["Amazon DynamoDB"]
    F["Amazon Data Firehose"]
    G["Amazon S3 Archive"]

    H["Market State and Minute Candles"]
    I["Evaluation Lambda"]
    J["Amazon SNS Notifications"]

    K["Amazon EventBridge Scheduler"]
    L["Amazon SQS Dead-Letter Queue"]

    M["Future Athena Analytics"]
    N["Amazon CloudWatch Logs"]

    A --> B
    B --> C

    C --> D
    D --> E

    C --> F
    F --> G

    E --> H
    H --> I
    I --> J

    K -. Scheduled invocation .-> I
    K -. Failed target delivery .-> L

    G -. Future analytics .-> M

    D -. Application logging .-> N
    I -. Application logging .-> N
```

**Architecture clarification:** This is the reference architecture, not
a declaration that every component is currently deployed. The AWS
resource inventory and verified deployment boundaries are documented
separately in Section 10.

The SQS dead-letter queue shown here handles applicable EventBridge
Scheduler target-delivery failures. It should not be interpreted as an
automatic destination for all Lambda execution failures.

## 2.2 Architecture Components

  -----------------------------------------------------------------------
  Component               AWS technology          Responsibility
  ----------------------- ----------------------- -----------------------
  Market data source      Binance WebSocket       Supplies public
                                                  cryptocurrency trade
                                                  events

  Ingestion producer      Python                  Receives, validates,
                                                  normalizes, and
                                                  publishes events

  Streaming               Amazon Kinesis Data     Buffers and distributes
  infrastructure          Streams                 incoming records

  Application processing  AWS Lambda              Processes Kinesis
                                                  records

  State management        Amazon DynamoDB         Maintains deduplication
                                                  and candle records

  Data delivery           Amazon Data Firehose    Independently archives
                                                  Kinesis records

  Object storage          Amazon S3               Stores historical
                                                  market events

  Anomaly evaluation      AWS Lambda              Evaluates mature market
                                                  candles

  Scheduling              Amazon EventBridge      Invokes evaluation on a
                          Scheduler               recurring schedule

  Notifications           Amazon SNS              Distributes anomaly
                                                  notifications

  Dead-letter handling    Amazon SQS              Retains failed
                                                  scheduled
                                                  target-delivery
                                                  messages

  Access management       AWS IAM                 Controls identities,
                                                  roles, and permissions

  Logging and monitoring  Amazon CloudWatch       Provides application
                                                  logs and operational
                                                  visibility
  -----------------------------------------------------------------------

## 2.3 Detailed Data Flow

### Stage 1: Market Data Collection

The Python producer establishes WebSocket connections to Binance public
trade streams.

It receives trade events containing information such as:

-   Trading symbol.
-   Trade identifier.
-   Trade price.
-   Trade quantity.
-   Trade timestamp.
-   Exchange event timestamp.

The producer parses the incoming messages and converts them into the
application's canonical JSON event format.

### Stage 2: Event Normalization and Publishing

Before publishing, the producer normalizes the incoming event structure.

It also records the application's ingestion timestamp to distinguish
exchange event time from local processing time.

The normalized records are published to Amazon Kinesis Data Streams
using the trading symbol as the partition key.

This allows records associated with the same symbol to be routed
consistently to the same Kinesis shard while preserving their partition
ordering.

### Stage 3: Stream Distribution

Amazon Kinesis Data Streams acts as the central distribution layer.

It provides a durable streaming buffer between the producer and
downstream consumers.

The same stream supplies both application processing and historical
archival.

The consumers operate independently and maintain separate processing
responsibilities.

### Stage 4: Application Processing

The ingestion Lambda application consumes Kinesis records through a
Lambda event source mapping.

The application:

1.  Decodes incoming Kinesis records.
2.  Validates the canonical event schema.
3.  Checks required identifiers and timestamps.
4.  Checks for duplicate trades.
5.  Evaluates the event-time lateness policy.
6.  Updates the corresponding minute candle.
7.  Reports retryable processing failures when necessary.

Amazon DynamoDB stores the resulting trade and candle state.

### Stage 5: Independent Historical Archival

Amazon Data Firehose consumes the Kinesis stream independently.

It delivers streaming records to Amazon S3 using the configured
compression, buffering, and partitioning settings.

This path provides historical data retention independently of the Lambda
application's successful processing.

The archival records can subsequently support historical analysis,
auditing, backtesting, and future analytics workloads.

### Stage 6: Anomaly Evaluation

The evaluation Lambda retrieves eligible market candles from DynamoDB
and evaluates their price and volume characteristics.

The evaluation logic applies configurable thresholds to identify
potentially unusual market behavior.

When a configured anomaly condition is satisfied, the application
manages notification state and can publish the resulting notification
through Amazon SNS.

### Stage 7: Monitoring and Operations

Amazon CloudWatch provides application logs and supports the monitoring
strategy.

Operational monitoring should cover both Kinesis downstream paths
independently, as successful archival does not establish successful
application processing.

## 2.4 Processing Independence and Failure Isolation

An important architectural characteristic is the separation between
stream processing and historical archival.

  -----------------------------------------------------------------------
  Scenario                Application processing  Historical archival
  ----------------------- ----------------------- -----------------------
  Both paths operational  DynamoDB updated        Records delivered to S3

  Lambda processing fails Processing requires     Firehose may continue
                          retry or recovery       independently

  Firehose delivery fails Lambda may continue     Archival requires
                          processing              recovery

  DynamoDB unavailable    Application processing  Firehose may continue
                          may fail                independently

  S3 delivery succeeds    Does not prove Lambda   Archival confirmed for
                          success                 delivered records
  -----------------------------------------------------------------------

This design reduces direct operational coupling between the
application-processing and archival workflows.

However, independence does not mean unlimited fault tolerance. Both
paths still depend on the availability and retention of the upstream
Kinesis stream.

------------------------------------------------------------------------

# 3. Core Features and Processing Logic

## 3.1 Real-Time Cryptocurrency Market Data Ingestion

The Python market feed producer connects to Binance public WebSocket
trade streams.

Its responsibilities include:

-   Multiple trading-pair subscriptions.
-   WebSocket connection management.
-   JSON message parsing.
-   Trade event extraction.
-   Event normalization.
-   UTC timestamp handling.
-   Exchange event-time tracking.
-   Application ingestion-time tracking.
-   Kinesis record publishing.
-   Symbol-based partition keys.
-   Exponential backoff and jitter.
-   WebSocket reconnection handling.

The producer uses public market data streams and does not require
authenticated Binance trading credentials.

The ingestion layer is designed to isolate external data collection from
downstream AWS processing.

This means that the producer does not need to understand DynamoDB candle
aggregation or anomaly evaluation logic.

## 3.2 Canonical Market Event Schema

The application uses a normalized JSON structure to provide a consistent
contract between ingestion and processing components.

  Field                   Description                       Data representation
  ----------------------- --------------------------------- ---------------------
  `event_type`            Market event classification       String
  `symbol`                Trading pair                      String
  `price`                 Trade execution price             Decimal string
  `quantity`              Executed trade quantity           Decimal string
  `trade_id`              Exchange trade identifier         String
  `trade_time`            Exchange trade timestamp          Timestamp
  `exchange_event_time`   Exchange event timestamp          Timestamp
  `ingestion_time`        Application ingestion timestamp   Timestamp
  `source`                Market data provider              String

### Data Validation

The processing application validates:

-   Required fields.
-   Supported trading symbols.
-   Event classification.
-   Timestamp format and validity.
-   Trade identifier format.
-   Numeric price values.
-   Numeric quantity values.
-   Positive price and quantity constraints.

Representing financial numeric values as strings in JSON avoids
introducing unnecessary binary floating-point conversion during
ingestion.

The application should use appropriate decimal arithmetic when
performing financial aggregation.

### Schema Compatibility

Historical records created under earlier event schemas may not satisfy
the current validation contract.

The implementation retains strict validation rather than weakening the
canonical schema to accommodate incompatible historical records.

This protects current processing assumptions and makes schema changes
explicit.

Future schema evolution can be supported through versioned event
contracts and controlled migration procedures.

## 3.3 Amazon Kinesis Data Streams

Amazon Kinesis Data Streams provides the central real-time streaming
infrastructure.

The current configuration uses on-demand capacity mode.

The stream receives normalized market events and exposes them to
independent downstream consumers.

**Key responsibilities:**

-   Buffer incoming market records.
-   Distribute records to Lambda.
-   Provide a source stream for Data Firehose.
-   Maintain stream records according to configured retention.
-   Support replay and recovery within the available retention period.

The producer uses the trading symbol as its partition key.

This provides consistent partitioning for individual trading pairs and
supports ordered processing within a shard.

It does not guarantee global ordering across all trading pairs or
eliminate the possibility of delayed events.

## 3.4 Trade Deduplication with Amazon DynamoDB

Amazon DynamoDB maintains the application's processing state.

The implementation uses a composite partition and sort key design to
distinguish trade records from candle records.

  Record pattern     Purpose
  ------------------ -----------------------------
  `TRADE#trade_id`   Trade deduplication records
  `WINDOW#minute`    Minute-level candle records

Trade identifiers allow the application to identify previously processed
exchange events.

DynamoDB transactional operations and conditional writes help ensure
that a trade is not counted repeatedly when the same event is delivered
more than once.

### Deduplication Workflow

1.  Receive a market trade event.
2.  Validate the trade identifier.
3.  Check whether the trade has already been processed.
4.  Reject duplicate state updates.
5.  Evaluate event-time eligibility.
6.  Update the corresponding candle when eligible.
7.  Maintain the trade-processing state.

The implementation uses a 24-hour TTL configuration for deduplication
and candle records.

TTL is a storage-cleanup mechanism, not an exact expiration-time
enforcement mechanism. DynamoDB removes expired items asynchronously, so
application logic must independently enforce its own event-time and
eligibility rules.

This distinction is important for maintaining correctness when expired
records remain physically present.

## 3.5 Event-Time Minute Candle Aggregation

The application aggregates individual trade events into one-minute
market candles.

Instead of using record arrival time, the aggregation logic uses the
exchange trade timestamp.

This is important because market events can arrive out of order due to
network latency, reconnection, buffering, or distributed processing
delays.

### Candle Data Structure

Each candle maintains:

  Field                  Purpose
  ---------------------- ----------------------------------
  Open                   First eligible trade price
  High                   Highest eligible trade price
  Low                    Lowest eligible trade price
  Close                  Latest eligible trade price
  Base volume            Total traded base-asset quantity
  Quote volume           Total traded quote-asset value
  Trade count            Number of unique eligible trades
  Candle version         Optimistic concurrency version
  Expiration timestamp   DynamoDB TTL value

### Event Ordering

Trade ordering uses:

1.  Exchange trade timestamp.
2.  Numeric Binance trade identifier as a tie-breaker.

This allows the application to determine the appropriate open and close
prices independently of the order in which records arrive.

The candle's high and low values are updated using the maximum and
minimum eligible trade prices.

Volume and trade count are updated only for successfully accepted,
unique trades.

## 3.6 Late-Arriving Event Handling

The implementation applies a five-minute allowed-lateness window.

This provides a controlled period for accepting delayed market events
after the end of a candle.

For example, consider a candle ending at 01:18 UTC.

  Event arrival                       Processing behavior
  ----------------------------------- ----------------------------------------------
  Before 01:18 UTC                    Accepted if otherwise valid
  At 01:18 UTC                        Accepted according to event-time eligibility
  After 01:18 and through 01:23 UTC   Accepted as late-arriving data
  After 01:23 UTC                     Excluded from candle aggregation

The deadline is inclusive at 01:23 UTC.

Late events are still deduplicated even when they are no longer eligible
for candle aggregation.

Raw events remain independently eligible for archival through Data
Firehose.

The application does not revise finalized candle values using events
arriving after the allowed deadline.

This policy provides predictable candle finalization and prevents
indefinitely changing historical market state.

## 3.7 Concurrent DynamoDB Updates

Multiple Lambda invocations may attempt to update the same candle
simultaneously.

Without concurrency control, one update could overwrite another and
cause incorrect market statistics.

The implementation uses optimistic concurrency control to reduce this
risk.

Safeguards include:

-   Consistent reads.
-   Candle version tracking.
-   Conditional writes.
-   Transaction cancellation handling.
-   Retry handling for version conflicts.
-   A maximum of five concurrency attempts.

### Optimistic Concurrency Workflow

1.  Read the current candle and version.
2.  Calculate the updated candle.
3.  Submit a conditional transaction.
4.  Confirm that the stored version still matches.
5.  Commit the update and increment the version.
6.  Retry if a version conflict occurs.
7.  Report a retryable failure if all attempts are exhausted.

This approach helps prevent concurrent updates from silently overwriting
newer candle state.

It also provides an explicit limit on application-level retry attempts.

## 3.8 Lambda Partial Batch Failure Handling

The ingestion Lambda processes records in Kinesis batches.

The application distinguishes between permanently invalid records and
transient infrastructure failures.

**Non-retryable records:**

-   Invalid JSON.
-   Missing mandatory fields.
-   Unsupported or malformed identifiers.
-   Invalid timestamps.
-   Invalid numerical values.

These records are logged and acknowledged according to the application's
invalid-record handling policy.

**Retryable failures:**

-   Temporary DynamoDB failures.
-   Transaction conflicts that exceed application retry limits.
-   Other recoverable infrastructure errors.

The application reports retryable failures through the Kinesis partial
batch response structure.

The associated Lambda event source mapping must explicitly enable
`ReportBatchItemFailures`.

Without this configuration, Lambda does not process the partial batch
failure response as intended.

For Kinesis, the response identifies failed records using their sequence
numbers. Lambda uses the lowest reported failed sequence number as its
checkpoint, so subsequent records may also be retried.

Consequently, application processing must remain idempotent even when
partial batch failure handling is enabled.

## 3.9 Statistical Market Anomaly Detection

A separate evaluation Lambda evaluates mature market candles.

The application uses configurable statistical and market-behavior
thresholds to identify unusual price and volume movements.

The current detection configuration includes:

  -----------------------------------------------------------------------
  Parameter                           Purpose
  ----------------------------------- -----------------------------------
  Price-change threshold              Identifies significant candle price
                                      movements

  Z-score threshold                   Measures deviation from historical
                                      observations

  Volume anomaly multiplier           Identifies unusually high trading
                                      volume

  Minimum history points              Establishes the minimum historical
                                      sample

  Evaluation window                   Controls the historical analysis
                                      period
  -----------------------------------------------------------------------

### Detection Techniques

**Price movement analysis**

The application evaluates price changes against a configurable
percentage threshold.

**Z-score analysis**

The Z-score measures how far an observation deviates from the historical
mean relative to the historical standard deviation.

\[ Z = `\frac{x-\mu}{\sigma}`{=tex} \]

Where:

-   \(x\) = Current observation.
-   (`\mu`{=tex}) = Historical mean.
-   (`\sigma`{=tex}) = Historical standard deviation.

**Volume anomaly analysis**

The application compares current trading volume against historical
volume behavior using a configurable multiplier.

These methods provide complementary detection signals.

A price movement can be unusual even when volume is normal, while an
abnormal volume increase may occur without a significant price movement.

The detection engine uses configurable thresholds rather than fixed
market assumptions.

The resulting alerts represent statistical anomalies, not predictions of
future prices.

## 3.10 Evaluation State and Notification Management

The evaluation application maintains processing state and notification
history.

Its workflow includes:

-   Retrieval of mature candles.
-   Historical observation collection.
-   Statistical evaluation.
-   Evaluation history management.
-   Processing cursor management.
-   Notification eligibility checks.
-   Conditional notification claims.
-   SNS publishing when configured.
-   Notification state updates.

Conditional notification claims help prevent concurrent evaluation
processes from independently claiming the same notification.

### Notification Delivery Semantics

The notification workflow uses at-least-once delivery semantics.

For example, SNS may successfully accept a notification before the
application records its notification state as sent.

If the application fails between these operations, a later retry may
publish the same notification again.

Therefore, the notification system does not guarantee exactly-once
delivery.

Consumers should use an appropriate event identifier or deduplication
mechanism when duplicate notification processing would be undesirable.

## 3.11 Historical Data Archival with Amazon Data Firehose

Amazon Data Firehose provides an independent delivery mechanism for the
Kinesis stream.

Its purpose is to preserve incoming market records in Amazon S3 without
depending on successful DynamoDB application processing.

The current delivery configuration defines:

  Configuration        Value
  -------------------- --------------------------------------
  Source               Amazon Kinesis Data Streams
  Destination          Amazon S3
  Compression          GZIP
  Record format        Newline-delimited JSON
  Buffering size       5 MB
  Buffering interval   300 seconds
  Partitioning         Date-based S3 partitioning
  Error handling       Dedicated error-output configuration
  Delivery logging     Amazon CloudWatch

### Archival Workflow

1.  Kinesis receives market records.
2.  Data Firehose independently consumes the stream.
3.  Firehose buffers incoming records.
4.  Records are compressed using GZIP.
5.  Firehose delivers the resulting objects to S3.
6.  Date-based prefixes organize historical data.
7.  Delivery errors are handled through the configured error-output
    path.

The S3 bucket configuration includes:

-   All four S3 Block Public Access settings.
-   Bucket-owner-enforced object ownership.
-   Server-side encryption configuration.
-   Lifecycle management for stored market data.

### Archival Validation

A synthetic smoke-test record has been delivered to S3, decompressed,
and validated.

This verifies the tested Firehose-to-S3 archival path for that synthetic
record.

It does not establish that genuine Binance records have been
successfully archived.

The archival integration must be independently verified using genuine
records retrieved from Kinesis and matched against the corresponding S3
objects.

## 3.12 Future Historical Analytics

The S3 archive provides a foundation for future analytical workloads.

Potential extensions include:

-   Amazon Athena for SQL-based historical analysis.
-   AWS Glue Data Catalog for schema discovery and metadata management.
-   Amazon QuickSight for dashboards and reporting.
-   Historical volatility analysis.
-   Trading-volume distribution analysis.
-   Market anomaly trend analysis.
-   Historical data quality assessment.

These are potential extensions and are not represented as currently
deployed components.

------------------------------------------------------------------------

# 4. Security Architecture

Security is considered across the application, AWS infrastructure,
identity management, data storage, and deployment processes.

The project adopts a least-privilege approach and separates permissions
according to service responsibilities.

## 4.1 AWS Identity and Access Management

AWS IAM controls access to the platform's AWS resources.

The IAM design separates execution roles and permission policies for
individual services.

### Role Separation

  -----------------------------------------------------------------------
  IAM role                            Responsibility
  ----------------------------------- -----------------------------------
  Ingestion Lambda execution role     Read Kinesis records, update
                                      DynamoDB, and write application
                                      logs

  Evaluation Lambda execution role    Read and update evaluation state,
                                      publish notifications, and write
                                      logs

  Scheduler execution role            Invoke the designated evaluation
                                      Lambda

  Firehose delivery role              Read the configured Kinesis source
                                      and deliver records to S3
  -----------------------------------------------------------------------

Each role uses a service-specific trust policy.

This prevents unrelated AWS services from assuming roles intended for
other components.

### Least-Privilege Permissions

The policy design includes:

-   Resource-scoped Kinesis permissions.
-   Table-scoped DynamoDB permissions.
-   SNS publishing permissions scoped to the intended topic.
-   Scheduler invocation permissions scoped to the designated Lambda.
-   SQS permissions scoped to the dedicated dead-letter queue.
-   Firehose delivery permissions scoped to the intended S3 destination.
-   CloudWatch logging permissions.

IAM policies are maintained separately from trust policies and
role-mapping documentation.

AWS IAM Access Analyzer is used as part of policy validation.

## 4.2 Amazon S3 Security

The S3 archive bucket is configured with security controls to reduce the
risk of unintended public exposure.

The configuration includes:

1.  S3 Block Public Access.
2.  Bucket-owner-enforced object ownership.
3.  Server-side encryption configuration.
4.  Lifecycle management.
5.  Restricted bucket access through IAM policies.

S3 access should be limited to the services and administrators that
require it.

## 4.3 Data Protection

The architecture separates operational market state from historical
archival.

DynamoDB maintains application processing state, while S3 stores
historical streaming records.

Security considerations include:

-   Encryption at rest.
-   Encryption in transit.
-   Restricted service-to-service access.
-   Resource-scoped IAM permissions.
-   Controlled data retention.
-   Secure handling of configuration files.
-   Appropriate log retention.

Where customer-managed KMS keys are introduced, key policies and service
permissions must be reviewed alongside the corresponding encryption
configuration.

## 4.4 Application Security

Application-level security practices include:

-   Environment-based configuration.
-   No embedded AWS credentials.
-   Local `.env` files excluded from Git.
-   Secret scanning with Gitleaks.
-   Dependency version pinning.
-   Automated testing.
-   Separate Lambda deployment packages.
-   Input validation.
-   Controlled exception handling.
-   Application-level retry limits.

## 4.5 Secure Deployment Practices

Deployment procedures should include:

-   IAM policy validation before deployment.
-   Verification of resource identifiers.
-   Review of trust relationships.
-   Confirmation of encryption settings.
-   Validation of deployment packages.
-   Review of Lambda environment variables.
-   Controlled activation of event source mappings.
-   Controlled activation of recurring schedules.
-   Post-deployment verification.

A configuration file is not an authorization to deploy or modify AWS
resources.

------------------------------------------------------------------------

# 5. Testing and Validation

The project combines automated application tests, deployment-package
validation, IAM policy checks, and AWS infrastructure verification.

These testing categories provide different levels of evidence and should
not be treated as interchangeable.

## 5.1 Automated Application Testing

Run the automated test suite:

``` powershell
python -m pytest -v
```

Validate installed dependency consistency:

``` powershell
python -m pip check
```

The test suite includes:

  -----------------------------------------------------------------------
  Test module                         Testing responsibility
  ----------------------------------- -----------------------------------
  `test_market_feed.py`               WebSocket ingestion and event
                                      normalization

  `test_lambda_function.py`           Kinesis record decoding and Lambda
                                      processing

  `test_dynamodb_store.py`            Deduplication and candle storage
                                      behavior

  `test_anomaly_detector.py`          Statistical anomaly detection

  `test_evaluation_handler.py`        Evaluation workflow and
                                      notification handling
  -----------------------------------------------------------------------

Automated tests primarily use mocked AWS service clients.

They validate application behavior under controlled test conditions but
do not independently prove that the deployed AWS architecture works end
to end.

## 5.2 Deployment Package Validation

The repository defines separate Lambda deployment packages:

-   `ingestion-lambda.zip`
-   `evaluation-lambda.zip`

Package verification includes:

-   Required application modules.
-   Required Python dependencies.
-   Correct package-root structure.
-   Dependency version consistency.
-   Import validation.
-   Handler availability.
-   Callable Lambda entry points.

This helps identify deployment packaging problems before uploading the
application to AWS.

## 5.3 AWS Infrastructure Verification

The AWS environment uses the Singapore region:

`ap-southeast-1`

The following infrastructure verification results have been recorded.

  -----------------------------------------------------------------------
  AWS resource or operation           Verification result
  ----------------------------------- -----------------------------------
  AWS caller identity                 Verified

  Kinesis stream                      ACTIVE
  `live-market-anomaly-stream`        

  Kinesis historical record read-back Genuine Binance records sampled

  DynamoDB table                      ACTIVE
  `live-market-anomaly-state`         

  Firehose stream                     ACTIVE
  `live-market-anomaly-archive`       

  S3 archive bucket                   Accessible

  S3 public-access block              Verified

  S3 object ownership controls        Verified

  Firehose synthetic smoke-test       Verified
  delivery                            

  GZIP decompression                  Verified

  Synthetic archived JSON record      Validated
  -----------------------------------------------------------------------

These observations describe the recorded verification evidence, not a
guarantee of current AWS resource status.

## 5.4 Integration Verification Boundaries

The following distinctions are important when assessing the completeness
of the deployed system.

  -----------------------------------------------------------------------
  Integration                         Current evidence
  ----------------------------------- -----------------------------------
  Binance to Python producer          Application functionality covered
                                      by tests

  Producer to Kinesis                 Genuine Binance records observed in
                                      Kinesis

  Kinesis to DynamoDB through Lambda  Application behavior tested
                                      locally; deployed integration not
                                      established

  Kinesis to Firehose                 Firehose stream active

  Firehose to S3                      Synthetic smoke-test record
                                      delivered and validated

  Genuine Binance records to S3       Not established by the synthetic
                                      test

  Event source mapping                Separate deployment requirement

  Partial batch failure configuration Requires deployed
                                      `ReportBatchItemFailures`
                                      configuration

  Scheduled evaluation                Requires deployed Scheduler
                                      configuration and target

  SNS notification delivery           Requires deployed SNS topic and
                                      successful publishing test

  SQS dead-letter handling            Requires deployed DLQ and Scheduler
                                      configuration
  -----------------------------------------------------------------------

A complete end-to-end integration test should validate the actual flow
of a genuine market event through all applicable downstream components.

## 5.5 Recommended End-to-End Validation

A full integration test should verify:

1.  A genuine Binance trade event is received.
2.  The Python producer normalizes the event.
3.  The event is published to Kinesis.
4.  The ingestion Lambda consumes the record.
5.  DynamoDB receives the corresponding trade and candle updates.
6.  A duplicate trade does not increase candle volume or trade count.
7.  An out-of-order trade updates the candle correctly.
8.  An event beyond the allowed-lateness deadline is excluded from
    aggregation.
9.  Firehose independently archives the raw record.
10. The archived record can be decompressed and validated.
11. The evaluation Lambda can retrieve mature candles.
12. A controlled anomaly can trigger the notification workflow.
13. Failed scheduled target delivery can be captured by the configured
    DLQ.

This testing sequence establishes progressively stronger evidence than
isolated unit tests or synthetic delivery tests.

------------------------------------------------------------------------

# 6. Repository Structure

The repository separates application source code, automated tests,
infrastructure configuration, IAM policies, and operational
documentation.

``` text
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

### Repository Organization

**`src/ingestion/`**

Contains the Python market feed producer responsible for collecting,
normalizing, and publishing external market data.

**`src/processing/`**

Contains the application's processing and evaluation logic, including
DynamoDB state management, anomaly detection, and Lambda handlers.

**`tests/`**

Contains automated tests for ingestion, event processing, database
operations, anomaly detection, and evaluation workflows.

**`infra/`**

Contains deployment configuration, architectural decisions, operational
documentation, monitoring plans, and cost assumptions.

**`infra/iam/`**

Contains service-specific IAM trust policies, permission policies, and
role-mapping documentation.

The local `build/` directory contains packaging and verification
artifacts and is excluded from Git.

Python bytecode caches, temporary files, and local backup files are
excluded from the documented application source structure.

------------------------------------------------------------------------

# 7. Technology Stack

The solution combines Python application development with managed AWS
streaming, storage, and serverless services.

  -----------------------------------------------------------------------
  Technology              Category                Application
  ----------------------- ----------------------- -----------------------
  Python                  Programming language    Application development

  Boto3                   AWS SDK                 AWS service integration

  WebSockets              Communication protocol  Real-time market data
                                                  ingestion

  Binance WebSocket API   External data source    Cryptocurrency trade
                                                  events

  Amazon Kinesis Data     Streaming               Real-time market data
  Streams                                         distribution

  AWS Lambda              Serverless computing    Event processing and
                                                  anomaly evaluation

  Amazon DynamoDB         NoSQL database          Trade deduplication and
                                                  candle state

  Amazon Data Firehose    Data delivery           Independent streaming
                                                  archival

  Amazon S3               Object storage          Historical market data
                                                  retention

  AWS IAM                 Identity and access     Service permissions and
                          management              access control

  Amazon CloudWatch       Monitoring              Application logging and
                                                  observability

  Amazon EventBridge      Scheduling              Recurring anomaly
  Scheduler                                       evaluation

  Amazon SNS              Messaging               Anomaly notifications

  Amazon SQS              Message queuing         Scheduled
                                                  target-delivery
                                                  dead-letter handling

  Pytest                  Testing framework       Automated application
                                                  testing

  Gitleaks                Security tooling        Secret detection

  PowerShell              Administration          Local development and
                                                  AWS administration

  AWS CLI                 Cloud administration    Resource configuration
                                                  and verification
  -----------------------------------------------------------------------

------------------------------------------------------------------------

# 8. Configuration and Environment Variables

The project uses environment variables to separate application
configuration from source code.

Copy `.env.example` to `.env` and configure the required values.

## 8.1 Example Configuration

``` dotenv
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

## 8.2 Configuration Descriptions

  -----------------------------------------------------------------------
  Variable                            Description
  ----------------------------------- -----------------------------------
  `AWS_REGION`                        AWS deployment region

  `KINESIS_STREAM_NAME`               Market event stream name

  `DYNAMODB_TABLE_NAME`               Market processing state table

  `MARKET_SYMBOLS`                    Comma-separated trading pairs

  `PRICE_CHANGE_THRESHOLD_PERCENT`    Price movement detection threshold

  `ANOMALY_WINDOW_MINUTES`            Historical evaluation window

  `Z_SCORE_THRESHOLD`                 Statistical deviation threshold

  `VOLUME_ANOMALY_MULTIPLIER`         Abnormal trading-volume multiplier

  `MINIMUM_HISTORY_POINTS`            Minimum historical observations

  `SNS_TOPIC_ARN`                     Notification destination
  -----------------------------------------------------------------------

The producer and processing applications use environment-based
configuration.

The `SNS_TOPIC_ARN` value must contain the verified SNS topic ARN when
notification delivery is configured.

AWS Lambda provides reserved environment variables such as `AWS_REGION`.
These should not be manually overridden in Lambda configuration.

## 8.3 Credential Management

The application should use standard AWS credential resolution through
the AWS SDK.

Do not embed AWS access keys or secret keys in source code.

Do not commit `.env` files or credentials to Git.

For deployed Lambda applications, use the assigned execution role
instead of manually configured long-term AWS access keys.

------------------------------------------------------------------------

# 9. Local Development and Execution

## 9.1 Prerequisites

The development environment requires:

-   Python 3.15, as specified by the current project configuration.
-   AWS CLI.
-   Git.
-   Configured AWS credentials.
-   Access to the required AWS resources for integration testing.
-   Network access to Binance public WebSocket streams.

The Lambda deployment runtime and package compatibility must be checked
separately from the local development Python version.

## 9.2 Clone the Repository

``` powershell
git clone https://github.com/bryanwork6099/AWS-Live-Market-Anomaly-Tracker.git

cd AWS-Live-Market-Anomaly-Tracker
```

## 9.3 Create a Virtual Environment

``` powershell
python -m venv .venv

.\.venv\Scripts\Activate.ps1
```

## 9.4 Install Dependencies

``` powershell
python -m pip install --upgrade pip

python -m pip install -r requirements.txt
```

## 9.5 Configure Environment Variables

``` powershell
Copy-Item .env.example .env
```

Update `.env` with the appropriate application configuration.

## 9.6 Verify AWS Credentials

``` powershell
aws sts get-caller-identity
```

This verifies that the AWS CLI can identify the configured AWS
principal.

## 9.7 Run Automated Tests

``` powershell
python -m pytest -v
```

## 9.8 Validate Dependencies

``` powershell
python -m pip check
```

## 9.9 Compile Application Code

``` powershell
python -m compileall -q src tests
```

These commands validate the local development environment and
application artifacts. They do not independently deploy or activate AWS
infrastructure.

------------------------------------------------------------------------

# 10. AWS Infrastructure and Deployment

## 10.1 Deployment Region

The project uses the AWS Singapore region:

**Region:** `ap-southeast-1`

## 10.2 Existing AWS Infrastructure

The following AWS resources have been identified as existing
infrastructure in the project environment.

  ---------------------------------------------------------------------------------------
  Resource                            AWS identifier
  ----------------------------------- ---------------------------------------------------
  Kinesis Data Stream                 `live-market-anomaly-stream`

  DynamoDB table                      `live-market-anomaly-state`

  Firehose delivery stream            `live-market-anomaly-archive`

  S3 archive bucket                   `live-market-anomaly-366554472163-ap-southeast-1`
  ---------------------------------------------------------------------------------------

These identifiers describe the recorded infrastructure inventory.
Resource status and configuration should be revalidated before
deployment operations.

## 10.3 Application and Deployment Artifacts

The repository also contains the following application and
infrastructure artifacts.

  -----------------------------------------------------------------------
  Artifact                            Responsibility
  ----------------------------------- -----------------------------------
  Ingestion Lambda application        Kinesis decoding, validation, and
                                      DynamoDB processing

  Evaluation Lambda application       Candle evaluation and notification
                                      orchestration

  Ingestion deployment package        Ingestion code and dependencies

  Evaluation deployment package       Evaluation code and dependencies

  Lambda IAM policies                 Service-specific execution
                                      permissions

  Scheduler IAM policies              Scheduled invocation and DLQ
                                      permissions

  Kinesis event source mapping        Stream-to-Lambda integration
  configuration                       

  EventBridge Scheduler configuration Recurring evaluation invocation

  SNS topic configuration             Notification destination

  SQS DLQ configuration               Failed scheduled target-delivery
                                      handling

  Monitoring plan                     Metrics, alarms, and observability
                                      design

  Operations runbook                  Operational procedures and
                                      troubleshooting
  -----------------------------------------------------------------------

The presence of these artifacts does not prove that the corresponding
AWS resources exist or that their integrations are active.

## 10.4 Deployment Sequence

A controlled deployment should follow the dependency order below.

**Phase 1: Infrastructure verification**

-   Verify the AWS account and region.
-   Confirm existing resource identifiers.
-   Inspect Kinesis and DynamoDB configuration.
-   Inspect Firehose delivery settings.
-   Verify the S3 destination and security configuration.

**Phase 2: IAM configuration**

-   Create or verify Lambda execution roles.
-   Configure service-specific trust policies.
-   Attach the required resource-scoped permissions.
-   Configure the Scheduler execution role.
-   Configure the Firehose delivery role.

**Phase 3: Lambda deployment**

-   Build the ingestion deployment package.
-   Build the evaluation deployment package.
-   Verify package structure and imports.
-   Configure Lambda environment variables.
-   Deploy the respective Lambda functions.

**Phase 4: Stream integration**

-   Create or verify the Kinesis event source mapping.
-   Configure the starting position.
-   Enable `ReportBatchItemFailures`.
-   Review batch size and retry settings.
-   Confirm the event source mapping is operational.

**Phase 5: Evaluation integration**

-   Create or verify the SNS topic.
-   Configure the evaluation Lambda.
-   Configure EventBridge Scheduler.
-   Create or verify the SQS dead-letter queue.
-   Attach the required Scheduler execution permissions.

**Phase 6: Monitoring and operational readiness**

-   Configure CloudWatch log retention.
-   Create required CloudWatch alarms.
-   Verify Lambda execution metrics.
-   Verify Kinesis processing metrics.
-   Verify Firehose delivery metrics.
-   Test notification delivery.
-   Test scheduled invocation.
-   Validate failure-handling procedures.

**Phase 7: Controlled activation**

-   Keep triggers disabled during initial configuration.
-   Validate resource permissions and application settings.
-   Perform controlled integration tests.
-   Enable the event source mapping and recurring schedule after
    approval.
-   Verify successful end-to-end processing.

## 10.5 Deployment Safety Considerations

Deployment procedures must account for:

-   Existing AWS resource identifiers.
-   Dedicated IAM execution roles.
-   Pre-created Lambda log groups where required.
-   Kinesis event source mapping behavior.
-   `ReportBatchItemFailures` configuration.
-   Kinesis starting position.
-   Historical schema compatibility.
-   SNS topic ARN and publishing permissions.
-   SQS DLQ creation and Scheduler permissions.
-   Disabled event sources and schedules during initial configuration.
-   Explicit authorization before AWS resource changes or trigger
    activation.

Deployment must be treated as a controlled infrastructure change, not an
automatic consequence of having configuration files in the repository.

------------------------------------------------------------------------

# 11. Monitoring, Reliability and Cost Management

## 11.1 Operational Monitoring

Amazon CloudWatch provides the primary operational observability
mechanism.

Monitoring should cover both the application-processing and archival
paths.

### Application Processing Metrics

Recommended metrics include:

-   Lambda invocation count.
-   Lambda error count.
-   Lambda throttles.
-   Lambda execution duration.
-   DynamoDB read and write throttling.
-   Kinesis iterator age.
-   Kinesis incoming records.
-   Kinesis read throughput.
-   Duplicate trade count.
-   Invalid record count.
-   Late-arriving trade count.
-   Candle update conflicts.
-   Anomaly evaluation count.
-   Notification publishing failures.

### Archival Metrics

Recommended Firehose and S3 monitoring includes:

-   Firehose delivery success.
-   Delivery failures.
-   Delivery freshness.
-   S3 object creation.
-   Data delivery errors.
-   Error-output volume.
-   Archived record validation.

### Scheduled Evaluation Monitoring

Recommended monitoring includes:

-   Scheduler invocation attempts.
-   Scheduler target errors.
-   Scheduler throttling.
-   DLQ message count.
-   Evaluation Lambda errors.
-   Evaluation execution duration.
-   Notification failures.

The monitoring design should distinguish between a successful scheduled
invocation and successful completion of the Lambda's business logic.

## 11.2 Reliability Considerations

The architecture uses multiple AWS-managed services, but operational
reliability still depends on correct configuration and application-level
safeguards.

Key considerations include:

**Producer reliability**

WebSocket reconnection, retry handling, and exponential backoff help
recover from temporary connection failures.

**Stream reliability**

Kinesis provides buffering and record retention according to the
configured stream settings.

**Processing reliability**

Lambda retry behavior, partial batch failure reporting, and idempotent
application logic help manage transient processing failures.

**Database reliability**

DynamoDB conditional writes and transactions help protect the
consistency of shared market state.

**Archival reliability**

Firehose buffering and delivery error handling provide a separate
archival recovery path.

**Evaluation reliability**

Evaluation history, processing cursors, and conditional notification
claims help manage repeated evaluation attempts.

**Notification reliability**

At-least-once notification semantics mean duplicate notifications remain
possible and should be accounted for by downstream consumers.

## 11.3 Cost Considerations

Potential AWS cost contributors include:

  AWS service             Potential cost factors
  ----------------------- --------------------------------------------------
  Kinesis Data Streams    On-demand capacity, ingestion, and retrieval
  DynamoDB                Read/write consumption and stored data
  Data Firehose           Data ingestion and delivery
  S3                      Storage, requests, and lifecycle transitions
  Lambda                  Invocation count and execution duration
  EventBridge Scheduler   Schedule invocations
  SNS                     Message publication and delivery
  SQS                     Requests and message retention
  CloudWatch              Log ingestion, retention, alarms, and dashboards

### Cost Optimization

Recommended cost-control practices include:

-   Monitor Kinesis usage and capacity.
-   Avoid unnecessary Lambda invocations.
-   Use appropriate Firehose buffering.
-   Apply S3 lifecycle policies.
-   Configure explicit CloudWatch log retention.
-   Monitor DynamoDB request consumption.
-   Avoid excessive historical data retention.
-   Review AWS billing regularly.
-   Verify the current service pricing model before calculating monthly
    expenditure.

The detailed cost assumptions and calculation methodology are documented
in:

`infra/cost-estimate.md`

Actual expenditure depends on data volume, processing frequency, service
configuration, retention periods, and regional pricing.

------------------------------------------------------------------------

# 12. Limitations and Future Enhancements

The current implementation establishes a foundation for real-time
cryptocurrency market data processing.

Several extensions could further improve its scalability, analytical
capabilities, and operational maturity.

## 12.1 Current Implementation Boundaries

-   The market data source is limited to Binance public WebSocket
    streams.
-   The currently supported trading pairs are BTCUSDT, ETHUSDT, and
    SOLUSDT.
-   The application uses configurable statistical anomaly thresholds.
-   The event-time aggregation workflow uses a fixed five-minute
    allowed-lateness policy.
-   Candle and deduplication records use a 24-hour TTL configuration.
-   Notification delivery uses at-least-once semantics.
-   The complete deployed Lambda processing and scheduled evaluation
    integrations have not been established by the available verification
    evidence.
-   Genuine Binance record delivery to S3 has not been established by
    the synthetic archival test.

These boundaries should be considered when evaluating the current level
of deployment completeness.

## 12.2 Potential Future Enhancements

  -----------------------------------------------------------------------
  Enhancement             AWS technology          Expected benefit
  ----------------------- ----------------------- -----------------------
  Historical SQL          Amazon Athena           Query archived market
  analytics                                       records

  Schema management       AWS Glue Data Catalog   Improve data discovery
                                                  and schema governance

  Market dashboards       Amazon QuickSight       Visualize price and
                                                  volume trends

  Infrastructure as Code  AWS CloudFormation or   Automate infrastructure
                          AWS CDK                 deployment

  Centralized security    AWS Security Hub        Consolidate supported
  monitoring                                      security findings

  Threat detection        Amazon GuardDuty        Detect potential
                                                  threats in the AWS
                                                  environment

  Advanced monitoring     CloudWatch dashboards   Improve operational
                                                  visibility

  Distributed tracing     AWS X-Ray               Investigate application
                                                  latency and service
                                                  dependencies

  Data validation         AWS Glue Data Quality   Extend historical data
                                                  quality checks

  Multi-source ingestion  Additional exchange     Expand market coverage
                          APIs                    

  Historical backtesting  Athena and S3           Analyze historical
                                                  anomaly behavior

  Advanced anomaly        Statistical and machine Explore more
  detection               learning models         sophisticated detection
                                                  methods
  -----------------------------------------------------------------------

These enhancements are potential development directions rather than
claims about currently deployed infrastructure.

## 12.3 Future Architectural Direction

A future version could introduce a dedicated historical analytics layer.

For example:

``` mermaid
flowchart TD
    A["Binance WebSocket"]
    B["Python Producer"]
    C["Kinesis Data Streams"]
    D["Lambda Processing"]
    E["DynamoDB"]
    F["Data Firehose"]
    G["Amazon S3"]
    H["AWS Glue Data Catalog"]
    I["Amazon Athena"]
    J["Amazon QuickSight"]

    A --> B --> C
    C --> D --> E
    C --> F --> G
    G --> H --> I --> J
```

This extension would allow historical market records to be queried
independently of the real-time processing application.

It could also support analytical dashboards, historical comparisons,
data quality investigations, and longer-term anomaly trend analysis.

------------------------------------------------------------------------

# 13. Disclaimer

This project is developed for educational, engineering, research, and
portfolio demonstration purposes.

The application monitors cryptocurrency market data and identifies
potentially unusual market behavior using configurable statistical
methods.

It is not designed to:

-   Execute cryptocurrency trades.
-   Manage investment portfolios.
-   Provide financial or investment recommendations.
-   Guarantee the detection of all market anomalies.
-   Predict future market prices.
-   Guarantee the completeness or availability of external market data.

The Binance public WebSocket feed is used as the market data source.
Data availability, completeness, and continuity remain subject to the
provider's service conditions and network availability.

Anomaly detection results are technical signals generated by
configurable algorithms. They are not financial recommendations or
guarantees of future market behavior.

------------------------------------------------------------------------

# 14. Author

**GitHub:** [@bryanwork6099](https://github.com/bryanwork6099)

**Repository:** [AWS Live Market Anomaly
Tracker](https://github.com/bryanwork6099/AWS-Live-Market-Anomaly-Tracker)

**Project:** Real-Time Cryptocurrency Market Data Processing and Anomaly
Detection on AWS

**Primary technologies:** Python, Amazon Kinesis Data Streams, AWS
Lambda, Amazon DynamoDB, Amazon Data Firehose, Amazon S3, Amazon
EventBridge Scheduler, Amazon SNS, and Amazon SQS.

------------------------------------------------------------------------

# 15. Application Screenshots

The following screenshots provide a visual overview of the AWS Live
Market Anomaly Tracker dashboard and its main application views.

### Dashboard Overview

![Dashboard Overview - Screenshot
1](screenshots/dashboard-overview-01.png)

![Dashboard Overview - Screenshot
2](screenshots/dashboard-overview-02.png)

### Market Analysis

![Market Analysis](screenshots/market-analysis.png)

### Anomaly Detection

![Anomaly Detection](screenshots/anomaly-detection.png)

### System Health

![System Health](screenshots/system-health.png)

### Recent Activity

![Recent Activity](screenshots/recent-activity.png)
