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

## 16 December 2026: application logo and branding (Linux, Python 3.12.3, Streamlit 1.68.0)

| Check | Method | Result |
| --- | --- | --- |
| Branding tests | `python -m pytest tests/test_branding.py` | 10 passed: asset path, square RGBA PNG, world-readable mode, missing and unreadable fallback, README link, Docker context, `AppTest` render with the logo and with it missing |
| Full test suite | `python -m pytest` | 43 passed, 1 warning (Starlette `httpx` deprecation) |
| Lint and formatting of new files | `ruff check .`, `ruff format --check dashboard/components tests/test_branding.py` | Passed |
| Docker image | `docker build -f Dockerfile.dashboard`, then `AppTest` inside the container as `appuser` | Logo resolved at `/app/dashboard/assets/images/...`, rendered with no exceptions. The first build failed because the asset was mode `600`; fixed with `644`, a readability check in `resolve_logo` and a test |
| Browser rendering | Headless Chromium (Playwright) against `streamlit run`, `--theme.base light` and `dark` | Sidebar logo 44×44 px, collapsed header icon 40×40 px, page header logo 48×48 px (source 1254×1254, so aspect preserved). Favicon `<link>` points to the served logo PNG. Tab title "Media Streaming Data Platform". Sidebar collapses and re-expands with its controls intact. Screenshots reviewed in both themes |
| README image | Relative path checked by test | Resolves to the asset in the repository. Not viewed on github.com, because the change is not pushed |

The logo is not clickable: the app has a single page, and Streamlit makes the logo a home link only in multipage apps (see [ui-components.md](ui-components.md)). Browser-level favicon rendering in tab strips was not inspected visually.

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
