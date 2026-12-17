# Architecture

One SAM template (`template.yaml`) builds everything in one Region per environment:
- **test** in eu-west-1 (deployed);
- **prod** in eu-central-1 (same template, not deployed).

## Diagram

```mermaid
flowchart LR
  subgraph Public["Public (internet)"]
    C([Customer browser])
    R([Rider browser])
  end

  subgraph Edge["Public endpoints, all need sign-in except the web page"]
    WEB[Amplify Hosting<br/>web app]
    COG[Cognito hosted sign-in<br/>groups: customers, riders]
    API[API Gateway HTTP API<br/>JWT authorizer]
  end

  subgraph Orders["Orders part"]
    OC[λ orders-create]
    OL[λ orders-list]
    OT[(DynamoDB<br/>orders)]
    OQ[[SQS orders-inbox<br/>+ DLQ]]
    OM[λ orders-mark-delivered]
  end

  subgraph Deliveries["Deliveries part"]
    DL[λ deliveries-list-open]
    DU[λ deliveries-photo-upload]
    DC[λ deliveries-complete]
    DT[(DynamoDB<br/>deliveries)]
    DQ[[SQS deliveries-inbox<br/>+ DLQ]]
    DR[λ deliveries-register]
    S3[(S3 photos<br/>private)]
  end

  subgraph Bus["Events"]
    P1{{Pipe: orders stream<br/>→ OrderPlaced}}
    P2{{Pipe: deliveries stream<br/>→ OrderDelivered}}
    EB((EventBridge bus<br/>+ archive))
  end

  subgraph Notify["Notifications part"]
    RQ[[SQS rider-alerts<br/>+ DLQ]]
    RA[λ rider-alert]
    CQ[[SQS customer-alerts<br/>+ DLQ]]
    CA[λ customer-alert]
    IT[(DynamoDB<br/>notifications-sent)]
    RT[/SNS rider-alerts/]
    CT[/SNS customer-alerts<br/>filter: customerId/]
  end

  C --> WEB
  R --> WEB
  C -- sign up / sign in --> COG
  R -- sign in only --> COG
  C -- token --> API
  R -- token --> API
  API --> OC & OL
  API --> DL & DU & DC
  OC --> OT
  OL --> OT
  OT -. stream .-> P1 --> EB
  EB -- OrderPlaced --> DQ --> DR --> DT
  EB -- OrderPlaced --> RQ --> RA --> RT -- email --> R
  RA <--> IT
  DL --> DT
  DU -. signed form .-> R
  R -- photo, straight upload --> S3
  DC -- photo exists? --> S3
  DC --> DT
  DT -. stream .-> P2 --> EB
  EB -- OrderDelivered --> OQ --> OM --> OT
  EB -- OrderDelivered --> CQ --> CA --> CT -- email, only this customer --> C
  CA <--> IT
```

## What is public and what is private

| Public | Private (no public access at all) |
| --- | --- |
| Amplify web app (static files only) | All DynamoDB tables (orders, deliveries, notifications-sent) |
| Cognito hosted sign-in. Sign-up only ever creates **customers**. | All SQS queues and dead-letter queues |
| API Gateway HTTP API. **Every route needs a valid token** (401 without one) **and the right group** (403 otherwise). | EventBridge bus, archive and pipes |
| The S3 upload endpoint, **only with a signed form** valid for one key, one image, 10 MB and 5 minutes | S3 photos bucket: Block Public Access, ACLs disabled, HTTPS only, no read access for anyone outside the account |
| | SNS topics (only the functions can publish) |

## The parts and their data

| Part | Responsibility | Its own data | Listens to | Announces |
| --- | --- | --- | --- | --- |
| **Orders** | Take orders; show customers their orders | `onward-<env>-orders` | `OrderDelivered` (to mark its order delivered) | `OrderPlaced` (pipe on its stream) |
| **Deliveries** | Show riders open orders; take the photo; complete the delivery | `onward-<env>-deliveries`, photos bucket | `OrderPlaced` | `OrderDelivered` (pipe on its stream) |
| **Rider alerts** | Email every rider about a new order, once | `onward-<env>-notifications-sent` | `OrderPlaced` | (emails only) |
| **Customer alerts** | Email only the ordering customer, once | `onward-<env>-notifications-sent` | `OrderDelivered` | (emails only) |
| **Identity** | Who is who: customers sign up, riders are seeded | Cognito user pool | (Cognito trigger, deployment) | (none) |

No part reads another part's table, and no function calls another function. The only links are events on the bus.

## Event contracts

| Event | Source | Detail fields | Consumers |
| --- | --- | --- | --- |
| `OrderPlaced` | `onward.orders` | `orderId`, `customerId` (opaque ID), `description`, `address`, `placedAt` | deliveries-inbox, rider-alerts |
| `OrderDelivered` | `onward.deliveries` | `orderId`, `customerId`, `description`, `deliveredAt` | orders-inbox, customer-alerts |

## What happens to each flow when one part fails

| Broken part | Taking orders | Rider alerts | Riders see / complete orders | Customer alerts | Orders marked delivered | When repaired |
| --- | --- | --- | --- | --- | --- | --- |
| **Orders API** (create/list) | ❌ | ✅ for earlier orders | ✅ | ✅ | ✅ (its inbox waits if `mark-delivered` is down) | Customers retry. Nothing is half-done, because an order is either saved or not. |
| **Rider alerts** | ✅ | ❌, messages wait in the queue | ✅ | ✅ | ✅ | The queue drains. Messages in the DLQ are redriven, and the idempotency table stops duplicates. |
| **Deliveries** (register/API) | ✅ | ✅ | ❌, OrderPlaced waits in deliveries-inbox | ✅ for earlier deliveries | ✅ | The inbox drains and open orders appear. Duplicates are ignored. |
| **Customer alerts** | ✅ | ✅ | ✅ | ❌, messages wait in the queue | ✅ | The queue drains or is redriven. Each customer gets one email. |
| **Orders mark-delivered** | ✅ | ✅ | ✅ | ✅ | ❌, events wait in orders-inbox | Orders are marked delivered. Setting DELIVERED twice is harmless. |
| **Event bus / pipe** | ✅ (saved) | waits | waits | waits | waits | The pipe retries from the table stream (24 h). After that, the pipe DLQ holds the batch position. Events reaching the bus are archived for replay. |

## Reliability settings (every message path)

| Setting | Value | Why |
| --- | --- | --- |
| Queue message retention | 14 days | A broken part can be fixed days later without losing work |
| Visibility timeout | 60 s (6× the 10 s function timeout) | A message isn't handed to a second worker while the first is still on it |
| `maxReceiveCount` | 5, then the DLQ | A message that can never succeed stops blocking and is set aside to inspect |
| `ReportBatchItemFailures` | on | Only the failed message is retried, never the good ones in the same batch |
| DLQ redrive | `RedriveAllowPolicy` byQueue | One command (`start-message-move-task`) puts set-aside messages back after a fix |
| EventBridge target retry | 185 attempts / 24 h, then `event-delivery-dlq` | Covers a queue being briefly unavailable |
| Pipe retry | 185 attempts, record age unlimited (stream keeps 24 h), bisect bad batches, then `pipe-failures-dlq` | A saved change is always announced (the stretch objective) |
| Idempotency | conditional write on `rider-alert#<orderId>` / `customer-alert#<orderId>` | A repeated message sends no second email |
| Alarm | Any message in any DLQ → email to operations | Nothing waits unnoticed |
