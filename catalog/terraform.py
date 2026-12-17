"""Render a validated DataProduct into Terraform inputs, scaffolding and a plan preview.

Nothing here runs Terraform. Generated values go into terraform.tfvars.json (JSON, so
no manifest value is ever interpolated into HCL); main.tf and variables.tf are fixed
templates. ``planned_resources`` mirrors infrastructure/modules/data-product so users
can review what a request would create before CI produces the real ``terraform plan``.
"""

import io
import json
import zipfile
from dataclasses import dataclass
from string import Template

from .manifest import DataProduct, to_yaml
from .policy import ROOT, Policy

TEMPLATES = ROOT / "templates" / "data-product"
MODULE = ROOT / "infrastructure" / "modules" / "data-product"


@dataclass(frozen=True)
class PlannedResource:
    address: str
    type: str
    name: str
    detail: str


def root_dir(product: DataProduct) -> str:
    return f"infrastructure/products/{product.spec.environment}/{product.metadata.name}"


def state_prefix(product: DataProduct) -> str:
    """Separate Terraform state per product and environment."""
    return f"data-products/{product.spec.environment}/{product.metadata.name}"


def _subscription(product: DataProduct) -> str | None:
    pubsub = product.spec.infrastructure.pubsub
    if pubsub is None:
        return None
    return pubsub.subscription or f"{pubsub.topic}-sub"


def tfvars(product: DataProduct, policy: Policy) -> dict:
    spec, meta = product.spec, product.metadata
    infra = spec.infrastructure
    return {
        "project_id": policy.project_for(product),
        "name": meta.name,
        "environment": spec.environment,
        "region": spec.region,
        "owner": meta.owner,
        "domain": meta.domain or "unassigned",
        "classification": spec.governance.classification,
        "contains_personal_data": spec.governance.contains_personal_data,
        "bigquery": infra.bigquery.model_dump() if infra.bigquery else None,
        "pubsub": (
            {"topic": infra.pubsub.topic, "subscription": _subscription(product)}
            if infra.pubsub else None
        ),
        "readers": [policy.principals[p] for p in spec.access.readers],
        "writers": [policy.principals[p] for p in spec.access.writers],
        "freshness_target_minutes": spec.monitoring.freshness_target_minutes,
    }


def planned_resources(product: DataProduct, policy: Policy) -> list[PlannedResource]:
    variables = tfvars(product, policy)
    planned: list[PlannedResource] = []

    def add(kind: str, name: str, detail: str, key: str | None = None) -> None:
        address = f"module.data_product.{kind}.{name}" + (f'["{key}"]' if key else "[0]")
        planned.append(PlannedResource(address, kind, name, detail))

    bigquery, pubsub = variables["bigquery"], variables["pubsub"]
    if bigquery:
        add("google_bigquery_dataset", "this",
            f"dataset {bigquery['dataset']} in {variables['region']}, "
            f"{bigquery['retention_days']}-day table expiry, deletion protected")
        for member in variables["readers"]:
            add("google_bigquery_dataset_iam_member", "readers", f"dataViewer for {member}", member)
        for member in variables["writers"]:
            add("google_bigquery_dataset_iam_member", "writers", f"dataEditor for {member}", member)
    if pubsub:
        add("google_pubsub_topic", "this", f"topic {pubsub['topic']}, 7-day retention")
        add("google_pubsub_subscription", "this", f"pull subscription {pubsub['subscription']}")
        for member in variables["writers"]:
            add("google_pubsub_topic_iam_member", "writers", f"publisher for {member}", member)
        for member in variables["readers"]:
            add("google_pubsub_subscription_iam_member", "readers",
                f"subscriber for {member}", member)
        add("google_monitoring_alert_policy", "backlog_age",
            f"alert when oldest unacked message > {variables['freshness_target_minutes']} min")
    return planned


def readme(product: DataProduct, policy: Policy) -> str:
    spec, meta = product.spec, product.metadata
    template = Template((TEMPLATES / "README.md.tmpl").read_text(encoding="utf-8"))
    return template.safe_substitute(
        name=meta.name,
        description=meta.description or "_No description yet._",
        owner=meta.owner,
        domain=meta.domain or "unassigned",
        environment=spec.environment,
        project=policy.project_for(product),
        region=spec.region,
        classification=spec.governance.classification,
        personal_data="yes" if spec.governance.contains_personal_data else "no",
        capabilities=", ".join(product.capabilities()),
        freshness=spec.monitoring.freshness_target_minutes,
        availability=spec.monitoring.availability_target,
    )


def scaffold(product: DataProduct, policy: Policy) -> dict[str, str]:
    """Every file a pull request for this product needs, keyed by repository path."""
    root = root_dir(product)
    return {
        f"catalogue/products/{product.metadata.name}.yaml": to_yaml(product),
        f"{root}/main.tf": (TEMPLATES / "terraform" / "main.tf").read_text(encoding="utf-8"),
        f"{root}/variables.tf": (TEMPLATES / "terraform" / "variables.tf").read_text(
            encoding="utf-8"),
        f"{root}/terraform.tfvars.json": json.dumps(tfvars(product, policy), indent=2) + "\n",
        f"docs/products/{product.metadata.name}.md": readme(product, policy),
    }


def zip_files(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, content in sorted(files.items()):
            archive.writestr(path, content)
    return buffer.getvalue()
