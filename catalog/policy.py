"""Organisational policy for data products, loaded from catalogue/policy.yaml.

The schema in manifest.py decides whether a manifest is well formed. The policy
decides whether it is allowed here: approved projects, regions, teams, principals
and retention limits. Both the CLI and the dashboard call the same checks.
"""

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .manifest import CLASSIFICATIONS, ENVIRONMENTS, DataProduct, Slug

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POLICY = ROOT / "catalogue" / "policy.yaml"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EnvironmentPolicy(_Strict):
    projects: list[str] = Field(min_length=1)
    approvals_required: int = Field(ge=1, le=5)


class RetentionRule(_Strict):
    min_days: int = Field(ge=1)
    max_days: int = Field(le=3650)


class Policy(_Strict):
    environments: dict[str, EnvironmentPolicy]
    regions: list[str] = Field(min_length=1)
    retention: dict[str, RetentionRule]
    teams: dict[Slug, list[str]]
    principals: dict[Slug, str]
    approvers: list[str]
    platform_admins: list[str]

    @model_validator(mode="after")
    def complete(self) -> "Policy":
        if set(self.environments) != set(ENVIRONMENTS):
            raise ValueError(f"policy must define exactly the environments {ENVIRONMENTS}")
        if set(self.retention) != set(CLASSIFICATIONS):
            raise ValueError(f"policy must define retention for {CLASSIFICATIONS}")
        for member in self.principals.values():
            if not member.startswith(("group:", "serviceAccount:", "user:")):
                raise ValueError(f"principal {member!r} must be a group, user or service account")
        return self

    def default_project(self, environment: str) -> str:
        return self.environments[environment].projects[0]

    def project_for(self, product: DataProduct) -> str:
        return product.spec.project or self.default_project(product.spec.environment)

    def team_of(self, identity: str) -> set[str]:
        return {team for team, members in self.teams.items() if identity in members}


def load_policy(path: str | Path = DEFAULT_POLICY) -> Policy:
    with open(path, encoding="utf-8") as handle:
        return Policy.model_validate(yaml.safe_load(handle))


@lru_cache(maxsize=1)
def default_policy() -> Policy:
    return load_policy(DEFAULT_POLICY)
