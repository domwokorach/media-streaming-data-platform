"""Validate data product manifests: python -m catalog.validate [FILE ...]."""

import argparse
import sys

import yaml
from pydantic import ValidationError

from .manifest import load


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", default=["product.yaml"])
    args = parser.parse_args(argv)
    failed = 0
    for path in args.files:
        try:
            product = load(path)
        except ValidationError as exc:
            failed += 1
            print(f"invalid: {path}", file=sys.stderr)
            for error in exc.errors():
                location = ".".join(str(part) for part in error["loc"]) or "(root)"
                print(f"  {location}: {error['msg']}", file=sys.stderr)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            failed += 1
            print(f"invalid: {path}\n  {exc}", file=sys.stderr)
        else:
            print(f"valid: {path} ({product.metadata.name}, {product.spec.environment})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
