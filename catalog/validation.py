"""One validation entry point for the CLI, the dashboard and CI.

``validate_text`` and ``validate_document`` return a ``Result`` with the parsed
product (or ``None``) and a list of ``Issue`` objects, each with a location, a
message and a remediation hint, so every caller can show actionable errors.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field

import yaml
from pydantic import ValidationError

from .manifest import DataProduct, parse_yaml
from .policy import Policy

ERROR = "error"
WARNING = "warning"

_PATTERN_HINTS = {
    "name": "Use lowercase letters, digits and hyphens, starting with a letter "
    "(for example audience-analytics).",
    "owner": "Use the owning team's slug from catalogue/policy.yaml (for example data-engineering).",
    "domain": "Use a lowercase slug such as media-streaming.",
    "dataset": "BigQuery dataset IDs allow letters, digits and underscores only.",
    "topic": "Start with a letter; use 3-255 letters, digits or . _ ~ + % -.",
    "subscription": "Start with a letter; use 3-255 letters, digits or . _ ~ + % -.",
    "region": "Use a GCP region ID such as europe-west2.",
    "project": "Use a GCP project ID: 6-30 lowercase letters, digits and hyphens.",
}


@dataclass(frozen=True)
class Issue:
    location: str
    message: str
    remediation: str = ""
    severity: str = ERROR


@dataclass
class Result:
    product: DataProduct | None
    issues: list[Issue] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == ERROR]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == WARNING]

    @property
    def ok(self) -> bool:
        return self.product is not None and not self.errors


def _remediation(error: dict) -> str:
    kind = error["type"]
    leaf = str(error["loc"][-1]) if error["loc"] else ""
    if kind == "extra_forbidden":
        return "Remove this field. It is not part of platform/v1; check the spelling."
    if kind == "missing":
        return "Add this required field."
    if kind == "literal_error":
        expected = error.get("ctx", {}).get("expected", "")
        return f"Use one of: {expected}." if expected else "Use a supported value."
    if kind == "string_pattern_mismatch":
        return _PATTERN_HINTS.get(leaf, "Check the naming convention for this field.")
    if kind.startswith(("bool", "int", "float", "string")) and "type" in kind:
        return f"Use a {kind.split('_')[0]} value without quotes."
    if "required platform control" in error["msg"]:
        return "Remove this setting or set it to true; the platform always enables it."
    if "not supported" in error["msg"]:
        return "Remove this capability, or raise a platform feature request."
    if "public principals" in error["msg"]:
        return "Grant access to a named group listed in catalogue/policy.yaml instead."
    if "personal data" in error["msg"]:
        return "Set spec.governance.classification to confidential or restricted."
    if "at least one data capability" in error["msg"]:
        return "Set spec.infrastructure.bigquery or spec.infrastructure.pubsub to true."
    if kind in ("greater_than_equal", "less_than_equal", "greater_than", "less_than"):
        return "Choose a value inside the allowed range."
    return "Correct this value and validate again."


def schema_issues(exc: ValidationError) -> list[Issue]:
    issues = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error["loc"]) or "(root)"
        message = error["msg"].removeprefix("Value error, ")
        issues.append(Issue(location, message, _remediation(error)))
    return issues


def policy_issues(product: DataProduct, policy: Policy) -> list[Issue]:
    issues: list[Issue] = []
    spec, meta = product.spec, product.metadata
    env = policy.environments[spec.environment]

    if meta.owner not in policy.teams:
        issues.append(Issue("metadata.owner", f"team {meta.owner!r} is not registered",
                            f"Use one of: {', '.join(sorted(policy.teams))}."))
    if spec.region not in policy.regions:
        issues.append(Issue("spec.region", f"region {spec.region!r} is not approved",
                            f"Use one of: {', '.join(policy.regions)}."))
    project = policy.project_for(product)
    if project not in env.projects:
        issues.append(Issue("spec.project",
                            f"project {project!r} is not approved for {spec.environment}",
                            f"Use one of: {', '.join(env.projects)}, or omit spec.project."))
    for kind in ("readers", "writers"):
        for index, principal in enumerate(getattr(spec.access, kind)):
            if principal not in policy.principals:
                issues.append(Issue(f"spec.access.{kind}.{index}",
                                    f"principal {principal!r} is not approved",
                                    f"Use one of: {', '.join(sorted(policy.principals))}."))
    bigquery = spec.infrastructure.bigquery
    if bigquery is not None:
        rule = policy.retention[spec.governance.classification]
        if not rule.min_days <= bigquery.retention_days <= rule.max_days:
            issues.append(Issue(
                "spec.infrastructure.bigquery.retention_days",
                f"{bigquery.retention_days} days is outside the "
                f"{spec.governance.classification} retention policy",
                f"Choose between {rule.min_days} and {rule.max_days} days.",
            ))
    severity = ERROR if spec.environment == "prod" else WARNING
    if not meta.description:
        issues.append(Issue("metadata.description", "no description",
                            "Describe what the data product contains and who uses it.", severity))
    if meta.domain is None:
        issues.append(Issue("metadata.domain", "no business domain",
                            "Add metadata.domain, for example media-streaming.", severity))
    if spec.environment == "prod" and spec.governance.classification == "public":
        issues.append(Issue("spec.governance.classification",
                            "production data products cannot be classified public",
                            "Classify the product internal or higher."))
    return issues


def conflict_issues(product: DataProduct, existing: Iterable[DataProduct]) -> list[Issue]:
    """Duplicate names, datasets and topics within the same environment."""
    issues = []
    infra = product.spec.infrastructure
    for other in existing:
        if other.spec.environment != product.spec.environment:
            continue
        if other.metadata.name == product.metadata.name:
            issues.append(Issue("metadata.name",
                                f"a data product named {product.metadata.name!r} already exists "
                                f"in {product.spec.environment}",
                                "Choose a different name, or submit a change request instead."))
            continue
        if infra.bigquery and other.spec.infrastructure.bigquery and (
            infra.bigquery.dataset == other.spec.infrastructure.bigquery.dataset
        ):
            issues.append(Issue("spec.infrastructure.bigquery.dataset",
                                f"dataset {infra.bigquery.dataset!r} is used by "
                                f"{other.metadata.name}", "Choose a different dataset ID."))
        if infra.pubsub and other.spec.infrastructure.pubsub and (
            infra.pubsub.topic == other.spec.infrastructure.pubsub.topic
        ):
            issues.append(Issue("spec.infrastructure.pubsub.topic",
                                f"topic {infra.pubsub.topic!r} is used by {other.metadata.name}",
                                "Choose a different topic ID."))
    return issues


def validate_document(
    document: dict,
    policy: Policy | None = None,
    existing: Iterable[DataProduct] = (),
) -> Result:
    try:
        product = DataProduct.model_validate(document)
    except ValidationError as exc:
        return Result(None, schema_issues(exc))
    issues = policy_issues(product, policy) if policy is not None else []
    issues += conflict_issues(product, existing)
    return Result(product, issues)


def validate_text(
    text: str,
    policy: Policy | None = None,
    existing: Iterable[DataProduct] = (),
) -> Result:
    try:
        document = parse_yaml(text)
    except (ValueError, yaml.YAMLError) as exc:
        return Result(None, [Issue("(document)", str(exc).splitlines()[0],
                                   "Provide a single YAML mapping (key: value pairs).")])
    return validate_document(document, policy, existing)
