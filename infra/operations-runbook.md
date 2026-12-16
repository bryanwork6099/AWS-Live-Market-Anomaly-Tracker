# AWS Live Market Anomaly Tracker - Operations Runbook

## 1. Purpose

This runbook defines operational checks, troubleshooting procedures, and recovery practices for the AWS Live Market Anomaly Tracker.

The application monitors public cryptocurrency market data. It is an anomaly detection and notification system, not an automated trading system.

Procedures involving Lambda, EventBridge Scheduler, SNS, and SQS apply when the corresponding AWS resources are provisioned and configured. Follow the deployment configuration and authorization requirements before operating those components.

## 2. Architecture Overview

The reference processing architecture consists of:

1. Binance public WebSocket provides market trade events.
2. The local producer normalizes events and publishes them to Kinesis Data Streams.
3. Kinesis provides the shared event stream to two independent consumers:
   - An ingestion Lambda through a Kinesis event source mapping.
   - Amazon Data Firehose for S3 archival.
4. The ingestion Lambda validates events and stores trade state in DynamoDB.
5. The evaluation Lambda processes mature market candles stored in DynamoDB.
6. SNS distributes anomaly notifications.
7. EventBridge Scheduler invokes the evaluation Lambda periodically.
8. SQS receives failed scheduled target deliveries through the Scheduler dead-letter configuration.

Firehose archival is independent of Lambda processing. A failure in one consumer does not automatically mean the other consumer has failed.

## 3. Operational Safety Rules

- Confirm the AWS account, region, and active identity before running AWS commands.
- Use only an authorized AWS identity.
- Do not expose access keys, secret keys, session tokens, or sensitive event payloads.
- Do not delete, purge, or replay production data during initial diagnosis.
- Do not enable disabled triggers without explicit authorization.
- Preserve evidence before attempting recovery.
- Distinguish a confirmed failure from missing or delayed telemetry.
- Review possible duplicate notification effects before replaying events.
- Do not assume historical Kinesis records match the current event schema.
- Preserve unrelated AWS resources and confirm ownership before cleanup.
- Avoid modifying DynamoDB state manually unless the application data model and recovery implications are understood.

## 4. Initial Health Checks

Set the expected region and AWS CLI profile:

```powershell
$Region = "ap-southeast-1"
$Profile = "default"
```

Confirm the active identity:

```powershell
aws sts get-caller-identity --profile $Profile
```

Check Kinesis:

```powershell
aws kinesis describe-stream-summary `
    --stream-name live-market-anomaly-stream `
    --region $Region `
    --profile $Profile
```

Check DynamoDB:

```powershell
aws dynamodb describe-table `
    --table-name live-market-anomaly-state `
    --region $Region `
    --profile $Profile
```

Check Firehose:

```powershell
aws firehose describe-delivery-stream `
    --delivery-stream-name live-market-anomaly-archive `
    --region $Region `
    --profile $Profile
```

Check Lambda functions:

```powershell
aws lambda list-functions `
    --region $Region `
    --profile $Profile `
    --query "Functions[?starts_with(FunctionName, 'live-market-anomaly-')].[FunctionName,State,LastUpdateStatus]" `
    --output table
```

A successful command confirms that the corresponding API request succeeded. It does not, by itself, prove end-to-end processing.

## 5. Binance Producer or Ingestion Interruption

### Symptoms

- Producer disconnects from Binance.
- No new Kinesis records arrive.
- Kinesis incoming-record metrics remain absent or unexpectedly low.
- Market data timestamps stop advancing.

### Investigation

1. Check producer process and application logs.
2. Confirm public WebSocket connectivity.
3. Confirm the configured Kinesis stream name.
4. Confirm AWS identity and region.
5. Check producer publishing errors and retry behavior.
6. Inspect Kinesis incoming-record metrics.

### Recovery

1. Restore the producer's WebSocket connection.
2. Verify the producer is publishing the current canonical event schema.
3. Confirm Kinesis receives new records.
4. Verify timestamps and symbols in a small sample.
5. Monitor ingestion stability before considering the incident resolved.

Do not assume historical records will be processed automatically after a restart. Kinesis retention and event source mapping starting position affect replay behavior.

Configure the Kinesis event source mapping with `LATEST` to avoid automatically processing older records that do not conform to the current canonical event schema. Do not change its starting position without a deliberate replay or migration plan.

## 6. Kinesis to Ingestion Lambda Failure

### Symptoms

- Kinesis records arrive but DynamoDB state does not advance.
- Lambda invocation errors increase.
- Lambda throttling occurs.
- Kinesis iterator age increases.

### Investigation

Inspect the ingestion Lambda log group:

```powershell
aws logs describe-log-streams `
    --log-group-name "/aws/lambda/live-market-anomaly-ingestion" `
    --order-by LastEventTime `
    --descending `
    --limit 5 `
    --region $Region `
    --profile $Profile
