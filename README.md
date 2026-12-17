# Onward Logistics: from order to doorstep (Week 6 Lab 1)

A serverless, event-driven ordering and delivery system:
- customers order;
- every rider is emailed;
- a rider completes the delivery with a photo;
- only that customer is emailed.

It has four parts that never call each other and each keep their own data. A fault in one part never stops the others, and work a broken part missed is done once it recovers, with no duplicate emails.

Everything is defined in one AWS SAM template, including the Amplify-hosted web app. The same template deploys **test (eu-west-1)** and **prod (eu-central-1)** with no edits.

| | |
| --- | --- |
| Discovery report | [docs/discovery-report](docs/discovery-report/README.md) |
| Architecture diagram | [docs/architecture](docs/architecture/README.md) |
| Decisions | [docs/decisions](docs/decisions/README.md) |
| Cost | [docs/cost](docs/cost/README.md) |
| Live demo checks | [docs/demo](docs/demo/README.md) |

## How it works

```
customer ─► API ─► Orders table ─stream/pipe─► OrderPlaced ─┬─► deliveries-inbox ─► Deliveries table (open orders for riders)
                                                            └─► rider-alerts ──────► SNS ─► every rider (email, once)
rider ─► API ─► Deliveries table ─stream/pipe─► OrderDelivered ─┬─► orders-inbox ────► Orders table (marked delivered)
   └─ photo straight to S3 (signed form)                        └─► customer-alerts ─► SNS ─► only that customer (email, once)
```

## Repository layout

| Path | What it is |
| --- | --- |
| `template.yaml` | The whole system: Cognito, API, functions, tables, bus, pipes, queues, topics, bucket, Amplify, alarm, budget |
| `samconfig.toml` | Two environments: `test` (eu-west-1) and `prod` (eu-central-1) |
| `src/orders/` | Orders part: `api.py` (place and list orders), `events.py` (mark delivered) |
| `src/deliveries/` | Deliveries part: `api.py` (open orders, photo upload form, complete), `events.py` (register delivery) |
| `src/notifications/` | Rider and customer email alerts, sent once each |
| `src/identity/` | Cognito post-confirmation trigger (customers) and rider seeding (custom resource) |
| `layers/common/` | Shared helpers: role check, HTTP responses, per-message batch processing, idempotency |
| `frontend/` | One minimal web app for both roles (plain HTML and JS) |
| `tests/` | Unit tests (no AWS needed) |
| `.github/workflows/pipeline.yaml` | SAM pipeline: checks → build → deploy test; manual, approved deploy to prod |
| `scripts/deploy.sh` | Deploy one environment from a laptop |

## Deploy

### One-time setup per Region

> **Credentials:** run the setup with standard temporary credentials, from IAM Identity Center (`aws configure sso`) or an assumed role. CloudFormation can't create resources with `aws login` console-session credentials: every resource fails with "The security token included in the request is invalid". After setup, the GitHub pipeline deploys with its own OIDC role.

1. **GitHub token for Amplify.** Create a fine-grained GitHub token with read-only access to this repository (Contents and Metadata: read; Webhooks: read and write, so Amplify can build on push). Store it **without writing it to a file or to Git**:

   ```bash
   aws secretsmanager create-secret --region eu-west-1 --name onward-github-amplify-token \
     --secret-string "$(read -rsp 'GitHub token: ' t; echo "$t")"
   ```

2. **SAM pipeline stage** (roles and artifact bucket for the pipeline, GitHub OIDC, no keys):

   ```bash
   sam pipeline bootstrap --stage test --region eu-west-1 \
     --permissions-provider oidc --oidc-provider github-actions \
     --oidc-provider-url https://token.actions.githubusercontent.com --oidc-client-id sts.amazonaws.com \
     --github-org <owner> --github-repo <repo> --deployment-branch main --no-interactive
   ```

   Put the outputs in GitHub repository **variables**:
   - `TEST_PIPELINE_EXECUTION_ROLE`, `TEST_CLOUDFORMATION_EXECUTION_ROLE` and `TEST_ARTIFACTS_BUCKET`;
   - `TEST_RIDER_EMAILS` (at least two, comma-separated) and `ALERT_EMAIL`.

### Deploy

- **Pipeline:** push to `main`. Checks run, then the build, then the test deployment.
- **Laptop:** `RIDER_EMAILS="r1@example.com,r2@example.com" ALERT_EMAIL="ops@example.com" scripts/deploy.sh test`

Then start the first web build. Later pushes build automatically.

```bash
aws amplify start-job --region eu-west-1 --app-id <AmplifyAppId output> --branch-name main --job-type RELEASE
```

After deploying:
- each rider receives a Cognito email with a temporary password, and an SNS "confirm subscription" email;
- `ALERT_EMAIL` receives an SNS confirmation for the operations alarm.

### Prod (same template, no edits)

The prod stage only differs in **Region and names**, which all come from the environment name. To deploy it:
1. create the token secret in eu-central-1;
2. run `sam pipeline bootstrap --stage prod --region eu-central-1 …`;
3. add the `PROD_*` variables;
4. run the pipeline manually with **deploy-prod**, or run `scripts/deploy.sh prod`.

## Rebuild from the repository

Everything except the token secret and the pipeline bootstrap is in `template.yaml`. Rebuilding is: the token secret, then the bootstrap, then a deploy, then the first Amplify build. The tables and the photo bucket are kept (`Retain`) if the stack is deleted, because they hold business records.

## Run the tests

```bash
uv venv --python 3.13 .venv && uv pip install --python .venv -r requirements-dev.txt
.venv/Scripts/python -m pytest -q tests     # (.venv/bin/python on Linux/macOS)
sam validate --lint
```
