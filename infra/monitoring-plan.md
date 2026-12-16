# AWS Live Market Anomaly Tracker - Monitoring Plan

## 1. Purpose

This document defines the monitoring strategy for the AWS Live Market Anomaly Tracker.

Monitoring covers:

- Market data ingestion.
- Kinesis stream health.
- Lambda execution and processing failures.
- DynamoDB storage.
- Firehose delivery to S3.
- Evaluation scheduling.
- SNS notification delivery.
- SQS dead-letter queue activity.
- AWS service costs.

The monitoring design covers infrastructure health, application behavior, data delivery, processing latency, notification reliability, and operational expenditure.

## 2. Monitoring Principles

1. Monitor both infrastructure health and application behavior.
2. Distinguish missing metrics from confirmed service failures.
3. Use CloudWatch metrics for service-level monitoring.
4. Use application logs for processing-level diagnosis.
5. Avoid unnecessarily sensitive data in logs.
6. Configure alarms only after confirming the relevant resources and metrics exist.
7. Review alarm thresholds after collecting baseline operating data.
8. Confirm metric namespaces, dimensions, statistics, and units before creating alarms.
9. Do not interpret an empty metric result as proof of service failure.
10. Distinguish Kinesis stream consumer lag from Lambda event source mapping lag.

## 3. Kinesis Data Streams

Resource:

- Stream: `live-market-anomaly-stream`
- Region: `ap-southeast-1`
- Capacity mode: ON_DEMAND

Recommended metrics:

| Metric | Purpose |
|---|---|
| IncomingRecords | Confirm records are entering the stream |
| IncomingBytes | Track ingestion volume |
| WriteProvisionedThroughputExceeded | Investigate write throttling where applicable |
| ReadProvisionedThroughputExceeded | Investigate read throttling where applicable |
| GetRecords.IteratorAgeMilliseconds | Monitor Kinesis consumer read position and lag |

### Important metric distinction

- `GetRecords.IteratorAgeMilliseconds` is a Kinesis Data Streams metric that measures the age of records returned by GetRecords calls.
- `IteratorAge` in the AWS/Lambda namespace measures the age of the last record when a Lambda function finishes processing a Kinesis event source batch.
- These metrics measure related but different stages of the processing pipeline.

The older Kinesis metric `GetRecords.IteratorAge` is no longer used. Use `GetRecords.IteratorAgeMilliseconds`.

### Monitoring objectives

- Confirm expected market symbols are being ingested.
- Identify prolonged ingestion gaps.
- Detect consumer lag.
- Identify read or write throttling.
- Compare stream activity with producer activity.

For on-demand mode, review actual usage and applicable service metrics rather than assuming provisioned shard capacity limits.

## 4. Ingestion Lambda

Resource:

- Function: `live-market-anomaly-ingestion`
- Namespace: `AWS/Lambda`

Recommended metrics:

| Metric | Purpose |
|---|---|
| Invocations | Track processing activity |
| Errors | Detect execution failures |
| Throttles | Detect concurrency or account throttling |
| Duration | Track execution time |
| ConcurrentExecutions | Track concurrent processing |
| IteratorAge | Monitor Kinesis event source processing delay |

Recommended log group:

`/aws/lambda/live-market-anomaly-ingestion`

### Application log review

- Successful record processing.
- Invalid event rejection.
- DynamoDB storage failures.
- Duplicate event handling.
- Batch item failure responses.

Do not log credentials, access tokens, or unnecessarily complete market payloads.

The Lambda `IteratorAge` metric is relevant when the Kinesis event source mapping is configured and processing records.

## 5. DynamoDB

Resource:

- Table: `live-market-anomaly-state`
- Namespace: `AWS/DynamoDB`

Recommended metrics:

| Metric | Purpose |
|---|---|
| ConsumedReadCapacityUnits | Monitor read consumption |
| ConsumedWriteCapacityUnits | Monitor write consumption |
| ReadThrottleEvents | Identify read throttling |
| WriteThrottleEvents | Identify write throttling |
| SystemErrors | Identify service-side errors |
| UserErrors | Investigate request or application errors |
| ConditionalCheckFailedRequests | Monitor conditional write conflicts |

