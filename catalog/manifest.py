"""Schema for platform/v1 DataProduct manifests.

Two forms are accepted and both normalise to the same model:

* the compact form, where capabilities are booleans
  (``spec.infrastructure.bigquery: true``), and
* the detailed form, where capabilities are objects
  (``spec.infrastructure.bigquery: {dataset: ..., retention_days: ...}``).

Monitoring and IAM are mandatory platform controls: they may be stated as ``true``
or omitted, never disabled. Cloud Storage and Dataflow are recognised but not
supported yet, so requesting them is an error rather than a silent no-op.
"""

from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

API_VERSION = "platform/v1"
ENVIRONMENTS = ("dev", "staging", "prod")
CLASSIFICATIONS = ("public", "internal", "confidential", "restricted")
DEFAULT_RETENTION_DAYS = 90
MAX_MANIFEST_BYTES = 64 * 1024

# Lowercase DNS-label style names, e.g. "audience-analytics".
Slug = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,61}[a-z0-9]$")]
# GCP project IDs: 6-30 characters, lowercase letters, digits and hyphens.
ProjectId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")]
PUBLIC_PRINCIPALS = {"allusers", "allauthenticatedusers"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Metadata(Strict):
    name: Slug
    owner: Slug
    domain: Slug | None = None
    description: str = Field(default="", max_length=500)


class BigQuery(Strict):
    # BigQuery dataset IDs: letters, digits and underscores, at most 1,024 characters.
    dataset: str = Field(pattern=r"^[A-Za-z0-9_]{1,1024}$")
    retention_days: StrictInt = Field(default=DEFAULT_RETENTION_DAYS, ge=1, le=3650)


class PubSub(Strict):
    # Pub/Sub IDs: start with a letter, 3-255 characters, and must not start with "goog".
    topic: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9._~+%-]{2,254}$")
    subscription: str | None = Field(default=None, pattern=r"^[A-Za-z][A-Za-z0-9._~+%-]{2,254}$")

    @field_validator("topic", "subscription")
    @classmethod
    def not_reserved(cls, value: str | None) -> str | None:
        if value is not None and value.lower().startswith("goog"):
            raise ValueError('Pub/Sub IDs must not start with "goog"')
        return value


class Infrastructure(Strict):
    bigquery: BigQuery | None = None
    pubsub: PubSub | None = None
    monitoring: StrictBool = True
    iam: StrictBool = True
    storage: StrictBool = False
    dataflow: StrictBool = False

    @field_validator("monitoring", "iam")
    @classmethod
    def required_control(cls, value: bool, info) -> bool:
        if not value:
            raise ValueError(f"{info.field_name} is a required platform control and cannot be disabled")
        return value

    @field_validator("storage", "dataflow")
    @classmethod
    def unsupported(cls, value: bool, info) -> bool:
        if value:
            label = {"storage": "Cloud Storage", "dataflow": "Dataflow"}[info.field_name]
            raise ValueError(f"{label} provisioning is not supported by the platform yet")
        return value

    @model_validator(mode="after")
    def has_capability(self) -> "Infrastructure":
        if self.bigquery is None and self.pubsub is None:
            raise ValueError("request at least one data capability: bigquery or pubsub")
        return self


class Governance(Strict):
    classification: Literal["public", "internal", "confidential", "restricted"] = "internal"
    contains_personal_data: StrictBool = False

    @model_validator(mode="after")
    def personal_data_needs_protection(self) -> "Governance":
        if self.contains_personal_data and self.classification in ("public", "internal"):
            raise ValueError("personal data must be classified confidential or restricted")
        return self


class Monitoring(Strict):
    enabled: StrictBool = True
    freshness_target_minutes: StrictInt = Field(default=60, ge=1, le=10080)
    availability_target: float = Field(default=99.0, gt=0, lt=100)

    @field_validator("enabled")
    @classmethod
    def always_on(cls, value: bool) -> bool:
        if not value:
            raise ValueError("monitoring is a required platform control and cannot be disabled")
        return value


