# AWS Live Market Anomaly Tracker - Deployment and Security Procedures

## 1. Deployment Authorization and Safety

Before performing any AWS operation:

1. Confirm the AWS account ID and target region.
2. Confirm the active AWS identity using `aws sts get-caller-identity`.
3. Verify that the identity is authorized for the specific operation.
4. Review the exact resources and configuration changes involved.
5. Obtain explicit authorization before creating, modifying, enabling, or deleting AWS resources.
6. Preserve existing Kinesis, DynamoDB, Firehose, and S3 resources unless separately authorized to modify them.
7. Keep the Kinesis event source mapping disabled until integration testing and explicit authorization.
8. Keep the EventBridge schedule disabled until integration testing and explicit authorization.
9. Use only authorized credentials belonging to the operator.
10. Never use access keys belonging to another IAM user.

## 2. Local Application and Package Validation

### Application validation

Use the following commands and verification procedures:

```powershell
python -m pytest -v
python -m pip check
python -m compileall -q src tests
```

Review the application configuration and required environment variables.

Verify the following application behavior:

- The producer emits the canonical market event schema.
- Ingestion validation rejects malformed events.
- Transient storage failures produce the expected partial batch failure response.
- Evaluation logic handles duplicate and concurrent processing safely.
- Application errors do not expose credentials or sensitive configuration.

### Deployment package validation

Build separate ingestion and evaluation Lambda deployment packages.

For each package:

1. Confirm that the required application modules are included.
2. Confirm that the required Python dependencies are included.
3. Verify compatible and pinned dependency versions.
4. Confirm that `.env` files, AWS credentials, private keys, and unrelated development files are excluded.
5. Extract the ZIP into an isolated verification directory.
6. Import the handler from the extracted package.
7. Confirm that the configured handler is callable.
8. Confirm that ZIP paths use the expected package-root structure.
9. Calculate and record the package checksum for deployment integrity verification.

The configured package paths are relative to the repository root:

- `ingestion-lambda.zip`
- `evaluation-lambda.zip`

## 3. Existing AWS Infrastructure Validation

### Kinesis Data Streams

Validate the following configuration:

- Stream name and ARN.
- AWS region.
- Capacity mode and applicable pricing configuration.
- Stream retention settings.
- Encryption configuration.
- Producer publishing permissions and behavior.
- Record retrieval using an authorized consumer.
- Incoming record volume, throttling, and iterator age.

Confirm that the producer publishes events using the current canonical market event schema.

### DynamoDB

Validate the following configuration:

- Table name and ARN.
- Partition key and sort key definitions.
- Billing mode.
- Encryption and point-in-time recovery requirements.
- TTL configuration and expiration behavior.
- Application access patterns against the table key design.
- Conditional writes and transactional operations.
- Read/write capacity, throttling, and request errors.

Confirm that application queries and writes use the intended partition and sort key patterns.

### Firehose and S3

Validate the Firehose delivery configuration:

- Delivery stream name and ARN.
- Kinesis source stream and delivery role.
- Destination bucket and prefix configuration.
- Buffering size and interval.
- GZIP compression and record-delivery format.
- CloudWatch delivery logging configuration.

Validate the S3 destination:

- Block Public Access settings.
- Bucket ownership controls.
- Server-side encryption configuration.
- Versioning and lifecycle configuration.

For archival verification:

1. Retrieve an archived S3 object.
2. Decompress the object.
3. Validate the JSON records contained in it.
4. Verify genuine Binance records in the S3 archive using records with known corresponding Kinesis ingestion activity.
5. Distinguish synthetic test records from genuine exchange events when interpreting archival evidence.
6. Review Firehose delivery metrics and error output.

A synthetic smoke-test object verifies the test delivery path. It must not be treated as proof that genuine Binance market records have been archived successfully.

## 4. Ingestion Lambda Configuration

### Execution role

Use a dedicated ingestion Lambda execution role.

The role configuration requires:

- Trust policy: `infra/iam/lambda-trust-policy.json`
- DynamoDB policy: `infra/iam/ingestion-dynamodb-policy.json`
- Kinesis policy: `infra/iam/kinesis-read-policy.json`
- Logging policy: `infra/iam/ingestion-logging-policy.json`

Restrict permissions to the required resources and actions.

Do not grant unnecessary S3, SNS, or evaluation permissions.

Create the CloudWatch log group before deployment because the current logging policy does not include `logs:CreateLogGroup`.

### Function configuration

Use the following function configuration:

| Setting | Value |
|---|---|
| Function name | `live-market-anomaly-ingestion` |
| Runtime | `python3.15` |
| Architecture | `x86_64` |
| Handler | `src.processing.lambda_function.lambda_handler` |
| Package | `ingestion-lambda.zip` |
| Memory | 256 MB |
| Timeout | 30 seconds |
| DynamoDB table | `live-market-anomaly-state` |

Configure the `DYNAMODB_TABLE_NAME` environment variable.

Allow the Lambda runtime to supply reserved environment variables such as `AWS_REGION`.

Verify the execution role ARN and confirm that logging works without exposing credentials or sensitive market payloads.

### Kinesis event source mapping

Configure the mapping with the following requirements:

| Setting | Configuration |
|---|---|
| Source type | Kinesis |
| Stream | `live-market-anomaly-stream` |
| Starting position | `LATEST` |
| Batch size | 100 |
| Maximum batching window | 5 seconds |
| Function response type | `ReportBatchItemFailures` |
| Parallelization factor | 1 |
| Initial mapping state | Disabled |

Use the exact Kinesis stream ARN.

Review retry and record-age handling settings.

The `ReportBatchItemFailures` setting is required for the ingestion handler's partial batch failure response to be processed as intended.

The `LATEST` starting position avoids automatically replaying older records that may not satisfy the current canonical event schema.

Verify the complete mapping configuration before activation. Enabling the mapping requires successful integration testing and explicit authorization.

## 5. Evaluation Lambda Configuration

### Execution role

Use a dedicated evaluation Lambda execution role.

The role configuration requires:

- Trust policy: `infra/iam/lambda-trust-policy.json`
- DynamoDB policy: `infra/iam/dynamodb-state-policy.json`
- Logging policy: `infra/iam/evaluation-logging-policy.json`
- Conditional SNS policy: `infra/iam/sns-publish-policy.json`

Attach SNS publishing permission only after verifying the actual SNS topic ARN.

Scope SNS permission to the intended topic.

Do not grant Kinesis read or S3 write permissions unless a documented application requirement exists.

Create the CloudWatch log group before deployment because the current logging policy does not include `logs:CreateLogGroup`.

### Function configuration

Use the following function configuration:

| Setting | Value |
|---|---|
| Function name | `live-market-anomaly-evaluation` |
| Runtime | `python3.15` |
| Architecture | `x86_64` |
| Handler | `src.processing.evaluation_handler.lambda_handler` |
| Package | `evaluation-lambda.zip` |
| Memory | 256 MB |
| Timeout | 120 seconds |
| Reserved concurrency | 1 |
| DynamoDB table | `live-market-anomaly-state` |

Configure the following environment variables:

| Variable | Configuration |
|---|---|
| `DYNAMODB_TABLE_NAME` | `live-market-anomaly-state` |
| `MARKET_SYMBOLS` | `BTCUSDT,ETHUSDT,SOLUSDT` |
| `PRICE_CHANGE_THRESHOLD_PERCENT` | `3.0` |
| `Z_SCORE_THRESHOLD` | `3.0` |
| `VOLUME_ANOMALY_MULTIPLIER` | `3.0` |
| `MINIMUM_HISTORY_POINTS` | `5` |
| `ANOMALY_WINDOW_MINUTES` | `5` |
| `SNS_TOPIC_ARN` | Verified SNS topic ARN when notifications are configured |

Verify the execution role and logging configuration.

Test evaluation using controlled market data.

Validate:

- Candle selection and evaluation cursor behavior.
- Conditional notification claims.
- Concurrent invocation handling.
- Notification recovery after a failed publish or interrupted execution.
- Evaluation behavior when SNS is not configured.

Notification delivery is at-least-once. A failure after SNS accepts a message but before the application records it as sent can result in duplicate notifications.

## 6. SNS Notification Configuration

Configure the intended standard SNS topic.

The topic configuration uses:

- Topic name: `live-market-anomaly-alerts`
- Region: `ap-southeast-1`
- Publisher: `live-market-anomaly-evaluation`
- Required permission: `sns:Publish`

Apply the following procedures:

1. Create the intended standard SNS topic after authorization.
2. Verify the topic ARN and region.
3. Decide whether the topic requires a customer-managed KMS key or another supported encryption configuration.
4. Document the encryption decision.
5. Configure the evaluation execution role's `sns:Publish` permission.
6. Scope publishing permission to the verified topic ARN.
7. Configure confirmed subscriptions for intended recipients.
8. Verify subscription protocols and endpoint confirmation.
9. Test notification delivery using controlled anomaly data.
10. Confirm that notifications do not expose credentials or sensitive operational information.
11. Verify behavior when the topic ARN is absent or invalid.
12. Account for possible duplicate notification delivery.

Do not assume that SNS encryption is configured merely because the topic configuration references an encryption option.