Also monitor:

- Table status.
- Item growth.
- Storage consumption.
- Conditional write failures in application logs.
- Evaluation cursor progression.
- Transaction conflicts where relevant.

The table's billing mode and workload should determine which capacity metrics and alarms are most useful. Consumed capacity metrics should be interpreted in the context of the configured billing mode.

## 6. Firehose and S3 Archive

Resources:

- Delivery stream: `live-market-anomaly-archive`
- S3 bucket: `live-market-anomaly-366554472163-ap-southeast-1`
- Namespace: `AWS/Firehose`

Recommended Firehose metrics:

| Metric | Purpose |
|---|---|
| IncomingRecords | Confirm source records reach Firehose |
| IncomingBytes | Track incoming data volume |
| DeliveryToS3.Records | Monitor successful S3 record delivery |
| DeliveryToS3.Success | Monitor successful S3 put operations |
| DeliveryToS3.DataFreshness | Detect delivery delay |
| DeliveryToS3.Bytes | Track delivered archive volume where supported |

### Metric availability notes

- `DeliveryToS3.Success` measures successful S3 put operations.
- `DeliveryToS3.DataFreshness` measures the age of the oldest record in Firehose.
- `DeliveryToS3.Records` and `DeliveryToS3.DataFreshness` availability depends on the configured Firehose destination and backup behavior.
- Confirm actual metric availability and dimensions for this delivery stream before configuring alarms.

Also review:

- Delivery stream status.
- Delivery errors.
- S3 object creation.
- Object compression and content.
- Lifecycle policy behavior.
- Destination access and encryption settings.

An empty metric result alone does not prove delivery failure. Consider the observation period, metric publication, and actual ingestion activity.

Firehose consumes Kinesis independently of the ingestion Lambda. A Lambda failure does not automatically establish a Firehose delivery failure.

## 7. Evaluation Lambda

Resource:

- Function: `live-market-anomaly-evaluation`
- Namespace: `AWS/Lambda`

Recommended metrics:

| Metric | Purpose |
|---|---|
| Invocations | Confirm scheduled evaluation activity |
| Errors | Detect evaluation failures |
| Throttles | Detect throttling |
| Duration | Track execution time |
| ConcurrentExecutions | Confirm concurrency behavior |

Recommended log group:

`/aws/lambda/live-market-anomaly-evaluation`

### Application-level monitoring

Capture:

- Symbols evaluated.
- Mature candles processed.
- Insufficient history conditions.
- Evaluation cursor advancement.
- Anomalies detected.
- Notification claim and delivery outcomes.
- DynamoDB and SNS errors.

Avoid logging sensitive or unnecessarily detailed records.

Because the evaluator uses scheduled execution, compare actual invocation activity with the configured schedule rather than assuming continuous invocation.

## 8. EventBridge Scheduler

Resource:

- Schedule: `live-market-anomaly-evaluation-schedule`
- Namespace: `AWS/Scheduler`
- Schedule group: `default`

Schedule expression:

`rate(5 minutes)`

Recommended metrics:

| Metric | Purpose |
|---|---|
| InvocationAttemptCount | Track scheduled invocation attempts |
| TargetErrorCount | Detect target delivery failures |
| TargetErrorThrottledCount | Identify target API throttling |
| InvocationThrottleCount | Identify Scheduler invocation throttling |
| InvocationDroppedCount | Detect invocations dropped after retry exhaustion |
| InvocationsSentToDeadLetterCount | Track successful DLQ delivery |
| InvocationsFailedToBeSentToDeadLetterCount | Detect failures delivering to the DLQ |

The Scheduler metrics use the `AWS/Scheduler` namespace. The schedule group is an important metric dimension.

### Monitoring objectives

- Confirm schedule state.
- Confirm invocation attempts.
- Identify target delivery failures.
- Monitor retry behavior.
- Detect failed DLQ delivery.
- Compare scheduled attempts with actual evaluation Lambda invocations.

Keep the schedule disabled until its configuration and integration behavior have been reviewed and explicit authorization has been obtained.

