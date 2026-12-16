"""Schema for platform/v1 DataProduct manifests such as product.yaml."""

from pathlib import Path
from typing import Annotated, Literal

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

# Lowercase DNS-label style names, e.g. "audience-analytics".
Slug = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,61}[a-z0-9]$")]
PUBLIC_PRINCIPALS = {"allusers", "allauthenticatedusers"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Metadata(Strict):
    name: Slug
    owner: Slug
    domain: Slug
    description: str = Field(min_length=1, max_length=500)


class BigQuery(Strict):
    # BigQuery dataset IDs: letters, digits and underscores, at most 1,024 characters.
    dataset: str = Field(pattern=r"^[A-Za-z0-9_]{1,1024}$")
    retention_days: StrictInt = Field(ge=1, le=3650)


class PubSub(Strict):
    # Pub/Sub topic IDs: start with a letter, 3-255 characters, and must not start with "goog".
    topic: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9._~+%-]{2,254}$")

    @field_validator("topic")
    @classmethod
    def not_reserved(cls, value: str) -> str:
        if value.lower().startswith("goog"):
            raise ValueError('topic must not start with "goog"')
        return value


class Infrastructure(Strict):
    bigquery: BigQuery
    pubsub: PubSub


class Governance(Strict):
    classification: Literal["public", "internal", "confidential", "restricted"]
    contains_personal_data: StrictBool

    @model_validator(mode="after")
    def personal_data_needs_protection(self) -> "Governance":
        if self.contains_personal_data and self.classification in ("public", "internal"):
            raise ValueError("personal data must be classified confidential or restricted")
        return self


class Monitoring(Strict):
    enabled: StrictBool
    freshness_target_minutes: StrictInt = Field(ge=1, le=10080)
    availability_target: float = Field(gt=0, lt=100)


class Access(Strict):
    readers: list[Slug] = Field(default_factory=list)
    writers: list[Slug] = Field(default_factory=list)

    @field_validator("readers", "writers")
    @classmethod
    def unique_and_private(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("principals must not be repeated")
        if PUBLIC_PRINCIPALS & {v.lower() for v in value}:
            raise ValueError("public principals are not allowed")
        return value


class Spec(Strict):
    environment: Literal["dev", "staging", "prod"]
    region: str = Field(pattern=r"^[a-z]+-[a-z]+[0-9]+$")
    infrastructure: Infrastructure
    governance: Governance
    monitoring: Monitoring
    access: Access


class DataProduct(Strict):
    apiVersion: Literal["platform/v1"]
    kind: Literal["DataProduct"]
    metadata: Metadata
    spec: Spec


def load(path: str | Path) -> DataProduct:
    """Parse and validate one manifest. Raises ValueError or pydantic.ValidationError."""
    with open(path, encoding="utf-8") as handle:
        document = yaml.safe_load(handle)
    if not isinstance(document, dict):
        raise ValueError("manifest must be a YAML mapping")
    return DataProduct.model_validate(document)
