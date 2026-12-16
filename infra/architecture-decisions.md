# AWS Live Market Anomaly Tracker - Architecture Decision Records

## 1. Purpose

This document records the major architectural decisions governing the AWS Live Market Anomaly Tracker.

It explains the reasoning, trade-offs, security considerations, and operational implications behind the selected services and processing patterns.

The application is a market-data ingestion and anomaly-detection platform. It does not execute trades or provide automated investment decisions.

## 2. Architecture Decision Summary

| Area | Decision |
|---|---|
| Market data source | Binance public market WebSocket |
| Ingestion language | Python |
| Streaming service | Amazon Kinesis Data Streams |
| Stream capacity mode | On-demand |
| Stream processing | AWS Lambda |
| State storage | Amazon DynamoDB |
| Archive delivery | Amazon Data Firehose |
| Archive destination | Amazon S3 |
| Anomaly evaluation | Separate Lambda function |
| Evaluation schedule | EventBridge Scheduler |
| Notifications | Amazon SNS |
| Failed scheduled invocations | Amazon SQS DLQ |
| Infrastructure region | ap-southeast-1 |
| Deployment packaging | Separate Lambda ZIP packages |

## 3. ADR-001: Binance Public WebSocket as Market Data Source

### Context

The application requires a continuous source of public cryptocurrency market trade events.

### Decision

Use Binance public WebSocket market streams for BTCUSDT, ETHUSDT, and SOLUSDT.

### Rationale

- Provides continuously updated public market events.
- Avoids the need for authenticated trading credentials.
- Supports multiple market symbols.
- Enables a realistic streaming ingestion workflow.

### Trade-offs

- Depends on external network connectivity.
- WebSocket interruptions require reconnect handling.
- Exchange availability and message formats are outside the application's control.
- The source is not intended to provide guaranteed delivery of every market event.

## 4. ADR-002: Amazon Kinesis Data Streams for Ingestion Buffering

### Context

The application needs a managed streaming service between the producer and downstream consumers.

### Decision

Use Amazon Kinesis Data Streams in on-demand capacity mode.

Stream:

`live-market-anomaly-stream`

### Rationale

- Decouples the producer from downstream consumers.
- Supports independent consumer processing.
- Provides temporary retention for replay and recovery.
- Integrates directly with Lambda event source mappings.
- On-demand capacity reduces the need for manual shard-capacity planning.

### Trade-offs

- Retention is finite.
- Records can expire if consumers do not process them in time.
- Consumer lag must be monitored.
- On-demand usage still incurs AWS costs.

## 5. ADR-003: Canonical Market Event Schema

### Context

The ingestion and evaluation components need a consistent representation of market events.

### Decision

Normalize incoming Binance trade messages into a canonical JSON structure.

The current producer schema includes:

- `event_type`
- `symbol`
- `price`
- `quantity`
- `trade_id`
- `trade_time`
- `exchange_event_time`
- `ingestion_time`
- `source`

### Rationale

- Provides a predictable contract between components.
- Preserves exchange event time separately from ingestion time.
- Uses string representations for trade identifiers and decimal market values where appropriate.
- Supports validation before storage.

### Trade-offs

- Schema changes require coordinated producer and consumer updates.
- Historical records created under an older schema may not satisfy current validation.
- Strict validation may reject malformed or outdated events.

### Compatibility Rule

The ingestion handler requires the canonical schema.

Do not weaken validation merely to accept historical records created under an earlier schema. Use an explicit migration or replay process if historical compatibility becomes necessary.

## 6. ADR-004: Separate Ingestion and Evaluation Lambda Functions

### Context

Ingestion and anomaly evaluation have different processing responsibilities and execution patterns.

### Decision

Use separate Lambda functions:

- `live-market-anomaly-ingestion`
- `live-market-anomaly-evaluation`

### Rationale

- Separates high-frequency ingestion from scheduled evaluation.
- Allows independent configuration and scaling.
- Supports separate least-privilege IAM roles.
- Makes failures easier to isolate.
- Prevents evaluation workloads from unnecessarily blocking ingestion.

### Trade-offs

- Requires separate deployment configuration.
- Requires separate execution roles and logging.
- Introduces coordination through DynamoDB state.

