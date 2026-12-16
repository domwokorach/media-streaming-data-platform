#!/usr/bin/env bash
# Run from an authenticated Python 3.11 environment with Beam installed.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${GCP_PROJECT:?Set GCP_PROJECT}"
REGION="${GCP_REGION:-europe-west2}"
tf() { terraform -chdir=infrastructure output -raw "$1"; }
BUCKET="$(tf staging_bucket)"
python -m pipelines.streaming \
  --runner=DataflowRunner --project="$GCP_PROJECT" --region="$REGION" \
  --job_name="media-stream-$(date -u +%Y%m%d-%H%M%S)" \
  --subscription="$(tf subscription)" --table="$(tf raw_table)" \
  --rejected-topic="$(tf rejected_topic)" \
  --service_account_email="$(tf worker_service_account)" \
  --staging_location="gs://$BUCKET/staging" --temp_location="gs://$BUCKET/temp" \
  --setup_file=./setup.py --requirements_file=./pipelines/requirements.txt \
  --num_workers=1 --max_num_workers=2 --enable_streaming_engine
