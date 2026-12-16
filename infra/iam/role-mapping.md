# AWS Live Market Anomaly Tracker - IAM Role and Policy Mapping

## 1. Purpose

This document defines the IAM role structure and policy attachments for the AWS Live Market Anomaly Tracker.

The design separates ingestion, evaluation, and scheduling permissions to follow the principle of least privilege.

**Region:** `ap-southeast-1`

**Account:** `366554472163`

IAM changes require explicit authorization. This document describes the permission design and configuration requirements; it does not authorize AWS changes.

## 2. Role Overview

| Role | Trusted service | Responsibility |
|---|---|---|
| LiveMarketIngestionLambdaRole | lambda.amazonaws.com | Read Kinesis records, write market state, publish logs |
| LiveMarketEvaluationLambdaRole | lambda.amazonaws.com | Read and update evaluation state, publish SNS notifications, publish logs |
| LiveMarketSchedulerExecutionRole | scheduler.amazonaws.com | Invoke evaluation Lambda and send failed target-delivery messages to SQS DLQ |

Each role must be created independently.

## 3. Ingestion Lambda Role

**Role name:** `LiveMarketIngestionLambdaRole`

**Trust policy:** `infra/iam/lambda-trust-policy.json`

### Required policy attachments

| Policy file | Purpose |
|---|---|
| `infra/iam/kinesis-read-policy.json` | Read records from the designated Kinesis stream |
| `infra/iam/ingestion-dynamodb-policy.json` | Read and write market state |
| `infra/iam/ingestion-logging-policy.json` | Write to the ingestion Lambda log group |

### Required permissions

Kinesis:

- `kinesis:DescribeStream`
- `kinesis:DescribeStreamSummary`
- `kinesis:GetRecords`
- `kinesis:GetShardIterator`
- `kinesis:ListShards`

DynamoDB:

- `dynamodb:GetItem`
- `dynamodb:PutItem`

CloudWatch Logs:

- `logs:CreateLogStream`
- `logs:PutLogEvents`

### Resource boundaries

Kinesis stream:

`arn:aws:kinesis:ap-southeast-1:366554472163:stream/live-market-anomaly-stream`

DynamoDB table:

`arn:aws:dynamodb:ap-southeast-1:366554472163:table/live-market-anomaly-state`

Log group:

`/aws/lambda/live-market-anomaly-ingestion`

The log group should be created before Lambda deployment because the current logging policy does not include `logs:CreateLogGroup`.

## 4. Evaluation Lambda Role

**Role name:** `LiveMarketEvaluationLambdaRole`

**Trust policy:** `infra/iam/lambda-trust-policy.json`

### Required policy attachments

| Policy file | Purpose |
|---|---|
| `infra/iam/dynamodb-state-policy.json` | Read, write, and update evaluation state |
| `infra/iam/evaluation-logging-policy.json` | Write to the evaluation Lambda log group |
| `infra/iam/sns-publish-policy.json` | Publish anomaly notifications |

### Required permissions

DynamoDB:

- `dynamodb:GetItem`
- `dynamodb:Query`
- `dynamodb:PutItem`
- `dynamodb:UpdateItem`

CloudWatch Logs:

- `logs:CreateLogStream`
- `logs:PutLogEvents`

SNS:

- `sns:Publish`

### Resource boundaries

DynamoDB table:

`arn:aws:dynamodb:ap-southeast-1:366554472163:table/live-market-anomaly-state`

SNS topic:

`arn:aws:sns:ap-southeast-1:366554472163:live-market-anomaly-alerts`

Log group:

`/aws/lambda/live-market-anomaly-evaluation`

The SNS topic must exist before attaching the SNS publishing policy. Verify the actual topic ARN and confirm that the policy resource ARN matches it.

The log group should be created before Lambda deployment because the current logging policy does not include `logs:CreateLogGroup`.

If SNS is intentionally not configured during an initial deployment, leave `SNS_TOPIC_ARN` unset or empty as supported by the application. Do not attach the SNS publishing policy until the topic exists and its ARN has been verified.

## 5. EventBridge Scheduler Execution Role