## 7. ADR-005: DynamoDB for Market and Evaluation State

### Context

The application requires managed persistence for processed market state, evaluation history, and processing cursor state.

### Decision

Use Amazon DynamoDB:

`live-market-anomaly-state`

### Rationale

- Managed key-value and document storage.
- Integrates with Lambda.
- Supports conditional writes and transactional operations.
- Supports the state-management requirements of the application.

### Trade-offs

- Access patterns must be designed around partition and sort keys.
- Query efficiency depends on the data model.
- Conditional operations require careful retry and concurrency handling.
- Storage and request costs increase with workload.

## 8. ADR-006: Firehose and S3 for Market Data Archival

### Context

Kinesis retention is finite. The application needs a separate archive for longer-term data retention and future analysis.

### Decision

Use Amazon Data Firehose to deliver Kinesis records to Amazon S3.

Resource identifiers:

- Delivery stream: `live-market-anomaly-archive`
- S3 bucket: `live-market-anomaly-366554472163-ap-southeast-1`

### Rationale

- Separates archival from real-time processing.
- Provides managed delivery and buffering.
- Stores data independently of Kinesis retention.
- Supports analytical workflows.

### Trade-offs

- Delivery is buffered rather than necessarily immediate.
- Delivery freshness and failures require monitoring.
- S3 storage and request costs must be managed.
- Successful Firehose configuration does not prove every source record has been archived.

## 9. ADR-007: Scheduled Evaluation of Mature Candles

### Context

Anomaly evaluation requires sufficiently mature market candles and a history of previous observations.

### Decision

Use a separate evaluation Lambda invoked by EventBridge Scheduler every five minutes.

Schedule expression:

`rate(5 minutes)`

### Rationale

- Avoids running evaluation for every incoming trade.
- Allows the application to wait for candle maturity.
- Supports periodic catch-up processing.
- Separates evaluation frequency from ingestion frequency.

### Trade-offs

- Evaluation is not instantaneous.
- Scheduling introduces processing latency.
- Scheduler failures require retries and dead-letter handling.
- The evaluation cursor must be managed carefully to prevent skipped work.

## 10. ADR-008: Partial Batch Failure Reporting for Kinesis

### Context

A storage failure affecting one Kinesis record should not unnecessarily require successful records in the same batch to be reprocessed.

### Decision

Use the Kinesis Lambda event source mapping response type:

`ReportBatchItemFailures`

The ingestion handler returns failed sequence numbers through `batchItemFailures`.

### Rationale

- Supports record-level retry reporting.
- Reduces unnecessary reprocessing of successful records.
- Improves failure isolation within a batch.

### Trade-offs

- Event source mapping configuration must enable the response type.
- Incorrect sequence-number reporting can cause unexpected retry behavior.
- Retries can still produce duplicate processing attempts.

## 11. ADR-009: Strict Event Validation and Acknowledgement of Invalid Records

### Context

Malformed records should not repeatedly block valid stream processing.

### Decision

Validate required fields, timestamps, identifiers, and positive finite price and quantity values before storage.

Invalid records are logged and acknowledged. Storage failures are reported as retryable batch item failures.

### Rationale

- Separates invalid input from transient infrastructure failures.
- Prevents known-invalid records from repeatedly retrying.
- Preserves retry behavior for storage problems.

### Trade-offs

- Invalid records are not automatically repaired.
- Acknowledged invalid records require appropriate logging and monitoring.
- Schema changes must be deliberate and tested.

## 12. ADR-010: At-Least-Once Notification Delivery

### Context

The evaluation process must avoid losing notification state during concurrent invocations and failures.

### Decision

Use DynamoDB notification state, conditional claims, and a lease mechanism before publishing to SNS.

### Rationale

- Reduces concurrent duplicate publishing.
- Allows recovery from abandoned notification claims.
- Separates evaluation state from notification delivery state.

### Trade-offs

- Delivery is at-least-once, not exactly-once.
- A crash after SNS accepts a message but before DynamoDB records it as sent can cause a duplicate.
- Consumers and recipients should tolerate duplicate notifications.

## 13. ADR-011: Separate IAM Execution Roles

### Context

