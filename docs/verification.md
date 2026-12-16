# Verification record

Executed in the generation environment (Python 3.13.5):

| Check | Result |
| --- | --- |
| `python -m pytest` | 9 passed |
| `bash scripts/demo.sh` | 100 events accepted, 100 processed, 0 rejected; 5 programme rows |
| Python bytecode compilation | Passed |
| Bash syntax check | Passed |
| YAML parsing and monitoring JSON parsing | Passed |
| Ruff lint | Not run: Ruff unavailable |
| Docker, Terraform provider validation, Dataflow, dbt, GitHub Actions | Not run: required tooling or cloud environment unavailable |

No cloud service was provisioned and no external account was modified. Local tests are functional checks, not a load test or proof of cloud readiness. Run CI after pushing and review the actual output.
