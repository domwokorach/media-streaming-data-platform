"""Static inventory read from this repository: Terraform declarations and workflows.

These describe what is *declared* in version control, not what is deployed. Terraform
state is never read, because it can contain sensitive values.
"""

import re
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
RESOURCE = re.compile(r'^resource\s+"(?P<type>[\w-]+)"\s+"(?P<name>[\w-]+)"', re.M)
CATEGORIES = (
    ("iam", "IAM"), ("pubsub", "Pub/Sub"), ("bigquery", "BigQuery"), ("storage", "Cloud Storage"),
    ("cloud_run", "Cloud Run"), ("monitoring", "Cloud Monitoring"),
    ("artifact_registry", "Artifact Registry"), ("service_account", "IAM"),
    ("project_service", "Project APIs"),
)


def _category(resource_type: str) -> str:
    if "_iam_" in resource_type:
        return "IAM"
    return next((label for key, label in CATEGORIES if key in resource_type), "Other")


def _block(text: str, start: int) -> str:
    depth, index = 0, text.index("{", start)
    for position in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[position], 0)
        if depth == 0:
            return text[index:position + 1]
    return text[index:]


@lru_cache(maxsize=4)
def terraform_resources(directory: str = "infrastructure") -> list[dict]:
    rows = []
    base = ROOT / directory
    for path in sorted(base.rglob("*.tf")):
        if ".terraform" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for match in RESOURCE.finditer(text):
            block = _block(text, match.end())
            role = re.search(r'^\s*role\s*=\s*"([^"]+)"', block, re.M)
            member = re.search(r'^\s*member\s*=\s*(.+)$', block, re.M)
            rows.append({
                "category": _category(match["type"]),
                "type": match["type"],
                "name": match["name"],
                "file": str(path.relative_to(ROOT)),
                "role": role.group(1) if role else "",
                "member": member.group(1).strip() if member else "",
                "deletion_protected": "prevent_destroy = true" in block
                                      or "deletion_protection" in block,
            })
    return rows


@lru_cache(maxsize=1)
def workflows() -> list[dict]:
    rows = []
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        triggers = document.get(True, document.get("on", {}))  # YAML 1.1 reads `on` as True
        jobs = document.get("jobs", {})
        environments = sorted({str(job.get("environment", {}).get("name")
                                   if isinstance(job.get("environment"), dict)
                                   else job.get("environment"))
                               for job in jobs.values() if job.get("environment")})
        permissions = document.get("permissions", {})
        rows.append({
            "file": path.name,
            "name": document.get("name", path.stem),
            "triggers": ", ".join(triggers if isinstance(triggers, (list, dict)) else [triggers]),
            "jobs": ", ".join(jobs),
            "permissions": (", ".join(f"{k}: {v}" for k, v in permissions.items())
                            if isinstance(permissions, dict) else str(permissions)),
            "protected_environments": ", ".join(environments) or "—",
        })
    return rows


def documents() -> dict[str, Path]:
    """Markdown documentation, keyed by a readable title."""
    found = {"README": ROOT / "README.md", "Architecture": ROOT / "ARCHITECTURE.md",
             "Security": ROOT / "SECURITY.md", "Contributing": ROOT / "CONTRIBUTING.md",
             "Changelog": ROOT / "CHANGELOG.md"}
    for path in sorted((ROOT / "docs").rglob("*.md")):
        title = path.relative_to(ROOT / "docs").with_suffix("").as_posix()
        found[title.replace("-", " ").replace("/", " / ").capitalize()] = path
    return {title: path for title, path in found.items() if path.is_file()}
