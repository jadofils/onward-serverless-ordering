# Cost

**Estimate:** *(add the AWS Pricing Calculator link here once the estimate is saved)*

Prices are not copied into this page, because AWS prices change and a copied figure goes out of date. The calculator link has the current monthly total and the price of each service. This page explains **what is billed, when, and why**, so the Finance Lead can check the estimate.

## When nobody is using the system

**No compute runs and none is billed.** Lambda, API Gateway, SQS, SNS, EventBridge, Pipes and DynamoDB on-demand charge only per request. Nothing is provisioned by the hour.

What remains when idle is **storage and a few small fixed items**:

| Item | Why it exists | Billed by |
| --- | --- | --- |
| Secrets Manager secret (Amplify GitHub token) | Amplify reads the repository without a token in Git | per secret per month |
| CloudWatch alarm (messages set aside) | Operations hears about any message in a DLQ | per metric in the alarm per month |
| DynamoDB storage and point-in-time recovery | Orders and deliveries are business records | per GB-month |
| S3 photo storage | Delivery proof (moves to Intelligent-Tiering after 30 days) | per GB-month |
| EventBridge archive | Events can be replayed after a fault | per GB stored |
| CloudWatch Logs storage | 14 days of logs, then deleted | per GB-month |
| Amplify Hosting | Stored web files (a few KB) | per GB stored and served |

Cognito (under its free monthly active users), AWS Budgets (first two budgets) and SNS email (the first email notifications each month) cost nothing at lab scale.

## Per 1,000 orders

Each order goes through the whole flow once: placed, announced, alerted, delivered, announced, alerted. With **R** riders, 1,000 orders produce about:

| Service | Usage for 1,000 orders | Where it comes from |
| --- | --- | --- |
| API Gateway HTTP API | ~7,000 requests | place order, customer list views, rider list, photo-upload, complete |
| Lambda | ~11,000 invocations at 256 MB arm64, each ~100–300 ms | 5 API functions plus 4 queue consumers per order (queue consumers are batched, so often fewer) |
| DynamoDB on-demand | ~8,000 write request units, ~5,000 read request units | orders put + update, deliveries put + update, 2 email claims + 2 "sent" marks; list queries |
| EventBridge Pipes | ~2,000 requests | OrderPlaced and OrderDelivered from the two streams |
| EventBridge custom events | ~2,000 events (plus archive storage) | the same two events per order |
| SQS | ~12,000 requests | 4 messages per order × send / receive / delete |
| SNS | ~2,000 publishes; ~(R + 1) × 1,000 email deliveries | 1 rider alert to R riders, and 1 customer email |
| S3 | ~1,000 uploads + 1,000 HEAD requests; photo storage (≈ 1,000 × photo size) | one photo per delivery |
| CloudWatch Logs | a few MB ingested | JSON logs from each function |

**What drives the cost:** SNS email deliveries (they grow with the number of riders), photo storage (it grows over time), then Lambda and API requests. Compute is tiny because each function runs for milliseconds.

## Why these choices are cheap

- **arm64 Lambda:** costs less per millisecond than x86.
- **HTTP API instead of REST API:** costs less per request, and JWT authorization is built in.
- **DynamoDB on-demand:** no capacity to pay for at night.
- **Standard SQS:** not FIFO, because order isn't needed.
- **Photos never pass through Lambda or API Gateway:** no data processing is paid for large files.
- **Log retention of 14 days, and Intelligent-Tiering for photos older than 30 days.**
- **A monthly budget with alerts at 80% (actual) and 100% (forecast).**

## Entering the estimate in the AWS Pricing Calculator

Region: **Europe (Ireland)**. Assume, for example, 1,000 orders per month, 2 riders and 2 MB per photo:
- **Lambda:** 11,000 requests, arm64, 256 MB, 200 ms.
- **API Gateway HTTP API:** 7,000 requests.
- **DynamoDB on-demand:** 8,000 writes, 5,000 reads, 1 GB storage, PITR on.
- **EventBridge:** 2,000 custom events, 2,000 Pipes requests.
- **SQS:** 12,000 standard requests.
- **SNS:** 2,000 publishes, 3,000 email notifications.
- **S3 Standard:** 2 GB, 1,000 PUT, 1,000 HEAD/GET.
- **Secrets Manager:** 1 secret.
- **CloudWatch:** 1 alarm with 6 metrics, 0.1 GB logs.
- **Amplify Hosting:** 1 app, about 1 MB stored.