Only confirmed notification recipients should be configured as subscriptions.

## 7. EventBridge Scheduler and SQS Dead-Letter Queue

### SQS dead-letter queue

The dedicated queue configuration is:

| Setting | Value |
|---|---|
| Queue name | `live-market-anomaly-evaluation-dlq` |
| Queue type | Standard |
| Region | `ap-southeast-1` |
| Encryption | SQS-managed encryption |
| Message retention | 14 days |
| Visibility timeout | 60 seconds |
| Long polling | 20 seconds |
| Maximum message size | 262144 bytes |
| Public access | Disabled |

Validate the queue name, ARN, and region.

Configure the queue as the Scheduler target's dead-letter queue.

Confirm that the Scheduler execution role has `sqs:SendMessage` permission scoped to this queue.

### Scheduler execution role

Use a separate Scheduler execution role.

The role requires:

- Trust policy: `infra/iam/scheduler-trust-policy.json`
- Permission policy: `infra/iam/scheduler-invoke-policy.json`

The role must trust `scheduler.amazonaws.com`.

Scope permissions as follows:

- `lambda:InvokeFunction` for the intended evaluation Lambda.
- `sqs:SendMessage` for the dedicated evaluation DLQ.

Verify both resource ARNs before attaching the policy.

Avoid broad Lambda invocation or SQS permissions.

### Schedule configuration

Use the following schedule configuration:

| Setting | Value |
|---|---|
| Schedule name | `live-market-anomaly-evaluation-schedule` |
| Schedule expression | `rate(5 minutes)` |
| Time zone | UTC |
| Flexible time window | OFF |
| Target | `live-market-anomaly-evaluation` |
| Execution role | `LiveMarketSchedulerExecutionRole` |
| Maximum event age | 3600 seconds |
| Maximum retry attempts | 3 |
| Dead-letter queue | `live-market-anomaly-evaluation-dlq` |
| Initial schedule state | Disabled |

Verify the target ARN, role ARN, retry policy, and DLQ configuration.

Test the target invocation separately before enabling the schedule.

A Scheduler DLQ message indicates that target delivery exhausted its configured retry behavior. It does not, by itself, prove that no evaluation occurred.

Schedule activation requires explicit authorization.

## 8. IAM and Application Security Validation

Validate all final IAM policy documents using AWS IAM Access Analyzer.

Review the following security requirements:

- Verify every trust policy's service principal and assume-role action.
- Confirm that ingestion, evaluation, and Scheduler roles are separate.
- Confirm that each role has only the permissions required for its function.
- Confirm that no unnecessary wildcard resource permissions exist.
- Do not add `dynamodb:TransactWriteItems`; DynamoDB transaction authorization uses the applicable underlying item actions.
- Use standard Kinesis polling permissions unless enhanced fan-out is explicitly selected.
- Avoid granting `kinesis:SubscribeToShard` when it is not required by the selected consumer configuration.
- Verify CloudWatch logging permissions and pre-created log groups.
- Verify that no AWS credentials or secrets are embedded in source files or deployment packages.
- Confirm `.env` and other sensitive local files are excluded from Git.
- Review dependency versions and vulnerability findings.
- Verify S3 public access blocking, ownership controls, encryption, and lifecycle rules.
- Verify SNS encryption configuration.
- Review application logs for accidental disclosure of sensitive data.

## 9. End-to-End Integration Test Procedures

Use controlled test events before processing live market data.

### Producer and Kinesis

1. Start the market-data producer using the approved AWS identity.
2. Verify the WebSocket connection and subscription.
3. Confirm canonical event fields and timestamp formats.
4. Confirm Kinesis accepts the published records.
5. Verify symbol-based partition keys.
6. Test producer reconnection and retry behavior.

### Ingestion and DynamoDB

1. Verify that the ingestion Lambda receives Kinesis records.
2. Confirm valid events are decoded and validated.
3. Confirm invalid events are logged and acknowledged.
4. Confirm duplicate trades do not create duplicate state.
5. Confirm late-arriving events follow the configured lateness rules.
6. Confirm DynamoDB trade and candle records are written correctly.
7. Simulate a retryable storage failure.
8. Confirm the corresponding sequence number appears in `batchItemFailures`.
9. Verify the event source mapping handles partial batch failures correctly.

### Evaluation and notifications

1. Create controlled mature candle data.
2. Invoke the evaluation Lambda with a controlled event.
3. Verify historical observations and anomaly calculations.
4. Test normal and anomalous market conditions.
5. Verify evaluation state and cursor behavior.
6. Verify SNS publishing and subscription delivery.
7. Test notification claim recovery and duplicate-delivery scenarios.

### Scheduler and archival

