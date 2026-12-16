# AWS Live Market Anomaly Tracker — Deployment Plan

## 1. Purpose

This document defines the deployment architecture, configuration, security requirements, and operational sequence for the AWS Live Market Anomaly Tracker.

The deployment is designed to process cryptocurrency market trade events, maintain market state, evaluate anomalies, and optionally publish notifications.

This document describes the intended deployment. It does not indicate that all components have been deployed or validated in AWS.

## 2. AWS Environment

| Setting | Value |
|---|---|
| AWS Region | ap-southeast-1 |
| AWS Account | 366554472163 |
| Kinesis Stream | live-market-anomaly-stream |
| DynamoDB Table | live-market-anomaly-state |
| S3 Archive Bucket | live-market-anomaly-366554472163-ap-southeast-1 |
| Firehose Delivery Stream | live-market-anomaly-archive |

Deployment must use an authorized AWS identity belonging to the project owner.

## 3. Architecture Overview

### 3.1 Ingestion Pipeline

1. A local Python market-feed producer connects to the Binance public WebSocket.
2. Trade events are normalized into the project's canonical event schema.
3. The producer publishes events to Amazon Kinesis Data Streams.
4. A Kinesis-triggered AWS Lambda function validates incoming records.
5. Valid trade events are stored in DynamoDB.
6. Invalid events are logged and acknowledged according to the ingestion handler's validation behavior.
7. DynamoDB storage failures are returned as partial batch failures for retry.

### 3.2 Archive Pipeline

1. Kinesis supplies records to Amazon Data Firehose.
2. Firehose buffers and delivers records to the configured S3 bucket.
3. S3 stores archived market events using date-based prefixes.
4. S3 lifecycle rules manage archival retention.

### 3.3 Evaluation Pipeline

1. EventBridge Scheduler invokes the evaluation Lambda.
2. The evaluator retrieves mature market candles from DynamoDB.
3. Historical observations are loaded for anomaly analysis.
4. The anomaly detector evaluates price and volume behavior.
5. Evaluation results are stored in DynamoDB.
6. Pending notifications are published to Amazon SNS when a topic is configured.
7. The evaluator advances its processing cursor after successful evaluation and notification handling.

## 4. Lambda Functions

### 4.1 Ingestion Lambda

| Setting | Proposed value |
|---|---|
| Function name | live-market-anomaly-ingestion |
| Runtime | Python 3.15 |
| Architecture | x86_64 |
| Handler | src.processing.lambda_function.lambda_handler |
| Deployment package | ingestion-lambda.zip |
| Memory | 256 MB |
| Timeout | 30 seconds |
| Trigger | Kinesis Data Streams |

Required environment variables:

| Variable | Value |
|---|---|
| DYNAMODB_TABLE_NAME | live-market-anomaly-state |

The AWS Lambda runtime automatically provides AWS_REGION. It must not be configured as a custom environment variable because it is reserved by Lambda.

The Kinesis event source mapping must use:

- Starting position: LATEST
- Batch size: 100
- Maximum batching window: 5 seconds
- Function response type: ReportBatchItemFailures
- Parallelization factor: 1
- Initial state: Disabled

LATEST is selected to avoid replaying historical records that predate the current canonical event schema.

The event source mapping must remain disabled until deployment and integration testing are explicitly approved.

### 4.2 Evaluation Lambda

| Setting | Proposed value |
|---|---|
| Function name | live-market-anomaly-evaluation |
| Runtime | Python 3.15 |
| Architecture | x86_64 |
| Handler | src.processing.evaluation_handler.lambda_handler |
| Deployment package | evaluation-lambda.zip |
| Memory | 256 MB |
| Timeout | 120 seconds |
| Reserved concurrency | 1 |
| Trigger | EventBridge Scheduler |

Required environment variables:

| Variable | Value |
|---|---|
| DYNAMODB_TABLE_NAME | live-market-anomaly-state |
| MARKET_SYMBOLS | BTCUSDT,ETHUSDT,SOLUSDT |
| PRICE_CHANGE_THRESHOLD_PERCENT | 3.0 |
| Z_SCORE_THRESHOLD | 3.0 |
| VOLUME_ANOMALY_MULTIPLIER | 3.0 |
| MINIMUM_HISTORY_POINTS | 5 |
| ANOMALY_WINDOW_MINUTES | 5 |
| SNS_TOPIC_ARN | Configure when SNS is deployed |

The Lambda function uses the AWS region provided by the Lambda runtime, with ap-southeast-1 as the code fallback.

The SNS_TOPIC_ARN environment variable must remain empty until the SNS topic exists and its ARN has been verified.

## 5. IAM Security Design

