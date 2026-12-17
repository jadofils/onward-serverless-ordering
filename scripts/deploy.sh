#!/usr/bin/env bash
# Deploy one environment from your machine (the pipeline does the same from GitHub Actions).
#
#   RIDER_EMAILS="rider1@example.com,rider2@example.com" \
#   ALERT_EMAIL="ops@example.com" \
#   scripts/deploy.sh test        # or: prod
#
# The environment name picks the samconfig.toml section (stack name, Region, tags) and is passed
# to the template as Environment. Nothing in the template changes between test and prod.
# Before the first deploy in a Region, create the GitHub token secret there (see README).
set -euo pipefail

ENVIRONMENT="${1:?usage: scripts/deploy.sh test|prod}"
case "$ENVIRONMENT" in test|prod) ;; *) echo "environment must be test or prod" >&2; exit 1 ;; esac
: "${RIDER_EMAILS:?set RIDER_EMAILS to at least two comma-separated rider emails}"
: "${ALERT_EMAIL:?set ALERT_EMAIL to the address that receives alarms and budget alerts}"
REPO_URL="${REPO_URL:-$(git remote get-url origin | sed -E 's#^git@github.com:#https://github.com/#; s#\.git$##')}"

sam build
sam deploy --config-env "$ENVIRONMENT" --parameter-overrides \
  "Environment=$ENVIRONMENT" \
  "RiderEmails=$RIDER_EMAILS" \
  "AlertEmail=$ALERT_EMAIL" \
  "GitHubRepositoryUrl=$REPO_URL"