1. Verify the Scheduler can invoke the intended evaluator.
2. Test configured retry behavior.
3. Test failed target delivery and DLQ handling.
4. Confirm Firehose independently archives Kinesis records.
5. Verify genuine Binance records in S3.
6. Compare known Kinesis records with archived records where practical.
7. Verify decompression and JSON parsing.
8. Confirm CloudWatch logs and service metrics reflect the test activity.

Kinesis ingestion, Lambda processing, DynamoDB state updates, Firehose archival, scheduled evaluation, and SNS delivery are separate operations. Validate each path independently before treating the overall architecture as operational.

## 10. Monitoring and Cost Controls

### CloudWatch monitoring

Review the following service metrics:

| Service | Monitoring areas |
|---|---|
| Kinesis | Incoming records, incoming bytes, iterator age, read throttling |
| Lambda | Invocations, duration, errors, throttles, concurrency |
| DynamoDB | Consumed capacity, throttling, request errors |
| Firehose | Delivery success, delivery freshness, delivery failures |
| Scheduler | Invocation attempts and target errors |
| SNS | Publication and delivery metrics where supported by the subscription protocol |
| SQS | Queue depth, message age, DLQ activity |

Configure alarms using thresholds appropriate to measured workload behavior.

Verify metric namespaces, names, dimensions, and statistic selection.

Configure log retention and avoid logging full market payloads unless operationally necessary.

Review dashboard and custom metric costs.

### AWS cost controls

Review the following cost factors:

- Kinesis capacity mode and applicable pricing.
- DynamoDB billing mode.
- Firehose ingestion and delivery volume.
- S3 storage, requests, lifecycle transitions, and retrieval.
- Lambda invocation and actual execution-duration costs.
- Scheduler invocation and retry activity.
- SNS and SQS usage.
- CloudWatch log ingestion, storage, alarms, and dashboards.
- Applicable data transfer charges.

Use Cost Explorer and the AWS Pricing Calculator for cost analysis.

Configure budgets or billing alerts only with explicit authorization.

Budget notifications are alerts, not automatic spending limits.

## 11. Rollback and Recovery Procedures

### Ingestion processing

Document and validate the following recovery operations:

- Disable the Kinesis event source mapping.
- Verify the mapping state.
- Restore a previous Lambda function version.
- Identify records that fail repeatedly.
- Review Kinesis retention before attempting replay.
- Use a deliberate replay strategy when historical schemas differ from the current schema.

### Evaluation and scheduling

Document and validate:

- How to disable the EventBridge schedule.
- How to restore a previous evaluation Lambda version.
- How to inspect and recover DLQ messages.
- How to identify target delivery failures before redriving messages.
- How to reprocess evaluation state safely.
- How to account for possible duplicate SNS notifications during recovery.

### Resource shutdown

Before shutting down project resources:

1. Identify project-owned resources.
2. Disable recurring schedules and event source mappings first.
3. Stop the producer when ingestion is no longer required.
4. Review Kinesis, Firehose, DynamoDB, and S3 retention implications.
5. Preserve required evidence and data before deleting resources.
6. Obtain explicit authorization before deleting or modifying AWS resources.

## 12. Operational Evidence and Configuration Records

For each deployment or operational change, record:

- AWS account ID and region.
- Authorized operator identity.
- Resource name and ARN.
- Relevant configuration values.
- Lambda package checksum and deployed version.
- IAM role and policy ARNs.
- Event source mapping UUID and configuration.
- Scheduler name, target ARN, and execution role ARN.
- SNS topic ARN and subscription configuration.
- SQS queue ARN and retention configuration.
- Relevant CloudWatch log groups and metric dimensions.
- Test inputs, expected behavior, and observed results.
- Any errors, corrective actions, and rollback operations.

Do not record access keys, secret values, passwords, private keys, or other credentials in operational evidence.

## 13. Deployment Safety Requirements

Deployment operations must preserve the following controls:

1. AWS resource creation and modification require explicit authorization.
2. Event source mappings and schedules must remain disabled until their configurations and integration behavior have been reviewed.
3. IAM permissions must be scoped to the required services and resources.
4. Synthetic test records must be distinguished from genuine exchange data.
5. Local unit tests and package-import checks must not be represented as proof of live AWS integration.
6. Kinesis ingestion, Lambda processing, DynamoDB state updates, Firehose archival, scheduled evaluation, and SNS delivery must be validated as distinct operations.
7. At-least-once notification behavior must be considered during retries and recovery.
8. Resource shutdown and deletion must account for data retention and project ownership.

**Authorization requirement:** No AWS deployment, resource modification, trigger activation, budget configuration, or resource deletion may be performed without explicit authorization.