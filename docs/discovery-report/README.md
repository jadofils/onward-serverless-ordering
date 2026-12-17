# Discovery Report: From Order to Doorstep Without Dropping a Parcel

| | |
| --- | --- |
| Lab | Week 6 Lab 1: From Order to Doorstep Without Dropping a Parcel |
| Name | Jado Fils SEZIKEYE |
| Date | 2026-12-17 |
| Client | Onward Logistics (see the [Client Profile](../client-profile/README.md)) |

## 1. What I found

### The client's need

Onward needs customers to order and riders to deliver through one app, so that a fault in any one part (taking orders, telling riders, completing deliveries, telling customers) never stops the others. Work a broken part missed must be finished later, without losing it and without sending anyone the same email twice. And Onward should pay nothing for computing power when nobody is using the app.

### Solutions that exist

| Solution | How it works | Trade-off for this client |
| --- | --- | --- |
| **One server application (monolith)** | One program on servers or containers does everything in one request: saves the order, emails the riders, then answers the customer. | **Strength:** simple to understand, one codebase. **Weakness:** this is exactly the system that failed. If the email step fails or is slow, the order request fails too. Servers are paid for all night, and someone must patch and scale them. |
| **Services that call each other directly (synchronous microservices)** | Separate services for orders, deliveries and email, but each one calls the next over HTTP. | **Strength:** parts can be deployed separately. **Weakness:** a call chain fails if any link is down, so faults still spread. It needs retries and timeouts everywhere, and usually still runs on servers. |
| **Serverless, event-driven parts (chosen)** | Each part saves its own data and announces what happened ("order placed", "order delivered"). Other parts react through queues. AWS runs the code only when there is work. | **Strength:** a broken part only lets its queue fill up, and nothing else stops. Nothing runs or is billed for compute when idle, and it scales per request. **Weakness:** the flow is spread over many small pieces, so it needs good naming, alarms and an explanation of how it fits together (this report and the architecture page). |

#### Two approaches compared: server-based and serverless event-driven

| Concern | Traditional server-based approach | Serverless event-driven approach (my design) |
| --- | --- | --- |
| **Failure behaviour** | One request runs every step in turn. An email outage makes order requests fail or hang, which is the incident Onward already had. | Taking an order only saves it. Alerts happen later, from a queue. A broken part leaves its messages waiting in its own queue, and the other parts keep working. |
| **Recovering missed work** | Work that failed is usually lost unless someone builds a job table and a retry system. | Queues keep messages for up to 14 days. A message that keeps failing is set aside in a dead-letter queue and sent back with one command after the fix. A record of sent emails stops duplicates. |
| **Cost when idle** | Servers, load balancers and databases are billed every hour, night and day. | Lambda, API Gateway, DynamoDB on-demand, SQS, SNS and EventBridge charge per request, so idle compute is free. A few small fixed items remain (see [cost](../cost/README.md)). |
| **Cost under load** | You pay for peak capacity all the time, or risk running out on a sales day. | Cost grows per order: a fixed number of requests and writes per order, listed in the cost page. |
| **Scaling** | Add servers ahead of time, or configure auto scaling and wait minutes for it. | Each Lambda function scales on its own within seconds. Queues absorb bursts, so a slow part simply works through its backlog. |
| **Work of running it** | Patching operating systems and runtimes, capacity planning, and on-call for servers. | No servers to patch. AWS manages the runtime, scaling and availability across zones. The team runs code and alarms. |

### What happens with no solution

- **Lost sales and trust on peak days:** Onward has already had this. An email fault blocked orders on a busy sales day, so revenue was lost exactly when demand was highest. Customers who can't order go to a competitor.
- **Parcels that never move:** if a rider is never told about an order, the parcel sits in a warehouse. Onward pays for storage and a refund, and loses the customer.
- **Duplicate or missing emails:** a customer who receives the same "delivered" email three times, or none at all, stops trusting the tracking. Onward says trust is its product.
- **Privacy and legal exposure:** if riders can see customers' contact details, or delivery photos are open to anyone, Onward breaks data protection rules in its markets.
- **Real example of one fault stopping everything:** in May 2017, a power problem at a British Airways data centre cascaded through tightly connected systems. Check-in, baggage and flight operations stopped for days, about 75,000 passengers were affected, and the cost was reported at around £58 million. One failing part stopped all the parts that depended on it.

### Sources

