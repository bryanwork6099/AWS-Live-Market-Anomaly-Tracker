# AWS Live Market Anomaly Tracker - Cost Estimation and Optimization

## 1. Purpose

This document describes the AWS services used by the Live Market Anomaly Tracker architecture, their cost drivers, estimation assumptions, and cost-optimization controls.

It provides a methodology for estimating infrastructure expenditure. It is not a billing statement or a guaranteed price quotation.

AWS prices vary by region, usage, service configuration, and pricing changes. Use the AWS Pricing Calculator and AWS Cost Explorer when preparing numerical estimates.

**Target region:** `ap-southeast-1` (Singapore)

**Cost reference date:** 2026-12-15

## 2. Cost Estimation Principles

1. Identify the exact AWS service configuration and billing mode.
2. Distinguish provisioned resources from architecture components represented only in configuration.
3. Do not assume that an idle resource is free.
4. Estimate using actual data volume and request frequency wherever possible.
5. Include storage, monitoring, requests, data transfer, and retention.
6. Account for retries, duplicate invocations, and failed delivery attempts.
7. Review actual usage metrics against the original assumptions.
8. Avoid optional services without a clear operational benefit.
9. Monitor AWS expenditure independently of application-level metrics.
10. Treat free-tier eligibility as conditional rather than a permanent cost exemption.

## 3. Architecture Resources and Cost Drivers

The cost model covers the following AWS services.

| Resource | Architecture role | Main cost factors |
|---|---|---|
| Kinesis Data Streams | Market event streaming | Capacity mode, ingestion, retrieval, stream-hour charges where applicable |
| DynamoDB | Trade deduplication and candle state | Read/write requests, storage, optional backups |
| Data Firehose | Streaming data delivery | Data ingestion, delivery volume, enabled features |
| S3 | Historical market data archive | Storage, requests, lifecycle transitions, retrieval |
| Lambda ingestion | Kinesis event processing | Requests and actual execution duration |
| Lambda evaluation | Market anomaly evaluation | Requests and actual execution duration |
| EventBridge Scheduler | Periodic evaluation invocation | Scheduled invocations and retries |
| SNS | Anomaly notifications | Publish and delivery volume |
| SQS | Dead-letter message handling | Requests and stored messages |
| CloudWatch | Logging and observability | Log ingestion, retention, metrics, alarms, dashboards |

The actual bill depends on which resources are provisioned, their configuration, and their usage.

Standard AWS service metrics published automatically to CloudWatch are generally available without an additional basic metric charge. Custom metrics, detailed monitoring, logs, alarms, dashboards, and other observability features may incur charges.

## 4. Kinesis Data Streams

**Resource:** `live-market-anomaly-stream`

**Configured capacity mode:** On-demand

### Cost factors

- Exact on-demand pricing mode: Standard or Advantage.
- Incoming data volume.
- Retrieved data volume.
- Per-stream hourly charges where applicable.
- Retention beyond the included 24-hour period.
- Enhanced fan-out charges where applicable to the selected pricing mode.
- Applicable regional pricing.

### Pricing distinction

Kinesis offers different capacity and pricing modes.

- On-Demand Standard can include data ingestion charges, retrieval charges, and a per-stream hourly charge.
- On-Demand Advantage has a different pricing structure and does not use the same fixed per-stream hourly charge.
- Extended retention beyond the included 24 hours can introduce additional charges.

The stream's ON_DEMAND capacity setting alone is not sufficient to calculate its complete monthly cost. Confirm the exact pricing mode before preparing an estimate.

### Cost controls

- Retain only the period required for operational replay.
- Monitor incoming records and bytes.
- Monitor iterator age and read throttling.
- Avoid unnecessary consumers.
- Review stream activity when the producer is stopped.
- Confirm the actual capacity and pricing mode before estimating costs.

**Configured retention:** 24 hours.

## 5. DynamoDB

