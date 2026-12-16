# Verification record

This record lists only checks that were actually executed. Anything not listed has not been verified.

## 16 December 2026: Linux, Python 3.12.3

| Check | Command | Result |
| --- | --- | --- |
| Unit and in-process end-to-end tests | `python -m pytest` | 33 passed, 1 warning (12 before the manifest validator was added) |
| Lint | `python -m ruff check .` | All checks passed |
| Formatting | `python -m ruff format --check .` | Not enforced: 12 existing files would be reformatted; new `catalog/` files are formatted |
| Data product manifest | `python -m catalog.validate product.yaml` | Valid |
| Local demo | `DEMO_PORT=8799 bash scripts/demo.sh` | 100 accepted, 100 processed, 0 rejected; 5 programme rows |
| Terraform | `terraform fmt -check -recursive`, `init -backend=false`, `validate` (Terraform 1.12.2) | Formatted; configuration valid |
| Compose | `docker compose -f docker-compose.yml -f compose.dashboard.yml config --quiet` | Valid |
| GCP billing | `gcloud billing projects describe media-streaming-data-platform` | `billingEnabled: False` (deployment blocker) |
| GHCR packages | Anonymous registry API manifest and tag requests | Both images pullable without authentication; tags `latest` and `sha-<commit>` |

## GitHub Actions on `master`

| Workflow | Commit | Result |
| --- | --- | --- |
| CI (lint, tests, demo, both image builds, Terraform validate) | `432be28` | Success |
| Publish containers (GHCR) | `97c1349`, `432be28` | Success |
| Publish cloud image (Artifact Registry) | – | Not run: Workload Identity Federation and repository variables not configured |

## Not verified

Cloud Run, Pub/Sub, Dataflow, BigQuery, dbt, Cloud Monitoring, IAM bindings and Terraform apply have not been executed, because billing is not enabled. No load, performance or availability testing has been carried out. No test coverage is measured.

## Earlier record (repository generation, Python 3.13.5)

Pytest (9 tests at the time) passed and the 100-event demo succeeded. Ruff, Docker, Terraform provider validation, Dataflow, dbt and GitHub Actions were not run in that environment.