- [AWS Well-Architected Serverless Applications Lens](https://docs.aws.amazon.com/wellarchitected/latest/serverless-applications-lens/welcome.html)
- [Amazon SQS dead-letter queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html)
- [Using Lambda with Amazon SQS: reporting batch item failures](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-errorhandling.html)
- [Amazon EventBridge Pipes](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-pipes.html)
- [Change data capture for DynamoDB Streams](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Streams.html)
- [Transactional outbox pattern (AWS Prescriptive Guidance)](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html)
- [Making retries safe with idempotent APIs (Amazon Builders' Library)](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)
- [Amazon Cognito user pool groups](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-user-groups.html)
- [Amazon SNS subscription filter policies](https://docs.aws.amazon.com/sns/latest/dg/sns-subscription-filter-policies.html)
- [Uploading objects with presigned URLs / POST policies (Amazon S3)](https://docs.aws.amazon.com/AmazonS3/latest/userguide/PresignedUrlUploadObject.html)
- [AWS SAM pipelines (sam pipeline bootstrap and init)](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/serverless-generating-example-ci-cd.html)
- [AWS Amplify Hosting](https://docs.aws.amazon.com/amplify/latest/userguide/welcome.html)
- British Airways IT failure, May 2017: BBC News, "BA says IT meltdown cost £58m"

## 2. The business value of my solution

### My chosen approach

I chose a **serverless, event-driven design with four parts**:
- **Orders** takes and stores orders.
- **Deliveries** gives riders open orders and completes them with a photo.
- **Rider alerts** emails all riders about new orders.
- **Customer alerts** emails one customer when their order is delivered.

Each part has its own data store, and the parts never call each other. A part announces what happened on an event bus ("OrderPlaced", "OrderDelivered"). Every part that cares gets its own queue of those announcements.

This suits Onward better than the alternatives because:
- **A fault stays inside one part.** A broken part only lets its queue grow, and the others don't notice. That's what the CTO asked for.
- **Nothing is forgotten.** Queues keep the work until the part recovers, and a record of sent emails makes a repeated message harmless.
- **No servers.** Nothing to patch, and nothing billed for compute at night. That's what the Finance Lead and the small platform team need.

### Components I need, the service I chose, and what I rejected

| Capability | Service chosen | How it is configured | Options rejected, and why |
| --- | --- | --- | --- |
| **Know who a user is and their role** | Amazon Cognito user pool, with two groups: `customers` and `riders` | Self sign-up is open, and a post-confirmation trigger puts every self-registered user into `customers` only. Riders are created by the deployment (an admin API call) into `riders`. Group membership is in the signed token and users can't change it. Sign-in uses the hosted login page with the authorization code flow and PKCE. | **IAM users:** meant for staff, not public customers. **My own user table:** I would have to store and protect passwords myself. **A role attribute set by the user:** the user could edit it from the browser. |
| **Enforce roles on the backend** | Amazon API Gateway HTTP API with a JWT authorizer, plus a group check in every function | The API refuses calls without a valid Cognito token (401). Each function then checks the `cognito:groups` claim and refuses the wrong role (403), whatever the web page does. | **REST API with a Cognito authorizer:** costs more per request, and still doesn't check groups. **Checking roles only in the web page:** anyone can call the API directly, so this isn't enforcement. |
| **Run code** | AWS Lambda (Python 3.13, arm64) | One small function per job (11 in total), each with its own permissions. It is billed per request and per millisecond. | **ECS/EC2:** servers or containers that run and cost money all the time, which is forbidden by the brief. **Step Functions:** not needed. Each job is a single step. |
| **Hold each part's data** | Amazon DynamoDB, one table per part (orders, deliveries, notification records) | On-demand capacity (nothing billed when idle), point-in-time recovery, encryption at rest. The orders and deliveries tables have streams turned on. | **RDS:** an always-on database, billed when idle. **One shared table:** the brief says each part keeps its own data. |
| **Announce what happened** | Amazon EventBridge custom event bus, with an archive | Events `OrderPlaced` (source `onward.orders`) and `OrderDelivered` (source `onward.deliveries`). Rules route each event type to the queue of every part that reacts. The archive keeps events so they can be replayed. | **SNS as the bus:** works, but routing by event content and replay need more setup. **Direct Lambda invokes:** this is exactly the coupling the brief forbids. |
| **Never leave a saved order unannounced (stretch)** | DynamoDB Streams with Amazon EventBridge Pipes (change data capture) | A pipe reads each new order from the orders table's stream and puts `OrderPlaced` on the bus. A second pipe does the same for `OrderDelivered` from the deliveries table. The event is created *from the saved record*, so there is no gap between saving and announcing. | **Save, then publish in the same function (dual write):** if the function dies between the two steps, the order is saved but never announced. **Outbox table plus a polling job:** works, but adds a scheduler and a second write. A stream already is a reliable outbox. |
| **Deliver each event reliably to each part** | Amazon SQS standard queue per consumer, each with a dead-letter queue | 14-day retention, visibility timeout of 6× the function timeout, `maxReceiveCount` 5, then the dead-letter queue. Lambda reports partial batch failures, so one bad message never blocks the good ones. | **EventBridge invoking Lambda directly:** a broken function would be retried for only a limited time and then the event would be dropped or set aside, and there is no backlog to watch. **FIFO queues:** ordering is not needed and they cost more. |
| **Make repeated messages harmless** | A DynamoDB idempotency table in the notifications part | Before sending an email, the function records `rider-alert#<orderId>` or `customer-alert#<orderId>` with a conditional write. A second copy of the message finds the record and sends nothing. | **Trusting "exactly once" delivery:** SQS standard and EventBridge deliver *at least once*, so duplicates must be expected. |
| **Email all riders** | Amazon SNS topic `rider-alerts`, with one email subscription per rider | The deployment subscribes each seeded rider. The rider confirms once by clicking the AWS email link, and nothing else is needed. | **Amazon SES:** in sandbox, every recipient must be verified separately. It's better for branded mail, but heavier to set up for a fan-out to a list. |
| **Email only the one customer** | Amazon SNS topic `customer-alerts`, with a **filter policy** per subscription | At sign-up, the customer's email is subscribed with the filter `customerId = <their id>`. The delivery email is published with that attribute, so only that customer receives it. The notification code never sees an email address. | **SES:** works too, but the code would need to read the customer's email address from Cognito, so more parts would touch personal data. |
| **Store photos without passing through my code** | Amazon S3 private bucket, with a presigned POST from a Lambda function | The rider asks for an upload form and the browser sends the photo **straight to S3**. The form is signed for one key, image types only, up to 10 MB, and expires in 5 minutes. Block Public Access is on, ACLs are disabled, HTTPS is required, and nobody gets a download link. | **Uploading through API Gateway or Lambda:** 10 MB payload limits, and Onward would pay to move large files through its own code. **A public bucket:** anyone could view the photos. |
| **Host the web app** | AWS Amplify Hosting, connected to the repository | Built from `frontend/` on each push. The build writes the API URL and Cognito settings into `config.js` from branch environment variables. The GitHub token is in AWS Secrets Manager and read with a dynamic reference. | **S3 plus CloudFront by hand:** the brief asks for Amplify. |
| **Define and deploy everything** | AWS SAM, one template, with `sam pipeline` (GitHub Actions and OIDC) | `samconfig.toml` has a `test` environment (eu-west-1) and a `prod` environment (eu-central-1). Every name includes the environment, and no Region or account is hard-coded, so prod deploys from the same template with no edits. | **Separate templates per environment:** they would drift apart. **Deploying by hand from a laptop:** not repeatable or auditable. |
| **Know when something is wrong and what it costs** | Amazon CloudWatch (one alarm on all dead-letter queues) plus AWS Budgets | The alarm emails the operations address when any message is set aside. A monthly budget alert goes to the owner. | **Container Insights or X-Ray everywhere:** extra cost that a lab-sized system doesn't need. |

### How it fits together: from an order to a customer being told

1. **The customer places an order.** The browser calls `POST /orders` with its Cognito token. API Gateway checks the token, and the function checks the `customers` group, saves the order in the **orders table** and answers at once. Nothing else happens in this request, so a broken email system can't block it.
2. **The order is announced.** The orders table stream sees the new row. **Pipe 1** turns it into an `OrderPlaced` event on the bus. If the bus is unavailable, the pipe keeps retrying while the record is in the stream (24 hours), so the saved order can't be skipped.
3. **The bus fans out.** One rule copies `OrderPlaced` into two queues: **rider alerts** and **deliveries**.
4. **Riders are told.** The rider-alerts function reads its queue, records `rider-alert#<orderId>`, and publishes once to the riders' SNS topic. Every subscribed rider gets an email.
5. **Riders see the order.** The deliveries function reads its own queue and stores an **open delivery** (order number, what and where, but no customer details).
6. **A rider completes it.** The rider app asks `POST /deliveries/{id}/photo-upload` for a signed upload form, sends the photo **directly to S3**, then calls `POST /deliveries/{id}/complete`. The function checks that the photo exists and marks the delivery `DELIVERED`.
7. **The delivery is announced.** **Pipe 2** sees the change from OPEN to DELIVERED in the deliveries stream and puts `OrderDelivered` on the bus.
8. **The customer is told, and the order is updated.** One rule copies `OrderDelivered` into two queues:
   - **customer alerts** records `customer-alert#<orderId>` and publishes once with `customerId`, so SNS emails only that customer;
   - **orders** marks the order `DELIVERED` in the orders table, so the customer sees it in the app.

**If a part on the way is broken, slow, or sends a message twice:**

| Situation | What happens |
| --- | --- |
| **Rider alerts are broken** | Orders are still taken and deliveries still appear for riders. Alerts wait in the rider-alerts queue for up to 14 days. If the function keeps failing, each message moves to its dead-letter queue after 5 attempts and the alarm emails operations. After the fix, one command (`start-message-move-task`) sends them back, and the idempotency record stops any rider from getting an alert twice. |
| **Customer alerts are broken** | Riders still deliver, and orders are still marked delivered. Customer emails wait in their queue the same way. |
| **Taking orders is broken** | Riders can still see and complete open orders, and customers whose orders are delivered are still told. |
| **Completing deliveries is broken** | Customers can still order and riders are still alerted. Completed deliveries resume when it is fixed. |
| **Slow consumer** | Its queue simply grows, and it catches up later. No other part waits for it. |
| **Duplicate message** | SQS and EventBridge can deliver a message more than once. Each handler is idempotent: an existing delivery isn't created again, "delivered" is set only once, and emails are sent only if no record exists yet. |
| **Malformed message** | The function reports only that message as failed. The good messages in the same batch succeed. After 5 attempts the bad one moves to the dead-letter queue, and its error is in the function's logs. |

## Who benefits, and how I will know

| Stakeholder | What they asked for | How my design meets it | Key settings | How I would know |
| --- | --- | --- | --- | --- |
| **CTO** | A fault in one part never stops the others, and nothing is forgotten | Parts are connected only by events and queues, with no direct calls. There is one queue per consumer, with dead-letter queues and redrive. | `maxReceiveCount: 5`, 14-day retention, `ReportBatchItemFailures`, EventBridge archive | Live demo: disable rider alerts, place orders (they still succeed), re-enable it, and all alerts arrive once. |
| **Head of Operations** | Every order reaches the riders; every delivery is confirmed once | Change data capture (stream and pipe) so a saved order is always announced. Idempotency records so each email is sent only once. | DynamoDB Streams `NEW_IMAGE` / `NEW_AND_OLD_IMAGES`, idempotency table with a conditional write and TTL | Each test order produces exactly one rider email per rider and one customer email, even after a redrive. |
| **Head of Security** | Separate roles that can't be faked; riders don't see customer details; private photos with no traffic through our code | Cognito groups are enforced by the API and each function. Rider sign-up is impossible. Riders only get order number, item and address. Photos go straight to a private S3 bucket. | JWT authorizer, a `cognito:groups` check, presigned POST conditions, Block Public Access, a deny-non-HTTPS policy | A customer token calling `GET /deliveries` gets **403**. A direct photo URL gets **403**. The rider API response contains no email or customer ID. |
| **Finance Lead** | Cost when idle and per 1,000 orders, and why | Everything is billed per request. The fixed items are listed. Usage per 1,000 orders is counted. | On-demand DynamoDB, Lambda on arm64, HTTP API, budget alert | The [cost page](../cost/README.md) and the AWS Pricing Calculator estimate |

## Limits and risks of my design

- **Email confirmation:** riders and customers must confirm an SNS subscription email before they get mail. The brief accepts this. SNS emails are plain text and contain an unsubscribe link.
- **Cognito's built-in email** is limited to a small daily number of messages. A real launch would use Amazon SES as Cognito's email sender.
- **The stream window is 24 hours.** If the event bus were unavailable for longer than that, a saved order could still go unannounced. The pipe failure metric and the dead-letter-queue alarm make this visible long before.
- **The idempotency record** is written before the email and finished after it. If the function crashes after SNS accepted the email but before it records "done", a retry after the lock expires can send a second email. This window is milliseconds, and it is the accepted limit of every at-least-once system.
- **The SAM pipeline's CloudFormation execution role** is broad by default. A production setup would scope it down.