Scheduler metrics are delivered on a best-effort basis. They should be used for operational monitoring, not as a complete accounting of every invocation.

## 9. SNS Notifications

Resource:

- Topic: `live-market-anomaly-alerts`
- Namespace: `AWS/SNS`

Recommended metrics, where applicable:

| Metric | Purpose |
|---|---|
| NumberOfMessagesPublished | Track messages accepted by the topic |
| NumberOfNotificationsDelivered | Monitor successful subscriber delivery |
| NumberOfNotificationsFailed | Identify subscriber delivery failures |

Metric availability depends on the subscription protocol and supported SNS delivery metrics.

Also monitor:

- Topic existence and ARN.
- Subscription confirmation state.
- Evaluation application publish errors.
- Pending notification state in DynamoDB.
- Duplicate notification reports.

The evaluator implements at-least-once notification delivery. Duplicate notifications remain possible under certain failure conditions.

Do not interpret a successful SNS publish API call as proof that an email or downstream subscriber received and processed the notification.

## 10. SQS Dead-Letter Queue

Resource:

- Queue: `live-market-anomaly-evaluation-dlq`
- Namespace: `AWS/SQS`

Recommended metrics:

| Metric | Purpose |
|---|---|
| ApproximateNumberOfMessagesVisible | Detect messages awaiting investigation |
| ApproximateNumberOfMessagesNotVisible | Monitor messages being processed |
| ApproximateAgeOfOldestMessage | Detect prolonged unhandled failures |
| NumberOfMessagesSent | Monitor failed invocation delivery |
| NumberOfMessagesReceived | Monitor investigation or recovery activity |

Any unexpected DLQ message should trigger investigation.

Do not automatically replay messages without checking whether the original evaluation or notification already succeeded.

## 11. Alarm Thresholds and Evaluation

The following are initial alarm design thresholds. They should be calibrated against actual workload behavior and service requirements.

| Alarm | Initial condition |
|---|---|
| Ingestion Lambda errors | Errors greater than zero in a 5-minute period |
| Evaluation Lambda errors | Errors greater than zero in a 5-minute period |
| Lambda throttles | Throttles greater than zero |
| Kinesis consumer lag | GetRecords.IteratorAgeMilliseconds exceeds 120,000 ms |
| Lambda event source lag | IteratorAge exceeds 120,000 ms |
| Firehose delivery delay | DeliveryToS3.DataFreshness exceeds 900 seconds |
| SQS DLQ messages | Visible messages greater than zero |
| Scheduler target failures | TargetErrorCount greater than zero |
| Scheduler dropped invocations | InvocationDroppedCount greater than zero |
| Scheduler DLQ delivery failures | InvocationsFailedToBeSentToDeadLetterCount greater than zero |

### Alarm configuration requirements

Before creating alarms:

- Confirm metric names and dimensions.
- Confirm metrics are being published.
- Select suitable evaluation periods.
- Use appropriate statistics for each metric.
- Consider missing-data treatment.
- Avoid noisy alarms during low-volume periods.
- Review thresholds after baseline observations.
- Confirm that the required AWS resources exist.

For Kinesis consumer lag, consider the stream's 24-hour retention period when selecting thresholds. A prolonged consumer delay can eventually result in record expiration.

For Firehose, consider the configured 300-second buffering interval when assessing delivery freshness. A 900-second threshold is an initial warning proposal, not a guaranteed service-level objective.

## 12. Dashboard Design

Recommended CloudWatch dashboard:

`LiveMarketAnomalyTracker-Operations`

Suggested dashboard sections:

### Ingestion

- Kinesis IncomingRecords.
- Kinesis IncomingBytes.
- Kinesis GetRecords.IteratorAgeMilliseconds.
- Ingestion Lambda Invocations.
- Ingestion Lambda Errors.
- Ingestion Lambda IteratorAge.

### Storage and Archival

- DynamoDB consumed read/write capacity.
- DynamoDB throttling.
- DynamoDB SystemErrors.
- Firehose IncomingRecords.
- Firehose DeliveryToS3.Records.
- Firehose DeliveryToS3.Success.
- Firehose delivery freshness.

