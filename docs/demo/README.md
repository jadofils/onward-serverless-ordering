# Demo: proving each client check live

All commands use the deployed **test** environment.

```bash
export AWS_REGION=eu-west-1 ENV=test
STACK=onward-$ENV-ordering
out() { aws cloudformation describe-stacks --stack-name $STACK --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
API=$(out ApiUrl); WEB=$(out WebAppUrl); BUCKET=$(out PhotosBucketName)
q() { aws sqs get-queue-url --queue-name "onward-$ENV-$1" --query QueueUrl --output text; }
```

To call the API directly with a user's token, sign in on the web app, open the browser developer tools, and copy `access` from `sessionStorage.tokens`. Then set `CUSTOMER_TOKEN=...` or `RIDER_TOKEN=...`.

## 1. Sign-up, sign-in and roles

| Check | How to show it |
| --- | --- |
| A new customer signs up, confirms their email and signs in to the orders page | `$WEB` → **Create a customer account** → enter the code from the email → **My orders** appears |
| Seeded riders sign in and see rider screens | The riders got a "Your Onward rider account" email with a temporary password. Sign in, set a new password, and **Open orders** appears. |
| There is no way to sign up as a rider | Sign-up only ever adds `customers` (post-confirmation trigger). Check with `aws cognito-idp list-users-in-group --user-pool-id $(out UserPoolId) --group-name riders`, which lists only the seeded riders. |

## 2. The wrong role is refused by the backend, not just hidden

```bash
curl -s -o /dev/null -w "%{http_code}\n" "$API/deliveries"                                    # 401: no token
curl -s -w "\n%{http_code}\n" -H "Authorization: Bearer $CUSTOMER_TOKEN" "$API/deliveries"   # 403: customer calling a rider route
curl -s -w "\n%{http_code}\n" -H "Authorization: Bearer $RIDER_TOKEN" -X POST "$API/orders" \
     -H 'content-type: application/json' -d '{"description":"x","address":"y"}'              # 403: rider placing an order
```

## 3. An order alerts every rider and appears in their list

Place an order as the customer. Then:
- every rider receives the **"New Onward order waiting"** email (after confirming the SNS subscription once);
- the order appears in **Open orders** for every rider.

## 4. Completing an order emails only its customer

The rider picks a photo and clicks **Complete delivery**:
- only the customer who placed the order receives **"Your Onward order has been delivered"**;
- the customer's list shows **Delivered**.

Show the filter that makes this true:

```bash
aws sns list-subscriptions-by-topic --topic-arn $(aws sns list-topics --query "Topics[?ends_with(TopicArn,':onward-$ENV-notifications-customer-alerts')].TopicArn" --output text) \
  --query "Subscriptions[].SubscriptionArn" --output text | tr '\t' '\n' | grep -v Pending | head -1 \
  | xargs -I{} aws sns get-subscription-attributes --subscription-arn {} --query Attributes.FilterPolicy
```

## 5. Riders can't see customer details

```bash
curl -s -H "Authorization: Bearer $RIDER_TOKEN" "$API/deliveries" | python -m json.tool
# Only orderId, description, address, placedAt. No email, no name, no customer ID.
```

## 6. One part broken, the others keep working (the instructor picks the part)

Break a part by **pausing its queue consumer**, so messages stay in its queue:

```bash
part=notifications-rider-alert     # or: deliveries-register, notifications-customer-alert, orders-mark-delivered
UUID=$(aws lambda list-event-source-mappings --function-name onward-$ENV-$part --query "EventSourceMappings[0].UUID" --output text)
aws lambda update-event-source-mapping --uuid $UUID --no-enabled
```

To break the order-taking API, set its concurrency to 0 (requests then return an error):

```bash
aws lambda put-function-concurrency --function-name onward-$ENV-orders-create --reserved-concurrent-executions 0
```

While a part is broken, show the others still work. For example, with rider alerts paused:
- customers still place orders;
- riders still see and complete them;
- customers still get their delivery email;
- the backlog grows: `aws sqs get-queue-attributes --queue-url $(q notifications-rider-alerts) --attribute-names ApproximateNumberOfMessages`.

## 7. After the repair, the missed work is done once

```bash
aws lambda update-event-source-mapping --uuid $UUID --enabled
aws lambda delete-function-concurrency --function-name onward-$ENV-orders-create
```

The queue drains, and every missed email arrives **once**. If a part was failing (not paused) long enough for messages to reach its DLQ, send them back after the fix:

```bash
DLQ_ARN=$(aws sqs get-queue-attributes --queue-url $(q notifications-rider-alerts-dlq) --attribute-names QueueArn --query Attributes.QueueArn --output text)
aws sqs start-message-move-task --source-arn $DLQ_ARN     # back to the original queue
```

To prove nothing is sent twice, redrive or resend the same event again. No new email arrives, and the function's log shows the message was processed. The `onward-$ENV-notifications-sent` table has one `COMPLETED` row per order and alert.

## 8. A malformed message doesn't block good ones

```bash
aws events put-events --entries '[
 {"EventBusName":"onward-'$ENV'-ordering-events","Source":"onward.orders","DetailType":"OrderPlaced","Detail":"{\"note\":\"malformed: no orderId\"}"}]'
```

Place a real order straight after it: it is alerted and listed normally. After 5 attempts (about 5 minutes), the malformed message is in the DLQs and the **messages-set-aside** alarm emails operations:

```bash
aws sqs receive-message --queue-url $(q notifications-rider-alerts-dlq) --attribute-names ApproximateReceiveCount --query "Messages[].[Body,Attributes.ApproximateReceiveCount]"
aws logs filter-log-events --log-group-name /aws/lambda/onward-$ENV-notifications-rider-alert --filter-pattern '"failed message"' --query "events[].message" --max-items 3
# reason=Unprocessable: missing or invalid fields: orderId, description, address
```

## 9. Photos are private and never pass through the backend

```bash
KEY=$(aws s3api list-objects-v2 --bucket $BUCKET --prefix photos/ --query "Contents[0].Key" --output text)
curl -s -o /dev/null -w "%{http_code}\n" "https://$BUCKET.s3.$AWS_REGION.amazonaws.com/$KEY"   # 403: refused
aws s3api get-public-access-block --bucket $BUCKET
```

In the browser's network tab, the photo is a `POST` to `…s3.eu-west-1.amazonaws.com`, not to the API. The API calls carry only small JSON.

## 10. No credentials in the repository

- The pipeline's secret scan (gitleaks, whole history) passes.
- Rider passwords are generated and emailed by Cognito.
- Rider emails are deploy-time variables.
- The Amplify token is read from Secrets Manager.

```bash
git grep -nE 'ghp_|github_pat_|AKIA[0-9A-Z]{16}|BEGIN (RSA|OPENSSH|EC) PRIVATE KEY' -- ':!docs' || echo "nothing found"
```

## 11. Prod is deployable from the same template, and everything can be rebuilt

```bash
git diff --stat HEAD -- template.yaml      # no edits
RIDER_EMAILS=... ALERT_EMAIL=... scripts/deploy.sh prod   # same template, eu-central-1
```

See the [README](../../README.md#rebuild-from-the-repository) for the full rebuild steps.
