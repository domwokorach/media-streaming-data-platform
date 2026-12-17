"""The data product catalogue: reviewed manifests under catalogue/products/.

Git is the source of truth. A manifest becomes part of the catalogue when its pull
request is merged; the dashboard and CLI only read this directory.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .manifest import DataProduct, parse_yaml
from .policy import ROOT
from .validation import Issue, Result, schema_issues, validate_document

DEFAULT_CATALOGUE = ROOT / "catalogue" / "products"


@dataclass(frozen=True)
class Entry:
    path: Path
    result: Result
    modified: datetime

    @property
    def product(self) -> DataProduct | None:
        return self.result.product

    @property
    def name(self) -> str:
        return self.product.metadata.name if self.product else self.path.stem


def _read(path: Path) -> Result:
    from pydantic import ValidationError

    try:
        document = parse_yaml(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        return Result(None, [Issue("(document)", str(exc).splitlines()[0])])
    try:
        return Result(DataProduct.model_validate(document))
    except ValidationError as exc:
        return Result(None, schema_issues(exc))


def load_catalogue(directory: str | Path = DEFAULT_CATALOGUE, policy=None) -> list[Entry]:
    """Load every *.yaml manifest. Invalid files are returned with their issues."""
    directory = Path(directory)
    entries = []
    for path in sorted(directory.glob("*.yaml")) if directory.is_dir() else []:
        result = _read(path)
        if result.product is not None and policy is not None:
            others = [e.product for e in entries if e.product is not None]
            result = validate_document(result.product.canonical(), policy, others)
        if result.product is not None and result.product.metadata.name != path.stem:
            result.issues.append(Issue("metadata.name", "file name does not match metadata.name",
                                       f"Rename the file to {result.product.metadata.name}.yaml."))
        modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        entries.append(Entry(path, result, modified))
    return entries


def products(entries: list[Entry]) -> list[DataProduct]:
    return [e.product for e in entries if e.product is not None]


def search(entries: list[Entry], query: str = "", **filters: str | None) -> list[Entry]:
    """Case-insensitive text search over name, description, owner and domain,
    plus exact filters on owner, domain, environment and classification."""
    needle = query.strip().lower()
    found = []
    for entry in entries:
        product = entry.product
        if product is None:
            # Invalid manifests only match plain name searches, never attribute filters.
            if not any(filters.values()) and (not needle or needle in entry.name.lower()):
                found.append(entry)
            continue
        meta, spec = product.metadata, product.spec
        haystack = " ".join([meta.name, meta.description, meta.owner, meta.domain or ""]).lower()
        values = {
            "owner": meta.owner,
            "domain": meta.domain,
            "environment": spec.environment,
            "classification": spec.governance.classification,
        }
        if needle and needle not in haystack:
            continue
        if any(v is not None and values.get(k) != v for k, v in filters.items()):
            continue
        found.append(entry)
    return found