```

Check the event source mapping:

```powershell
aws lambda list-event-source-mappings `
    --function-name live-market-anomaly-ingestion `
    --region $Region `
    --profile $Profile
```

Review:

- Mapping state and state transition reason.
- Kinesis permissions on the ingestion role.
- DynamoDB permissions.
- Handler errors.
- Batch failure responses.
- Whether `ReportBatchItemFailures` is configured.
- Whether the mapping is intentionally disabled.

### Recovery

1. Identify whether the error is caused by invalid input, permissions, throttling, or storage failure.
2. Correct the underlying cause.
3. Verify the event source mapping configuration.
4. Monitor Lambda errors and Kinesis iterator age.
5. Confirm valid events reach DynamoDB.

Invalid records are intentionally acknowledged by the current handler. Storage failures are returned as retryable batch item failures when partial batch reporting is enabled.

Do not enable a disabled event source mapping until integration testing and explicit authorization are complete.

## 7. DynamoDB Storage Issues

### Symptoms

- Ingestion Lambda reports storage errors.
- Expected trade state is missing.
- Evaluation Lambda cannot retrieve market history.
- Conditional writes or transaction operations fail.

### Investigation

Check table status:

```powershell
aws dynamodb describe-table `
    --table-name live-market-anomaly-state `
    --region $Region `
    --profile $Profile
```

Review:

- Table availability.
- Partition and sort key expectations.
- IAM permissions.
- Conditional write failures.
- Throttling and capacity metrics.
- Application logs for the affected operation.

### Recovery

1. Determine whether the problem is an IAM, schema, throttling, or application issue.
2. Avoid manually editing state records until the expected data model is understood.
3. Correct the underlying issue.
4. Re-test writes and reads using controlled data.
5. Confirm subsequent processing resumes.

Do not delete the state table as a troubleshooting shortcut.

## 8. Firehose or S3 Archive Failure

### Symptoms

- Firehose delivery errors increase.
- New S3 archive objects stop appearing.
- Delivery latency increases.
- S3 access or encryption errors occur.

### Investigation

Inspect Firehose configuration and status:

```powershell
aws firehose describe-delivery-stream `
    --delivery-stream-name live-market-anomaly-archive `
    --region $Region `
    --profile $Profile
```

Review:

- Delivery stream status.
- Source Kinesis stream.
- Destination bucket and prefix.
- Firehose delivery metrics.
- Firehose CloudWatch logs, if configured.
- S3 bucket access and encryption configuration.

### Recovery

1. Confirm Kinesis is receiving records.
2. Confirm Firehose can read the source stream.
3. Review the Firehose role and S3 destination permissions.
4. Resolve destination or access failures.
5. Confirm new archive objects appear in S3.
6. Inspect a sample object and validate its decompressed records.

A historical smoke test does not prove current delivery is healthy. A synthetic smoke-test record also does not establish that genuine Binance market records have reached S3.

## 9. Evaluation or Anomaly Detection Failure

### Symptoms

- Evaluation Lambda errors occur.
- Mature candles are not processed.
- Evaluation cursor stops advancing.
- Expected anomalies are not detected.

### Investigation

Inspect the evaluation Lambda log group:

```powershell
aws logs describe-log-streams `
    --log-group-name "/aws/lambda/live-market-anomaly-evaluation" `
    --order-by LastEventTime `
    --descending `
    --limit 5 `
    --region $Region `
    --profile $Profile
```

Review:

- Evaluation Lambda errors and duration.
- DynamoDB query and update permissions.
- Candle maturity and allowed-lateness rules.
- Evaluation cursor state.
- Market symbol configuration.
- Minimum history and anomaly thresholds.
- Notification claim state.

### Recovery

1. Determine whether insufficient market history is expected or indicates a failure.
2. Check whether the candle maturity window has elapsed.
3. Inspect cursor and evaluation state without modifying records.
4. Correct the underlying problem.
5. Run controlled evaluation tests.
6. Verify cursor advancement and evaluation output.

Do not manually advance the evaluation cursor without understanding which candles would be skipped.

## 10. SNS Notification Failure

### Symptoms

- An anomaly is evaluated but no notification arrives.
- SNS publish errors appear in evaluation logs.
- Notification state remains pending.
- Notification delivery is delayed.

### Investigation

Review:

- `SNS_TOPIC_ARN` configuration.
- SNS topic existence and ARN.
- Evaluation execution role's `sns:Publish` permission.
- Topic subscriptions and confirmation status.
- SNS delivery status and application logs.
- Notification claim and lease state.