The ingestion, evaluation, and scheduling components require different AWS permissions.

### Decision

Use separate roles for:

- Ingestion Lambda.
- Evaluation Lambda.
- EventBridge Scheduler.

### Rationale

- Supports least-privilege access.
- Limits the impact of compromised components.
- Keeps service trust policies separate from permission policies.
- Simplifies permission auditing.

### Trade-offs

- More IAM resources to maintain.
- Deployment must create and configure each role correctly.
- Resource ARNs must be verified before permissions are attached.

## 14. ADR-012: Separate Lambda Deployment Packages

### Context

The two Lambda functions have different entry points and processing responsibilities.

### Decision

Build independent deployment packages:

- `ingestion-lambda.zip`
- `evaluation-lambda.zip`

### Rationale

- Keeps deployment artifacts independent.
- Avoids shipping unnecessary application modules.
- Supports separate handler imports and package verification.
- Makes deployment failures easier to isolate.

### Trade-offs

- Dependency versions must remain compatible.
- Package creation and verification must be repeated when dependencies change.
- Native dependencies, if introduced, must be built for a compatible Lambda environment.

## 15. Security and Operational Principles

The architecture follows these principles:

1. Least-privilege IAM permissions.
2. Separate service trust and permission policies.
3. Encryption for supported storage and streaming services.
4. Strict input validation.
5. No embedded AWS credentials.
6. Separate ingestion and evaluation responsibilities.
7. Controlled retry and recovery behavior.
8. Explicit deployment approval.
9. Monitoring of processing failures and delays.
10. Preservation of evidence during incident investigation.

## 16. Deployment and Integration Boundaries

The architecture separates application code, AWS infrastructure, and deployment configuration.

### Application components

- The Binance producer normalizes public trade events and publishes them to Kinesis.
- The ingestion Lambda validates stream records and stores market state in DynamoDB.
- The evaluation Lambda processes mature market candles and manages anomaly notification state.
- The evaluation process publishes notifications through SNS.

### AWS infrastructure components

- Kinesis Data Streams provides the shared market event stream.
- The Kinesis event source mapping connects the stream to the ingestion Lambda.
- Firehose independently consumes the stream and delivers archive records to S3.
- DynamoDB stores market and evaluation state.
- EventBridge Scheduler invokes the evaluation Lambda.
- SQS provides a dead-letter destination for failed scheduled target deliveries.
- CloudWatch provides service metrics and application logs.

### Integration requirements

- The producer and ingestion handler must use the same canonical event schema.
- The ingestion Lambda requires Kinesis read, DynamoDB, and CloudWatch logging permissions.
- The evaluation Lambda requires DynamoDB, CloudWatch logging, and SNS publishing permissions when notifications are configured.
- The Scheduler execution role requires permission to invoke the evaluator and send failed target deliveries to the configured DLQ.
- The Kinesis event source mapping must enable `ReportBatchItemFailures` to process the handler's partial batch response.
- The event source mapping must use the intended starting position and replay strategy.
- Log groups and required AWS resources must exist before dependent deployment operations.
- Resource ARNs must be verified before attaching resource-scoped IAM policies.

The Firehose archive path and Lambda processing path are independent consumers of the same Kinesis stream. Their delivery and processing behavior must be validated separately.

Local unit tests and package-import checks do not independently establish successful live AWS integration. A synthetic S3 smoke-test record is not evidence that genuine Binance market records have been archived.

## 17. Architecture Decision Maintenance

Document significant architecture changes using the following structure:

1. **Context:** Describe the technical problem or requirement.
2. **Decision:** State the selected architecture or implementation approach.
3. **Alternatives:** Identify relevant alternatives and why they were not selected.
4. **Rationale:** Explain the technical reasoning.
5. **Consequences:** Record security, reliability, performance, operational, and cost implications.
6. **Validation:** Identify the tests, evidence, and integration checks relevant to the decision.

Examples of architectural changes that warrant a decision record include:

- Introducing additional market data sources.
- Adding a new event schema version.
- Changing the anomaly detection model.
- Changing DynamoDB access patterns.
- Introducing a dedicated analytics platform.
- Adding a new notification channel.
- Changing the scheduling or retry strategy.