class Access(Strict):
    readers: list[Slug] = Field(default_factory=list)
    writers: list[Slug] = Field(default_factory=list)

    @field_validator("readers", "writers", mode="before")
    @classmethod
    def no_public_principals(cls, value: Any) -> Any:
        if isinstance(value, list) and PUBLIC_PRINCIPALS & {str(v).lower() for v in value}:
            raise ValueError("public principals are not allowed")
        return value

    @field_validator("readers", "writers")
    @classmethod
    def unique(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("principals must not be repeated")
        return value


class Spec(Strict):
    environment: Literal["dev", "staging", "prod"]
    region: str = Field(pattern=r"^[a-z]+-[a-z]+[0-9]+$")
    project: ProjectId | None = None
    infrastructure: Infrastructure
    governance: Governance = Field(default_factory=Governance)
    monitoring: Monitoring = Field(default_factory=Monitoring)
    access: Access = Field(default_factory=Access)


class DataProduct(Strict):
    apiVersion: Literal["platform/v1"]
    kind: Literal["DataProduct"]
    metadata: Metadata
    spec: Spec

    @model_validator(mode="before")
    @classmethod
    def expand_compact_capabilities(cls, data: Any) -> Any:
        """Turn ``bigquery: true`` / ``pubsub: true`` into objects named after the product."""
        try:
            name = data["metadata"]["name"]
            infrastructure = data["spec"]["infrastructure"]
        except (KeyError, TypeError):
            return data
        if not isinstance(name, str) or not isinstance(infrastructure, dict):
            return data
        infrastructure = dict(infrastructure)
        defaults = {
            "bigquery": {"dataset": name.replace("-", "_")},
            "pubsub": {"topic": f"{name}-events"},
        }
        for key, default in defaults.items():
            value = infrastructure.get(key)
            if value is True:
                infrastructure[key] = default
            elif value is False:
                infrastructure.pop(key)
        spec = dict(data["spec"], infrastructure=infrastructure)
        return dict(data, spec=spec)

    def capabilities(self) -> list[str]:
        infra = self.spec.infrastructure
        return [
            label
            for label, enabled in (
                ("BigQuery", infra.bigquery is not None),
                ("Pub/Sub", infra.pubsub is not None),
                ("Cloud Monitoring", infra.monitoring),
                ("IAM", infra.iam),
            )
            if enabled
        ]

    def canonical(self) -> dict:
        """The fully expanded manifest, suitable for review and version control."""
        return self.model_dump(mode="json", exclude_none=True)


def compact_document(name: str = "audience-analytics", owner: str = "data-engineering",
                     environment: str = "dev", region: str = "europe-west2",
                     bigquery: bool = True, pubsub: bool = True) -> dict:
    """The minimal compact manifest; the defaults give the documented example."""
    return {
        "apiVersion": API_VERSION,
        "kind": "DataProduct",
        "metadata": {"name": name, "owner": owner},
        "spec": {
            "environment": environment,
            "region": region,
            "infrastructure": {"bigquery": bigquery, "pubsub": pubsub,
                               "monitoring": True, "iam": True},
        },
    }


def compact_yaml(document: dict) -> str:
    """Render a compact manifest with the blank-line layout used in the documentation."""
    meta, spec = document["metadata"], document["spec"]
    infra = "\n".join(f"    {k}: {str(v).lower()}" for k, v in spec["infrastructure"].items())
    return (
        f"apiVersion: {document['apiVersion']}\nkind: {document['kind']}\n\n"
        f"metadata:\n  name: {meta['name']}\n  owner: {meta['owner']}\n\n"
        f"spec:\n  environment: {spec['environment']}\n  region: {spec['region']}\n\n"
        f"  infrastructure:\n{infra}\n"
    )


def parse_yaml(text: str) -> dict:
    """Parse one YAML mapping with the safe loader and a size limit."""
    if len(text.encode("utf-8")) > MAX_MANIFEST_BYTES:
        raise ValueError(f"manifest is larger than {MAX_MANIFEST_BYTES // 1024} KiB")
    document = yaml.safe_load(text)
    if not isinstance(document, dict):
        raise ValueError("manifest must be a YAML mapping")
    return document


def to_yaml(product: DataProduct) -> str:
    return yaml.safe_dump(product.canonical(), sort_keys=False, default_flow_style=False)


def load(path: str | Path) -> DataProduct:
    """Parse and validate one manifest. Raises ValueError or pydantic.ValidationError."""
    with open(path, encoding="utf-8") as handle:
        document = parse_yaml(handle.read())
    return DataProduct.model_validate(document)
