"""Self-service provisioning form.

``build_document`` turns form values into a platform/v1 manifest; it is pure so it can
be tested without Streamlit. Validation always runs in the service layer, which the
CLI uses too.
"""

from dataclasses import asdict, dataclass, field

import streamlit as st

from catalog.manifest import CLASSIFICATIONS, DEFAULT_RETENTION_DAYS, DataProduct
from catalog.policy import Policy
from dashboard.components.icons import icon

PREFIX = "form-"


@dataclass
class FormValues:
    name: str = ""
    description: str = ""
    owner: str = ""
    domain: str = ""
    environment: str = "dev"
    project: str = ""
    region: str = "europe-west2"
    classification: str = "internal"
    contains_personal_data: bool = False
    bigquery: bool = True
    dataset: str = ""
    retention_days: int = DEFAULT_RETENTION_DAYS
    pubsub: bool = True
    topic: str = ""
    subscription: str = ""
    freshness_target_minutes: int = 60
    availability_target: float = 99.0
    readers: list[str] = field(default_factory=list)
    writers: list[str] = field(default_factory=list)

    @classmethod
    def from_product(cls, product: DataProduct) -> "FormValues":
        meta, spec = product.metadata, product.spec
        infra = spec.infrastructure
        return cls(
            name=meta.name, description=meta.description, owner=meta.owner,
            domain=meta.domain or "", environment=spec.environment, project=spec.project or "",
            region=spec.region, classification=spec.governance.classification,
            contains_personal_data=spec.governance.contains_personal_data,
            bigquery=infra.bigquery is not None,
            dataset=infra.bigquery.dataset if infra.bigquery else "",
            retention_days=(infra.bigquery.retention_days if infra.bigquery
                            else DEFAULT_RETENTION_DAYS),
            pubsub=infra.pubsub is not None, topic=infra.pubsub.topic if infra.pubsub else "",
            subscription=(infra.pubsub.subscription or "") if infra.pubsub else "",
            freshness_target_minutes=spec.monitoring.freshness_target_minutes,
            availability_target=spec.monitoring.availability_target,
            readers=list(spec.access.readers), writers=list(spec.access.writers),
        )


def build_document(values: FormValues) -> dict:
    """A detailed manifest. Empty optional fields are left out so defaults apply."""
    name = values.name.strip()
    metadata = {"name": name, "owner": values.owner}
    if values.domain.strip():
        metadata["domain"] = values.domain.strip()
    if values.description.strip():
        metadata["description"] = values.description.strip()
    infrastructure: dict = {"monitoring": True, "iam": True}
    if values.bigquery:
        infrastructure["bigquery"] = {
            "dataset": values.dataset.strip() or name.replace("-", "_"),
            "retention_days": int(values.retention_days),
        }
    if values.pubsub:
        pubsub = {"topic": values.topic.strip() or f"{name}-events"}
        if values.subscription.strip():
            pubsub["subscription"] = values.subscription.strip()
        infrastructure["pubsub"] = pubsub
    spec: dict = {"environment": values.environment, "region": values.region}
    if values.project:
        spec["project"] = values.project
    spec.update({
        "infrastructure": infrastructure,
        "governance": {"classification": values.classification,
                       "contains_personal_data": bool(values.contains_personal_data)},
        "monitoring": {"enabled": True,
                       "freshness_target_minutes": int(values.freshness_target_minutes),
                       "availability_target": float(values.availability_target)},
        "access": {"readers": list(values.readers), "writers": list(values.writers)},
    })
    return {"apiVersion": "platform/v1", "kind": "DataProduct", "metadata": metadata,
            "spec": spec}


def load_into_session(values: FormValues) -> None:
    """Prefill the widgets (used for change requests and resets)."""
    for key, value in asdict(values).items():
        st.session_state[PREFIX + key] = value