**Resource:** `live-market-anomaly-state`

### Cost factors

- Actual billing mode.
- Read request volume.
- Write request volume.
- Stored data size.
- Optional backup and recovery features.
- Additional indexes, if introduced.
- Data transfer where applicable.

### Cost controls

- Keep queries aligned with the table's access patterns.
- Use conditional writes where required for correctness.
- Apply appropriate TTL to expirable records.
- Avoid unnecessary scans.
- Monitor read/write throttling and consumed capacity.
- Review retained historical data.
- Confirm the actual billing mode before estimating monthly costs.

The table uses trade deduplication and minute-candle records. Its actual billing configuration must be used when calculating request and storage costs.

## 6. Data Firehose and S3 Archive

**Firehose stream:** `live-market-anomaly-archive`

**S3 bucket:** `live-market-anomaly-366554472163-ap-southeast-1`

### Firehose cost factors

- Data ingested and processed.
- Applicable destination delivery pricing.
- Data format conversion.
- Dynamic partitioning.
- Other enabled processing or transformation features.
- Additional backup or destination features.

### S3 cost factors

- Stored data volume.
- Storage class.
- PUT and GET requests.
- Lifecycle transitions.
- Retrieval charges.
- Data transfer.
- Minimum storage-duration charges where applicable.

### Delivery configuration

| Setting | Value |
|---|---|
| Compression | GZIP |
| Record format | Newline-delimited JSON |
| Buffering size | 5 MB |
| Buffering interval | 300 seconds |
| Partitioning | Date-based S3 prefixes |

The buffering interval is an operational configuration, not a direct monthly price by itself. It influences delivery frequency and object size.

### Cost controls

- Use lifecycle rules to manage archive retention.
- Avoid unnecessarily frequent small-object delivery.
- Monitor delivery freshness and failures.
- Review storage growth periodically.
- Validate lifecycle configuration before relying on archival deletion.
- Check for incomplete multipart uploads and unnecessary retained versions where applicable.

## 7. AWS Lambda

The cost model covers two application functions:

- `live-market-anomaly-ingestion`
- `live-market-anomaly-evaluation`

### Sizing assumptions

| Setting | Ingestion function | Evaluation function |
|---|---:|---:|
| Memory | 256 MB | 256 MB |
| Maximum timeout | 30 seconds | 120 seconds |
| Workload | Kinesis record processing | Scheduled candle evaluation |

These are initial sizing assumptions, not measured performance requirements.

### Cost factors

- Number of invocations.
- Allocated memory.
- Actual execution duration.
- Processor architecture.
- Applicable free-tier or pricing allowances.
- Additional services invoked by the functions.
- Retries and repeated processing attempts.

### Billing behavior

Lambda compute charges are based on billed execution duration and allocated resources, not automatically on the full configured timeout.

A timeout is the maximum allowed execution duration. An invocation that completes earlier is billed according to its actual billed duration.

Request charges and compute charges should be considered separately.

### Cost controls

- Keep ingestion processing lightweight.
- Avoid unnecessary external API calls.
- Use bounded retries and sensible timeouts.
- Monitor duration, errors, and throttles.
- Select an evaluation frequency appropriate to detection requirements.
- Review memory settings after measuring actual execution.
- Investigate repeated failures that cause additional invocations.

## 8. EventBridge Scheduler

**Schedule name:** `live-market-anomaly-evaluation-schedule`

**Frequency assumption:** Every five minutes

### Invocation calculation

Assuming continuous operation:

| Period | Scheduled invocations |
|---|---:|
| Per hour | 12 |
| Per 24-hour day | 288 |
| 30-day month | 8,640 |
| 31-day month | 8,928 |

These calculations exclude retries and additional manual or test invocations.

### Cost factors

- Number of scheduled invocations.
- Applicable regional pricing.
- Retry and delivery activity.
- Related target execution costs.

### Free-tier consideration