### Evaluation and Notifications

- Evaluation Lambda Invocations.
- Evaluation Lambda Errors.
- Evaluation Lambda Duration.
- Scheduler InvocationAttemptCount.
- Scheduler TargetErrorCount.
- Scheduler InvocationDroppedCount.
- SNS publish and delivery metrics.
- SQS DLQ visible messages.

### Cost and Resource Health

- Kinesis usage.
- Lambda duration and invocations.
- DynamoDB consumption.
- S3 storage growth.
- CloudWatch log ingestion.
- AWS cost and budget information.

## 13. Cost Monitoring

Review:

- Kinesis on-demand data ingestion and retrieval.
- Firehose data processing and delivery.
- S3 storage and request costs.
- Lambda requests and execution duration.
- DynamoDB read/write and storage costs.
- CloudWatch metrics, dashboards, logs, and alarms.
- SNS notifications.
- SQS requests and storage.

Use AWS Budgets and Cost Explorer where appropriate.

A budget notification is not a hard spending limit. Review actual service usage and billing data.

Avoid creating unnecessary high-cardinality custom metrics or excessive detailed monitoring that adds avoidable cost.

## 14. Incident Response

When an alarm fires:

1. Confirm the affected service and resource.
2. Verify the AWS account, region, and resource identity.
3. Check CloudWatch metrics over an appropriate time window.
4. Inspect relevant application logs.
5. Identify whether processing is delayed, rejected, failed, or duplicated.
6. Preserve evidence.
7. Follow `infra/operations-runbook.md`.
8. Verify recovery before closing the incident.

Do not treat a missing data point as proof of an outage without checking the resource state and surrounding telemetry.

## 15. Monitoring Configuration Requirements

Apply the following configuration requirements when implementing monitoring:

| Component | Monitoring requirement |
|---|---|
| Kinesis | Incoming records, bytes, consumer lag, and throttling |
| Ingestion Lambda | Invocations, errors, throttles, duration, and iterator age |
| DynamoDB | Capacity consumption, throttling, system errors, and conditional failures |
| Firehose | Incoming records, delivery success, delivery freshness, and failures |
| S3 archive | Object creation, storage growth, lifecycle behavior, and access errors |
| Evaluation Lambda | Invocations, errors, duration, and application-level evaluation logs |
| EventBridge Scheduler | Invocation attempts, target errors, throttling, and DLQ delivery |
| SNS | Published messages and supported subscriber delivery metrics |
| SQS DLQ | Visible messages, message age, and receive activity |
| CloudWatch | Log retention, alarm evaluation, dashboard metrics, and monitoring expenditure |

Local unit tests and package-import checks validate application behavior and packaging. They do not independently establish live AWS monitoring or integration behavior.

Kinesis ingestion, Lambda processing, DynamoDB state updates, Firehose archival, scheduled evaluation, and SNS delivery are separate operations. Each requires appropriate service metrics and application-level evidence.

## 16. AWS Metric References

Use these official AWS references when implementing the monitoring design:

- Kinesis Data Streams CloudWatch metrics:  
  https://docs.aws.amazon.com/streams/latest/dev/monitoring-with-cloudwatch.html
- Lambda CloudWatch metrics:  
  https://docs.aws.amazon.com/lambda/latest/dg/monitoring-metrics.html
- DynamoDB CloudWatch metrics:  
  https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/metrics-dimensions.html
- Firehose CloudWatch metrics:  
  https://docs.aws.amazon.com/firehose/latest/dev/monitoring-with-cloudwatch-metrics.html
- EventBridge Scheduler CloudWatch metrics:  
  https://docs.aws.amazon.com/scheduler/latest/UserGuide/monitoring-cloudwatch.html
- Amazon SQS CloudWatch metrics:  
  https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-available-cloudwatch-metrics.html
- Amazon SNS CloudWatch metrics:  
  https://docs.aws.amazon.com/sns/latest/dg/sns-monitoring-using-cloudwatch.html

**Change control:** No AWS resource changes, alarm creation, dashboard creation, or trigger activation may be performed without explicit authorization.