Separate execution roles must be created for the ingestion and evaluation functions. EventBridge Scheduler must use its own execution role.

### 5.1 Ingestion Execution Role

**Role name:** LiveMarketIngestionLambdaRole

Required permissions:

- CloudWatch Logs: CreateLogStream, PutLogEvents.
- DynamoDB: GetItem, PutItem.
- Kinesis: DescribeStream, DescribeStreamSummary, GetRecords, GetShardIterator, ListShards.

Required policy documents:

- infra/iam/lambda-trust-policy.json
- infra/iam/kinesis-read-policy.json
- infra/iam/ingestion-dynamodb-policy.json
- infra/iam/ingestion-logging-policy.json

Permissions must be scoped to the project resources wherever supported.

The CloudWatch log group should be created before deployment because the proposed logging policy does not grant CreateLogGroup.

### 5.2 Evaluation Execution Role

**Role name:** LiveMarketEvaluationLambdaRole

Required permissions:

- CloudWatch Logs: CreateLogStream, PutLogEvents.
- DynamoDB: GetItem, Query, PutItem, UpdateItem.
- SNS: Publish, scoped to the project's notification topic ARN.

Required policy documents:

- infra/iam/lambda-trust-policy.json
- infra/iam/dynamodb-state-policy.json
- infra/iam/evaluation-logging-policy.json
- infra/iam/sns-publish-policy.json

The SNS publishing policy must only be attached after the SNS topic has been created and its ARN verified.

The evaluation role must not receive unnecessary Kinesis or S3 permissions.

### 5.3 Scheduler Execution Role

**Role name:** LiveMarketSchedulerExecutionRole

A separate EventBridge Scheduler execution role must be created.

Required permissions:

- Trust relationship for scheduler.amazonaws.com.
- lambda:InvokeFunction permission scoped to the evaluation Lambda.
- sqs:SendMessage permission scoped to the dedicated evaluation dead-letter queue.

Required policy documents:

- infra/iam/scheduler-trust-policy.json
- infra/iam/scheduler-invoke-policy.json

The Scheduler role must not inherit the Lambda execution roles' DynamoDB or SNS permissions.

The SQS dead-letter queue must exist before the Scheduler target is configured with its queue ARN.

## 6. EventBridge Scheduler

Proposed initial configuration:

| Setting | Value |
|---|---|
| Schedule name | live-market-anomaly-evaluation-schedule |
| Schedule type | Recurring |
| Schedule expression | rate(5 minutes) |
| Time zone | UTC |
| Flexible time window | OFF |
| Target | Evaluation Lambda |
| Invocation | Asynchronous |
| Maximum event age | 3600 seconds |
| Maximum retry attempts | 3 |
| Dead-letter queue | live-market-anomaly-evaluation-dlq |
| Initial state | DISABLED |

The evaluator processes eligible candles after their candle duration and allowed-lateness period.

Current allowed lateness is 300 seconds, with a 60-second candle duration.

A five-minute schedule is the proposed initial interval. Actual processing latency and execution duration must be measured after deployment.

The schedule must remain disabled until:

1. The evaluation Lambda has been deployed and tested.
2. The Scheduler execution role has been created and validated.
3. Lambda invocation permissions have been verified.
4. The SQS dead-letter queue has been created.
5. The Scheduler role has permission to send messages to the DLQ.
6. Retry and dead-letter behavior have been reviewed.

## 7. SNS Notifications

SNS is an optional deployment component until notification delivery is enabled.

When configured:

1. Create a dedicated SNS topic named live-market-anomaly-alerts.
2. Select and document the SNS encryption approach.
3. Verify the created topic ARN.
4. Configure SNS_TOPIC_ARN on the evaluation Lambda.
5. Attach the evaluation role's sns:Publish policy, scoped to the verified topic ARN.
6. Configure and confirm the intended subscriber.
7. Test notification delivery using a controlled test event.

The notification implementation provides at-least-once delivery. Duplicate notifications may occur if an invocation fails after SNS accepts a message but before DynamoDB records the notification as sent.

Do not configure notification subscriptions until the intended recipients and delivery requirements have been confirmed.

## 8. DynamoDB Design

The existing DynamoDB table is:

`live-market-anomaly-state`

The application stores market state, candle data, evaluation results, notification state, and evaluation cursors.

The evaluator uses conditional updates to protect cursor advancement and notification claims.

TTL settings currently defined in the application include:

- Candle TTL: 24 hours.
- Deduplication TTL: 24 hours.
- Evaluation TTL: 7 days.

DynamoDB TTL deletion is asynchronous. Expired items are not guaranteed to disappear immediately.