**Role name:** `LiveMarketSchedulerExecutionRole`

**Trust policy:** `infra/iam/scheduler-trust-policy.json`

### Required policy attachment

| Policy file | Purpose |
|---|---|
| `infra/iam/scheduler-invoke-policy.json` | Invoke evaluation Lambda and send failed target-delivery messages to SQS DLQ |

### Required permissions

Lambda:

- `lambda:InvokeFunction`

SQS:

- `sqs:SendMessage`

### Resource boundaries

Evaluation Lambda:

`arn:aws:lambda:ap-southeast-1:366554472163:function:live-market-anomaly-evaluation`

Dead-letter queue:

`arn:aws:sqs:ap-southeast-1:366554472163:live-market-anomaly-evaluation-dlq`

Both resources must exist before attaching the Scheduler policy, and their actual ARNs must be verified.

The SQS permission is for Scheduler to send failed target-delivery messages to the configured dead-letter queue. It is not a general permission to administer or consume messages from the queue.

## 6. Trust Policy Mapping

| Role | Trust policy file | Principal |
|---|---|---|
| LiveMarketIngestionLambdaRole | `lambda-trust-policy.json` | lambda.amazonaws.com |
| LiveMarketEvaluationLambdaRole | `lambda-trust-policy.json` | lambda.amazonaws.com |
| LiveMarketSchedulerExecutionRole | `scheduler-trust-policy.json` | scheduler.amazonaws.com |

The Lambda trust policy can be reused for both Lambda roles. Reusing the trust policy does not mean reusing the same execution role.

## 7. Policies Not Attached to These Roles

The following policies must not be attached automatically.

| Policy file | Reason |
|---|---|
| `infra/iam/firehose-access-policy.json` | Intended for the Firehose delivery role |
| `infra/iam/firehose-trust-policy.json` | Trust policy for the Firehose service role |
| `infra/iam/lambda-s3-write-policy.json` | Current ingestion and evaluation handlers do not write directly to S3 |
| `infra/iam/kinesis-read-policy.json` on evaluation role | Evaluation Lambda does not consume Kinesis directly |
| `infra/iam/ingestion-dynamodb-policy.json` on evaluation role | Evaluation uses a different DynamoDB permission set |

Do not attach unrelated permissions simply to simplify deployment.

## 8. Permission Design Notes

### Kinesis polling

The architecture uses a standard Lambda Kinesis event source mapping.

The listed Kinesis permissions support the configured polling model.

Enhanced fan-out permissions such as `kinesis:SubscribeToShard` are not included because enhanced fan-out is not part of the current design.

Configure the event source mapping with `ReportBatchItemFailures` because the ingestion handler returns failed sequence numbers through `batchItemFailures`.

Use the `LATEST` starting position to avoid automatically processing older records that may not satisfy the current canonical event schema.

### DynamoDB transactions

The ingestion storage implementation uses DynamoDB transactional writes.

DynamoDB transaction authorization is governed by the underlying individual item actions. Do not add an invented IAM action named `dynamodb:TransactWriteItems`.

The ingestion policy therefore uses the required item-level permissions rather than an invalid transaction action.

### CloudWatch Logs

The Lambda log groups should be pre-created.

If a deployment method expects Lambda to create log groups automatically, review the logging policy before deployment rather than granting broad log permissions without justification.

### SNS

The evaluation role requires `sns:Publish` only for the intended SNS topic.

Do not grant publishing access to all SNS topics.

Verify the topic ARN before attaching the policy.

### SQS

The Scheduler role requires `sqs:SendMessage` only for the dedicated evaluation DLQ.

Do not grant general SQS administration permissions.

The DLQ must exist and its ARN must be verified before attaching the Scheduler policy.

### Scheduler invocation

The Scheduler execution role must trust `scheduler.amazonaws.com`.

The Scheduler target must reference the evaluation Lambda and use the dedicated execution role.

Keep the Scheduler disabled until the complete evaluation workflow has been tested and explicitly approved for activation.

## 9. IAM Validation Requirements

Before attaching policies:

1. Verify the AWS account and caller identity.
2. Verify the deployment region.
3. Validate every JSON policy document.
4. Run IAM Access Analyzer policy validation.
5. Confirm each resource ARN.
6. Confirm each role trust policy.
7. Confirm required resources exist before attaching policies that reference them.
8. Review attached policies after creation.
9. Test the intended service operation.
10. Confirm no unrelated permissions were added.

## 10. Dependency-Aware Deployment Sequence

Use the following sequence when provisioning the IAM and dependent resources:

1. Create the ingestion Lambda execution role using the Lambda trust policy.
2. Attach the ingestion Kinesis, DynamoDB, and logging policies.
3. Create the evaluation Lambda execution role using the Lambda trust policy.
4. Attach the evaluation DynamoDB and logging policies.
5. Pre-create both Lambda CloudWatch log groups.
6. Create the SNS topic and verify its ARN.
7. Attach the SNS publishing policy to the evaluation role after verifying the topic ARN.
8. Create the SQS DLQ and verify its ARN.
9. Deploy the ingestion and evaluation Lambda functions using their respective execution roles.
10. Verify both deployed function ARNs and configurations.
11. Create the Scheduler execution role using the Scheduler trust policy.
12. Attach the Scheduler invoke and DLQ policy after verifying that the evaluation Lambda and DLQ exist.
13. Create the Kinesis event source mapping with the required configuration, keeping it disabled.
14. Create the EventBridge Scheduler with the required configuration, keeping it disabled.
15. Verify trust relationships, policy attachments, resource scopes, and disabled states.
16. Perform integration testing only after explicit authorization.
17. Enable event processing and scheduled evaluation only after explicit authorization and successful readiness checks.

The role and policy creation sequence must respect resource dependencies. In particular, the Scheduler policy must not be attached until the evaluation Lambda and SQS DLQ have been created and their ARNs verified.

## 11. IAM Configuration and Resource Dependencies

| Configuration area | Requirement |
|---|---|
| Lambda trust policy | `lambda.amazonaws.com` principal |
| Scheduler trust policy | `scheduler.amazonaws.com` principal |
| Ingestion execution role | Kinesis read, DynamoDB item access, and ingestion logging |
| Evaluation execution role | DynamoDB query and item access, evaluation logging, and scoped SNS publishing |
| Scheduler execution role | Scoped Lambda invocation and SQS message delivery |
| Ingestion log group | `/aws/lambda/live-market-anomaly-ingestion` |
| Evaluation log group | `/aws/lambda/live-market-anomaly-evaluation` |
| SNS topic | `live-market-anomaly-alerts` |
| Scheduler DLQ | `live-market-anomaly-evaluation-dlq` |
| Kinesis event source mapping | `LATEST` and `ReportBatchItemFailures` |
| EventBridge Scheduler | Five-minute evaluation schedule, disabled until approved |

### Policy validation requirements

The policy documents should be validated using IAM Access Analyzer.

The following policy files have defined permission boundaries:

- `infra/iam/kinesis-read-policy.json`
- `infra/iam/ingestion-dynamodb-policy.json`
- `infra/iam/dynamodb-state-policy.json`
- `infra/iam/ingestion-logging-policy.json`
- `infra/iam/evaluation-logging-policy.json`
- `infra/iam/sns-publish-policy.json`
- `infra/iam/scheduler-invoke-policy.json`

The trust policies are maintained separately from permission policies:

- `infra/iam/lambda-trust-policy.json`
- `infra/iam/scheduler-trust-policy.json`

Policy validation does not replace verification of actual role attachments, resource ARNs, or service behavior.

## 12. Deployment Safety

- Use the authorized AWS identity for all IAM operations.
- Verify the account and region before making changes.
- Do not use another IAM user's access keys.
- Do not attach broad managed policies merely to resolve permission errors.
- Do not grant permissions to unrelated resources.
- Keep event source mappings and schedules disabled until their configurations and integration behavior have been reviewed.
- Obtain explicit authorization before IAM changes, policy attachments, function deployments, event source mapping activation, or Scheduler activation.