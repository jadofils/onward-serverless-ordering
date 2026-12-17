# Decisions

Each decision is written in business terms, with the options I rejected and why.

## D1. Serverless and event-driven, with no servers or containers

- **Decision:** Lambda, API Gateway, DynamoDB, SQS, SNS, EventBridge and Amplify.
- **Why:** this fits Onward's three priorities:
  - grow without breaking (each part scales on its own);
  - control cost (nothing billed for compute when idle);
  - a small platform team (nothing to patch).
- **Rejected:**
  - **ECS or EC2 servers:** they are paid for all night, and the brief forbids managed servers.
  - **One Lambda function that does everything:** one fault would stop everything again.

## D2. Four parts that only communicate through events

- **Decision:** Orders, Deliveries, Rider alerts and Customer alerts. Each owns its data. Each publishes facts ("OrderPlaced", "OrderDelivered") and consumes the facts it needs through its own queue.
- **Why:** this is the CTO's rule. A broken part only lets its own queue grow, and nothing else waits for it.
- **Rejected:**
  - **Functions invoking each other:** this couples their failures together.
  - **One shared table:** the brief says each part keeps its own data, and a shared table becomes a hidden coupling.

## D3. An event is created from the saved record (stretch objective)

- **Decision:** DynamoDB Streams feed EventBridge Pipes, which put events on the bus (change data capture).
- **Why:** the function that takes an order only saves it. The announcement is made *from the committed row* by AWS, so there is no moment where an order is saved but its event is lost, even if the function crashes right after saving. The pipe retries for the whole 24-hour stream window, splits bad batches and sets failures aside.
- **Options compared:**

| Option | How it closes the gap | Why not chosen |
| --- | --- | --- |
| Save, then publish in the same function (dual write) | It doesn't: a crash between the two steps loses the event | Fails the requirement |
| Transactional outbox table plus a poller | Write the order and an outbox row in one transaction; a scheduled job publishes the rows | Works, but needs a scheduler that runs (and costs) even when idle, and a second write per order |
| **Change data capture (DynamoDB Streams and Pipes)** | The stream is the outbox: every committed change appears in order, exactly in the stream | **Chosen:** no extra code, no polling job, nothing running when idle |
| Event sourcing | The events are the source of truth | Far more complex than Onward needs |

## D4. One queue and one dead-letter queue per consumer

- **Decision:** EventBridge rules → SQS queue per consumer → Lambda, with a DLQ after 5 attempts and 14-day retention.
- **Why:** a queue keeps the work while a part is broken, so nothing it missed is forgotten. A message that can never succeed is set aside where it can be inspected, and can be sent back with one command.
- **Rejected:** EventBridge invoking Lambda directly. Retries are time-limited and there is no backlog to watch or drain.

## D5. Every handler is idempotent, and emails are recorded before they are sent

- **Decision:** deliveries are created with `attribute_not_exists`, and "delivered" is set only if the delivery is still OPEN. Each email is claimed in the `notifications-sent` table before it is sent.
- **Why:** SQS and EventBridge deliver *at least once*, so retries, redrives and replays will repeat messages. The Head of Operations asked that no customer gets the same email twice.
- **Accepted limit:** if a function dies in the milliseconds after SNS accepted an email but before it records "sent", a retry after the 50-second lock can send a second copy. This is the known limit of any at-least-once system.

## D6. Roles are Cognito groups, enforced in the backend

- **Decision:** two groups, `customers` and `riders`.
  - The post-confirmation trigger puts self-registered users in `customers`, and only for `ConfirmSignUp`.
  - Riders are created by the deployment with `AdminCreateUser` and added to `riders`.
  - Every API function checks the `cognito:groups` claim of the verified token.
  - A user in both groups is refused everywhere.
- **Why:** group membership is in the token signed by Cognito, so it can't be changed in the browser. Sign-up can never make anyone a rider.
- **Rejected:**
  - **A custom `role` attribute:** users can be allowed to write attributes, so it is easy to get wrong.
  - **Role checks only in the web page:** this isn't enforcement.

## D7. Riders see what and where, never who

- **Decision:** the deliveries index only projects `description` and `address`. The rider API returns `orderId`, `description`, `address` and `placedAt`. Rider emails contain no customer details. The `customerId` is an opaque ID used only on the event.
- **Why:** this is the Head of Security's requirement. No customer email address is stored in any table.

## D8. Customer emails use an SNS filter policy

- **Decision:** at sign-up, the customer's email is subscribed to one topic with the filter `customerId = <their id>`. The delivery email is published with that attribute.
- **Why:** only the customer who ordered receives it, and the notification code never handles an email address.
- **Rejected:** SES `SendEmail` to an address looked up from Cognito. It needs more permissions and more personal data in the code, and in the SES sandbox every address must be verified anyway.

## D9. Photos go straight from the browser to S3

- **Decision:** the API returns a presigned POST form limited to one key (`photos/<orderId>/<uuid>`), image types, 1 byte to 10 MB, and 5 minutes. The browser uploads directly. The completion function only checks that the object exists.
- **Why:** this is the Head of Security's requirement. Large files never pass through (or are paid for in) Onward's code. The bucket is private, with Block Public Access, no ACLs and HTTPS only. Nobody is ever given a download link, so a direct request for a photo is refused.

## D10. One template, two environments, SAM pipelines

- **Decision:** every name includes `${Environment}`, and Region and account come from pseudo parameters. `samconfig.toml` has `test` (eu-west-1) and `prod` (eu-central-1). `sam pipeline bootstrap` creates each stage's roles and artifact bucket. The GitHub Actions pipeline deploys test on every push to main, and prod only on a manual run with approval.
- **Why:** prod is deployed from the same template with no edits. Only the stage changes. The whole system can be rebuilt from the repository.

## D11. Inline IAM statements per function (SAM `Policies`)

- **Decision:** each function has its own role with only the actions it uses, on only its own resources. For example, `orders-create` has `dynamodb:PutItem` on the orders table and nothing else.
- **Why:** this is the SAM idiom, and it keeps each function's permissions next to the function. This gives least privilege per part, so no function can read another part's table.

## D12. Personal data and tokens stay out of Git

- **Decision:**
  - Rider emails and the alert email are deploy-time parameters (GitHub repository variables, or environment variables for `scripts/deploy.sh`).
  - Cognito generates and emails rider passwords.
  - The Amplify GitHub token is in Secrets Manager and read with `{{resolve:secretsmanager:...}}`.
  - The pipeline scans the whole Git history with gitleaks.
- **Why:** this follows the brief's rule and the Client Profile's "avoid long-lived credentials".