The DynamoDB billing mode and actual usage should be reviewed before estimating production operating costs.

## 9. Logging and Monitoring

Create the following CloudWatch log groups before deploying the Lambda functions:

- /aws/lambda/live-market-anomaly-ingestion
- /aws/lambda/live-market-anomaly-evaluation

Monitor:

- Lambda Invocations.
- Lambda Errors.
- Lambda Duration.
- Lambda Throttles.
- Kinesis IncomingRecords.
- Kinesis iterator age.
- Firehose delivery success and failure metrics.
- DynamoDB read/write throttling.
- Scheduler invocation failures.
- SQS dead-letter queue message count.
- SNS notification delivery failures where applicable.

CloudWatch alarms should be configured after baseline metrics are collected.

Metric names, dimensions, and alarm thresholds must be verified against the deployed resources before creating alarms.

## 10. Deployment Sequence

The recommended deployment order is:

1. Verify AWS account identity and region.
2. Verify existing Kinesis, DynamoDB, Firehose, and S3 resources.
3. Validate deployment ZIP contents and handler imports.
4. Validate IAM policy documents and trust policies.
5. Create CloudWatch log groups.
6. Create the ingestion and evaluation Lambda execution roles.
7. Attach the respective least-privilege IAM policies.
8. Deploy the ingestion Lambda.
9. Deploy the evaluation Lambda.
10. Create and verify the SQS dead-letter queue.
11. Create the Scheduler execution role and attach its Lambda invocation and SQS DLQ permissions.
12. Create the SNS topic and configure its publishing permission if notifications are enabled.
13. Configure EventBridge Scheduler, keeping it disabled.
14. Configure the Kinesis event source mapping, keeping it disabled.
15. Run controlled integration tests.
16. Verify end-to-end ingestion, evaluation, archival, and notification behavior.
17. Configure monitoring and operational alarms.

Each stage must be verified before proceeding to the next.

No deployment or AWS resource changes may be performed without explicit authorization.

## 11. Validation Requirements

Deployment is not considered complete until the following are demonstrated:

- Lambda functions deploy and initialize successfully.
- Kinesis invokes the ingestion Lambda.
- Valid canonical market events are stored in DynamoDB.
- Invalid records are handled according to the validation policy.
- Transient storage failures trigger partial batch retries.
- Firehose delivers genuine market records to S3.
- The evaluation Lambda processes mature candles.
- Evaluation results are persisted in DynamoDB.
- Evaluation cursors advance correctly.
- SNS notifications are delivered when configured.
- Scheduler failures are observable and recoverable.
- IAM policies remain least-privilege.

Unit tests alone do not satisfy live AWS integration validation.

## 12. Cost and Security Considerations

- Kinesis On-Demand capacity can incur ongoing charges.
- Firehose ingestion, buffering, and S3 storage incur charges.
- Lambda invocations, duration, and CloudWatch logging incur charges.
- DynamoDB reads, writes, and storage incur charges according to table capacity configuration.
- SNS and SQS may incur usage charges.
- EventBridge Scheduler incurs schedule-related charges.
- CloudWatch alarms and log retention should be configured deliberately.

Use AWS Budgets and cost monitoring to control unexpected spending.

Do not commit AWS credentials, access keys, secret values, private account data, or unredacted deployment outputs to source control.

## 13. Rollback Strategy

If deployment validation fails:

1. Disable the EventBridge schedule to stop evaluator invocations.
2. Disable the Kinesis event source mapping to stop ingestion Lambda invocations.
3. Preserve DynamoDB and S3 data for investigation.
4. Review Lambda logs, IAM permissions, and service metrics.
5. Restore the previous validated Lambda deployment package if applicable.
6. Re-enable triggers only after the failure has been understood and corrected.

Do not delete shared or unrelated AWS resources during rollback.

## 14. Current Implementation Status

The following are locally validated:

- Ingestion and evaluation Lambda source code.
- Deployment ZIP structure and imports.
- Unit test suite.
- IAM policy documents and Access Analyzer validation.
- Kinesis ingestion history.
- Firehose configuration and an S3 smoke-test archive object.

The following remain deployment or integration tasks:

- Lambda deployment.
- Lambda execution roles and policy attachment.
- Kinesis event source mapping.
- EventBridge Scheduler.
- SQS dead-letter queue creation.
- SNS topic and subscription.
- Live Lambda-to-DynamoDB evaluation.
- Genuine Binance record delivery verification in S3.
- End-to-end monitoring and alert validation.

The existing S3 smoke-test object contains synthetic test data and does not establish genuine Binance record delivery.

This document is a deployment specification, not evidence that these pending tasks have been completed.