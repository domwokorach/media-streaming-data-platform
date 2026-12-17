"""Validate data product manifests: python -m catalog.validate [FILE ...].

Runs the platform/v1 schema, the organisational policy (catalogue/policy.yaml) and
duplicate checks across all the files given. With no files, validates the catalogue.
"""

import argparse
import sys
from pathlib import Path

from .policy import DEFAULT_POLICY, load_policy
from .registry import DEFAULT_CATALOGUE
from .validation import Issue, validate_text


def _print_issues(issues: list[Issue], stream) -> None:
    for issue in issues:
        prefix = "" if issue.severity == "error" else "warning: "
        print(f"  {prefix}{issue.location}: {issue.message}", file=stream)
        if issue.remediation:
            print(f"    fix: {issue.remediation}", file=stream)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--no-policy", action="store_true",
                        help="check the schema and duplicates only")
    args = parser.parse_args(argv)
    files = args.files or sorted(DEFAULT_CATALOGUE.glob("*.yaml"))
    if not files:
        print("no manifests found", file=sys.stderr)
        return 1
    policy = None if args.no_policy else load_policy(args.policy)
    seen = []
    failed = 0
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            failed += 1
            print(f"invalid: {path}\n  {exc}", file=sys.stderr)
            continue
        result = validate_text(text, policy, seen)
        if not result.ok:
            failed += 1
            print(f"invalid: {path}", file=sys.stderr)
            _print_issues(result.issues, sys.stderr)
            continue
        seen.append(result.product)
        product = result.product
        print(f"valid: {path} ({product.metadata.name}, {product.spec.environment})")
        _print_issues(result.warnings, sys.stdout)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