### Recovery

1. Confirm the topic ARN.
2. Verify the evaluator role has permission to publish to that topic.
3. Confirm recipient subscriptions are active.
4. Test notification delivery with controlled data.
5. Inspect pending notification state before attempting replay.

Notification delivery is at-least-once. A crash after SNS accepts a message but before the evaluator marks it as sent can result in a duplicate notification.

## 11. EventBridge Scheduler Failure

### Symptoms

- Evaluation Lambda is not invoked on schedule.
- Scheduler reports failed target delivery.
- Retry attempts are exhausted.
- Messages appear in the Scheduler DLQ.

### Investigation

Review:

- Schedule state.
- Schedule expression and time zone.
- Target Lambda ARN.
- Scheduler execution role trust policy.
- `lambda:InvokeFunction` permission.
- Retry policy.
- DLQ ARN and SQS permissions.
- Scheduler execution metrics and failure logs.

### Recovery

1. Identify the target invocation failure.
2. Correct the role, target, or resource configuration.
3. Verify the Lambda can be invoked through an authorized test.
4. Inspect any DLQ messages.
5. Determine whether the corresponding evaluation already ran.
6. Only then decide whether a controlled retry is appropriate.

A Scheduler DLQ message indicates a failed scheduled target delivery after the configured delivery attempts. It does not independently prove that no evaluation or downstream processing occurred.

Do not blindly replay DLQ messages. Evaluation and notification operations may have already partially succeeded.

## 12. SQS Dead-Letter Queue Handling

### Symptoms

- Scheduler failed invocations accumulate in the DLQ.
- Messages remain unprocessed.
- Repeated target failures occur.

### Investigation

Inspect queue attributes:

```powershell
aws sqs get-queue-attributes `
    --queue-url "<VERIFIED_DLQ_QUEUE_URL>" `
    --attribute-names All `
    --region $Region `
    --profile $Profile
```

The queue URL must be obtained from the provisioned queue. Do not substitute a guessed URL.

### Recovery

1. Preserve the failed message for investigation.
2. Identify the original scheduled invocation failure.
3. Correct the underlying target or permission issue.
4. Check whether evaluation already occurred.
5. Replay only through a documented, controlled recovery process.
6. Record the recovery action and outcome.

Do not purge the queue until its contents have been reviewed and retention requirements considered.

## 13. Monitoring and Incident Evidence

Capture the following for each incident:

- Incident date and time in UTC.
- Affected AWS service.
- AWS region and resource name.
- Error message and relevant request identifiers.
- Relevant CloudWatch metrics and log timestamps.
- Whether data was lost, delayed, rejected, or duplicated.
- Recovery action taken.
- Post-recovery validation result.

Avoid storing credentials or unredacted sensitive payloads in incident records.

## 14. Shutdown and Cost Control

If an incident requires stopping processing:

1. Disable the Kinesis event source mapping, if provisioned and enabled.
2. Disable the EventBridge schedule, if provisioned and enabled.
3. Confirm both triggers are disabled.
4. Preserve Kinesis, DynamoDB, S3, and DLQ evidence.
5. Review outstanding retries and pending notifications.
6. Estimate ongoing costs before deciding whether to retain or remove resources.

Do not delete shared or unrelated AWS resources. Confirm resource ownership before any cleanup.

## 15. Operational Prerequisites

The following resource configuration and dependencies apply to the operational procedures in this runbook:

| Component | Operational requirement |
|---|---|
| Binance producer | Public WebSocket connectivity and authorized Kinesis publishing access |
| Kinesis | Accessible stream, appropriate retention, and consumer permissions |
| Ingestion Lambda | Deployment package, execution role, log group, and Kinesis event source mapping |
| DynamoDB | Correct table schema, billing configuration, and application permissions |
| Firehose | Active source and destination configuration with appropriate delivery permissions |
| S3 archive | Correct bucket access, encryption, and lifecycle configuration |
| Evaluation Lambda | Deployment package, execution role, DynamoDB permissions, and logging |
| SNS | Topic ARN, publishing permission, encryption configuration, and confirmed subscriptions |
| EventBridge Scheduler | Schedule target, execution role, retry policy, and DLQ configuration |
| SQS DLQ | Queue ARN, retention configuration, encryption, and Scheduler send permission |

Local unit tests and package-import checks validate application behavior and packaging. They do not independently establish live AWS integration.

Kinesis ingestion, Lambda processing, DynamoDB state updates, Firehose archival, scheduled evaluation, and SNS delivery are separate operations and require their own validation evidence.

**Deployment safety:** No AWS resource changes or trigger activation may be performed without explicit authorization.