AWS lists 14 million EventBridge Scheduler invocations per month in its free tier, subject to the applicable offer terms and account-wide usage.

The calculated 8,640 monthly invocations are below that published threshold when considered alone. Actual billing eligibility depends on other account usage and applicable offer conditions.

### Cost controls

- Use one schedule for the intended evaluation workload.
- Avoid duplicate schedules.
- Monitor failed target delivery and retry behavior.
- Include retries when reviewing actual invocation activity.
- Use an appropriate schedule frequency for the evaluation workload.

A Scheduler invocation and the resulting Lambda execution are separate service activities with separate cost considerations.

## 9. Amazon SNS

**Topic name:** `live-market-anomaly-alerts`

### Cost factors

- Published messages.
- Delivery volume.
- Subscription protocol.
- Applicable regional pricing.
- Additional notification channels.

### Cost controls

- Publish only meaningful anomaly notifications.
- Avoid duplicate notification generation where possible.
- Monitor notification failures.
- Confirm recipient protocols when estimating delivery costs.

The notification implementation uses at-least-once delivery semantics. Duplicate notifications remain possible in certain failure scenarios and should be considered when estimating message volume.

## 10. Amazon SQS

**Queue name:** `live-market-anomaly-evaluation-dlq`

**Queue type:** Standard

**Retention configuration:** 14 days

### Cost factors

- API requests.
- Message storage.
- Message retention.
- Additional receive and redrive operations.

### Cost controls

- Keep the queue dedicated to failed scheduled target-delivery messages.
- Inspect messages during incident investigation.
- Redrive messages only after identifying and resolving the failure.
- Monitor queue depth and message age.
- Avoid unnecessary polling.

The queue's 14-day retention configuration affects how long messages may occupy storage.

## 11. CloudWatch Monitoring

### Cost factors

- Log ingestion volume.
- Log storage and retention.
- Custom metrics.
- Detailed monitoring metrics.
- Alarm count and evaluation configuration.
- Dashboard usage.
- Logs Insights queries.
- Additional observability features.

### Basic metrics and free-tier considerations

AWS service metrics published automatically using basic monitoring are generally available without an additional basic metric charge.

CloudWatch also publishes account-level free-tier allowances for certain logs, custom metrics, dashboards, and alarms. These allowances have limits and conditions.

Do not assume that every metric, dashboard, or alarm is free.

### Cost controls

- Use INFO-level logging without unnecessarily logging entire market payloads.
- Avoid sensitive information in logs.
- Set explicit log retention periods.
- Prefer existing service metrics before introducing custom metrics.
- Review alarm thresholds and dashboard requirements.
- Avoid excessive high-frequency metric publication.
- Review Logs Insights queries and scanned data volume.
- Confirm applicable free-tier allowances before relying on them.

## 12. Monthly Cost Estimation Worksheet

Use the AWS Pricing Calculator and measured workload data to calculate a numerical estimate.

| Service | Required usage input |
|---|---|
| Kinesis Data Streams | Exact capacity mode, stream hours where applicable, incoming and retrieved data volume |
| DynamoDB | Billing mode, read/write requests, and storage |
| Firehose | Monthly ingestion and delivery volume, enabled features |
| S3 | Average stored GB, storage class, request and retrieval volume |
| Lambda ingestion | Invocations, memory, actual duration |
| Lambda evaluation | Invocations, memory, actual duration |
| EventBridge Scheduler | Approximately 8,640 scheduled invocations per 30 days, plus retries |
| SNS | Monthly notification volume and subscription protocols |
| SQS | Requests and retained messages |
| CloudWatch | Log ingestion, retention, custom metrics, alarms, dashboards |
| Data transfer | Applicable regional and internet transfer volume |

### Estimation formula

The total monthly estimate is the sum of the applicable service charges:

\[
C_{\text{monthly}} =
C_{\text{Kinesis}} +
C_{\text{DynamoDB}} +
C_{\text{Firehose}} +
C_{\text{S3}} +
C_{\text{Lambda}} +
C_{\text{Scheduler}} +
C_{\text{SNS}} +
C_{\text{SQS}} +
C_{\text{CloudWatch}} +
C_{\text{Transfer}}
\]

Apply applicable free-tier allowances, discounts, and taxes according to the account's billing terms.

Do not enter fabricated estimates to make the architecture appear cheaper or more expensive.

## 13. AWS Billing and Budget Controls

Recommended financial controls:

1. Enable AWS billing alerts.
2. Configure an AWS Budget for the project.
3. Review Cost Explorer regularly.
4. Check service-level costs by region.
5. Use cost allocation tags where supported.
6. Review unexpected increases promptly.
7. Check resource configuration before and after testing.
8. Stop or remove resources that are no longer required after confirming ownership.
9. Review actual charges rather than relying solely on free-tier assumptions.

### Suggested project tags

| Key | Value |
|---|---|
| Project | LiveMarketAnomalyTracker |
| Environment | Development |
| ManagedBy | Manual |
| Region | ap-southeast-1 |

Do not apply tags blindly to resources outside this project.

A budget notification is not a hard spending limit and does not automatically stop resources.

## 14. Cost Risks and Optimization

Potential cost risks include:

- A continuously running market-data producer.
- Kinesis On-Demand Standard per-stream hourly charges, if applicable.
- Kinesis ingestion and retrieval activity.
- Extended Kinesis retention.
- Unbounded S3 archive growth.
- S3 lifecycle transition and retrieval charges.
- Excessive CloudWatch log ingestion.
- Additional custom metrics and alarms.
- Frequent Lambda retries.
- Duplicate scheduled invocations.
- Unexpected notification volume.
- Resources left active after testing.
- Data retrieval or transfer charges.

Optimization should preserve the required reliability, retention, security, and detection behavior.

A low-traffic application can still incur charges from retained or billable resources and service-specific minimums.

## 15. Cost Review Methodology

A cost review should examine:

- AWS service-level expenditure.
- Resource billing modes.
- Data ingestion and retrieval volumes.
- Lambda invocation counts and execution durations.
- DynamoDB request consumption and storage.
- Firehose delivery volume.
- S3 storage growth and lifecycle activity.
- CloudWatch ingestion and retention.
- Retry and failure activity.
- Free-tier usage and applicable account allowances.

Record the review date, billing period, service costs, usage observations, and corrective actions.

## 16. Cost Management and Change Control

Before changing infrastructure configuration, evaluate:

- The expected monthly cost impact.
- The effect on data retention and replay.
- The effect on processing reliability.
- The effect on monitoring and incident response.
- Any additional request, storage, or data-transfer charges.
- The effect of retries and failure handling.

Cost optimization must not introduce unintended data loss, weaken security controls, or compromise required processing behavior.

No AWS resource, budget, or billing-setting changes may be performed without explicit authorization.

## 17. Official Pricing References

Use these official AWS resources when preparing numerical estimates:

- AWS Pricing Calculator:  
  https://calculator.aws/
- Kinesis Data Streams pricing:  
  https://aws.amazon.com/kinesis/data-streams/pricing/
- DynamoDB pricing:  
  https://aws.amazon.com/dynamodb/pricing/
- Amazon Data Firehose pricing:  
  https://aws.amazon.com/firehose/pricing/
- Amazon S3 pricing:  
  https://aws.amazon.com/s3/pricing/
- AWS Lambda pricing:  
  https://aws.amazon.com/lambda/pricing/
- EventBridge pricing:  
  https://aws.amazon.com/eventbridge/pricing/
- Amazon SNS pricing:  
  https://aws.amazon.com/sns/pricing/
- Amazon SQS pricing:  
  https://aws.amazon.com/sqs/pricing/
- CloudWatch pricing:  
  https://aws.amazon.com/cloudwatch/pricing/