# Contributing

Thank you for improving the platform. This guide covers setup, standards and the pull request process.

## Development setup

```bash
python3.12 -m venv .venv && source .venv/bin/activate   # Python 3.11-3.13 are supported
make install        # editable install with the dev and dashboard extras
make lint test      # Ruff and pytest
make dashboard      # http://127.0.0.1:8501
make help           # every Make target
```

Terraform 1.6 or later is needed for `make infra-validate`, and Docker for `make dashboard-docker`. Tests need no network access and no cloud account.

## Coding standards

- Python 3.11+, formatted for a 100-character line, and `ruff check .` clean (rules `E4`, `E7`, `E9`, `F`, `I`).
- Keep modules small and single-purpose. Prefer plain functions and dataclasses over class hierarchies.
- Validate at boundaries with Pydantic (`extra="forbid"`). Parse YAML only with `yaml.safe_load`.
- Never run shell commands built from user input, and never add Terraform execution to the dashboard.
- Never commit credentials, `.env` files, `terraform.tfstate` or `*.tfvars`. `tests/test_security.py` scans committed files for common token formats.
- Business rules belong in `catalog/` (the service layer), not in Streamlit pages, so the CLI and UI behave the same.

## UI component standards

- Reuse a component from `dashboard/components/` before writing UI in a page. If two pages need the same UI, make it a component.
- Use Streamlit's native elements and theming. Do not add custom CSS, JavaScript or DOM manipulation.
- Every page starts with `header(key, description)` and is registered in `dashboard/navigation.py`.
- Show status with an icon and text, never colour alone. Give non-obvious controls a `help=` tooltip.
- Never show a number without its kind and source. Use `unavailable(...)` when a value is not measured. Do not invent, estimate or simulate production metrics.
- Handle empty, loading and error states with `dashboard/components/states.py`.
- Pages must render with no local data and no integrations configured.

## Icon usage

- Use `icon("name")` from `dashboard/components/icons.py`. Add new names to `REGISTRY` in the right category.
- Do not hard-code `:material/...:` shortcodes or use emoji in the interface. `tests/test_icons.py` enforces both.
- See [docs/material-symbols.md](docs/material-symbols.md).

## Testing requirements

- Add or update tests with every change. Service-layer logic needs unit tests, and UI changes need an AppTest test (see `tests/test_dashboard.py` and `tests/test_components.py`).
- Mock external services. Tests must never call Google Cloud or the GitHub API, or create billable resources.
- Run `make coverage` and keep new code covered. Explain any gap in the pull request.
- If you change the Terraform module, run `make infra-validate` and keep `planned_resources()` in `catalog/terraform.py` in step (a test compares them).

## Commit conventions

Use [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `ci:`, `chore:`, with an optional scope, for example `feat(self-service): add change requests`. Keep commits focused, and write the subject in the imperative.

## Pull request process

1. Branch from `master` (`feat/...`, `fix/...`, `docs/...`).
2. Make sure `make lint test validate-products` passes, plus `make infra-validate` if you touched Terraform.
3. Open a pull request that says what changed, why, how it was tested, and anything not verified.
4. CI must pass: lint, tests with coverage, UI smoke tests, manifest validation, the demo, dependency audit, secret scan, image builds and scans, and Terraform validation.
5. Changes to `catalogue/policy.yaml`, `.github/workflows/` or `infrastructure/` need review from a platform maintainer.
6. Update `CHANGELOG.md` under **Unreleased**, and the relevant docs.
7. Record only checks you actually ran in `docs/verification.md`.