def render_form(policy: Policy, *, environment: str, lock_identity: bool = False) -> FormValues:
    """Render the form and return the current values. ``lock_identity`` freezes name and
    environment, which a change request may not alter."""
    k = PREFIX
    defaults = asdict(FormValues(environment=environment, owner=sorted(policy.teams)[0],
                                 region=policy.regions[0]))
    for key, value in defaults.items():
        st.session_state.setdefault(k + key, value)

    st.markdown(f"##### {icon('description')} Product")
    left, right = st.columns(2)
    name = left.text_input("Data product name", key=k + "name", disabled=lock_identity,
                           placeholder="audience-analytics", max_chars=63,
                           help="Lowercase letters, digits and hyphens; starts with a letter.")
    owner = right.selectbox("Owning team", sorted(policy.teams), key=k + "owner",
                            help="Only members of this team (or platform admins) can request "
                                 "changes to the product.")
    description = st.text_area("Description", key=k + "description", max_chars=500,
                               placeholder="What the data contains and who uses it.", height=80)
    domain = left.text_input("Business domain", key=k + "domain", placeholder="media-streaming")

    st.markdown(f"##### {icon('cloud')} Placement")
    a, b, c = st.columns(3)
    env = a.selectbox("Environment", ["dev", "staging", "prod"], key=k + "environment",
                      disabled=lock_identity,
                      help="Production needs two approvals, a description and a domain.")
    projects = policy.environments[env].projects
    project = b.selectbox("GCP project", ["", *projects], key=k + "project",
                          format_func=lambda p: p or f"Default ({projects[0]})")
    region = c.selectbox("GCP region", policy.regions, key=k + "region")

    st.markdown(f"##### {icon('policy')} Governance")
    a, b, c = st.columns(3)
    classification = a.selectbox("Data classification", CLASSIFICATIONS, key=k + "classification")
    personal = b.toggle("Contains personal data", key=k + "contains_personal_data",
                        help="Personal data must be confidential or restricted.")
    rule = policy.retention[classification]
    retention = c.number_input(f"Retention (days, {rule.min_days}-{rule.max_days})", min_value=1,
                               max_value=3650, key=k + "retention_days")

    st.markdown(f"##### {icon('construction')} Infrastructure capabilities")
    a, b = st.columns(2)
    with a.container(border=True):
        bigquery = st.toggle("BigQuery dataset", key=k + "bigquery")
        dataset = st.text_input("Dataset ID", key=k + "dataset", disabled=not bigquery,
                                placeholder=(name or "product_name").replace("-", "_"))
    with b.container(border=True):
        pubsub = st.toggle("Pub/Sub topic and subscription", key=k + "pubsub")
        topic = st.text_input("Topic ID", key=k + "topic", disabled=not pubsub,
                              placeholder=f"{name or 'product-name'}-events")
        subscription = st.text_input("Subscription ID", key=k + "subscription",
                                     disabled=not pubsub, placeholder="<topic>-sub")
    a, b, c, d = st.columns(4)
    a.checkbox("Cloud Monitoring", value=True, disabled=True, key=k + "monitoring-required",
               help="Required platform control: always enabled.")
    b.checkbox("IAM access control", value=True, disabled=True, key=k + "iam-required",
               help="Required platform control: always enabled.")
    c.checkbox("Cloud Storage (not supported yet)", value=False, disabled=True,
               key=k + "storage-unsupported", help="Not offered by the platform yet. "
               "Nothing is created.")
    d.checkbox("Dataflow (not supported yet)", value=False, disabled=True,
               key=k + "dataflow-unsupported", help="Not offered by the platform yet. "
               "Nothing is created.")

    st.markdown(f"##### {icon('monitoring')} Monitoring targets")
    a, b = st.columns(2)
    freshness = a.number_input("Freshness target (minutes)", 1, 10080,
                               key=k + "freshness_target_minutes",
                               help="Alert when data is older than this.")
    availability = b.number_input("Availability target (%)", 90.0, 99.99,
                                  key=k + "availability_target", step=0.1, format="%.2f")

    st.markdown(f"##### {icon('verified_user')} Access")
    a, b = st.columns(2)
    principals = sorted(policy.principals)
    readers = a.multiselect("Readers", principals, key=k + "readers",
                            help="Approved groups only. Public access is never allowed.")
    writers = b.multiselect("Writers", principals, key=k + "writers")

    return FormValues(
        name=name or "", description=description or "", owner=owner or "",
        domain=domain or "", environment=env, project=project or "", region=region,
        classification=classification, contains_personal_data=personal, bigquery=bigquery,
        dataset=dataset or "", retention_days=int(retention), pubsub=pubsub, topic=topic or "",
        subscription=subscription or "", freshness_target_minutes=int(freshness),
        availability_target=float(availability), readers=readers, writers=writers,
    )
