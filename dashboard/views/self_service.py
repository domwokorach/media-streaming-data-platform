"""Self-Service: create, review, approve and decommission data products.

All actions go through catalog.provisioning, which re-validates input and checks the
caller's identity. The browser never runs Terraform or shell commands.
"""

import pandas as pd
import streamlit as st
import yaml

from catalog.manifest import compact_document, compact_yaml, to_yaml
from catalog.provisioning import NotAuthorised, ProvisioningError, Request, Status
from catalog.terraform import planned_resources, root_dir, scaffold, state_prefix, zip_files
from dashboard import context
from dashboard.components.config_preview import yaml_preview
from dashboard.components.confirmation_dialogs import Confirmation, open_confirmation
from dashboard.components.deployment_logs import log_viewer
from dashboard.components.icons import icon
from dashboard.components.provisioning_form import (
    FormValues,
    build_document,
    load_into_session,
    render_form,
)
from dashboard.components.states import empty_state, mode_banner
from dashboard.components.status_indicators import status_badge, status_text
from dashboard.components.validation_messages import render_issues
from dashboard.views._common import header


def _resources(product, policy) -> list[str]:
    return [r.address for r in planned_resources(product, policy)]


def _toast(message: str):
    def done(result) -> None:
        st.session_state["self-service-toast"] = message.format(
            status=status_text(getattr(result, "status", "")))
    return done


def _create_tab(svc, actor, env: str) -> None:
    mode = st.segmented_control("Request type", ["New data product", "Change a registered product"],
                                default="New data product", key="request-type")
    change = mode == "Change a registered product"
    if change:
        registered = [p for p in svc.catalogue if p.spec.environment == env]
        registered += [r.model() for r in svc.requests(env) if r.status == Status.ACTIVE]
        names = sorted({p.metadata.name for p in registered})
        if not names:
            empty_state("Nothing to change", f"No registered data products in {env}.",
                        symbol="search")
            return
        chosen = st.selectbox("Registered product", names, key="change-product")
        if st.session_state.get("loaded-product") != (chosen, env):
            product = next(p for p in registered if p.metadata.name == chosen)
            load_into_session(FormValues.from_product(product))
            st.session_state["loaded-product"] = (chosen, env)
    elif st.session_state.get("loaded-product"):
        load_into_session(FormValues(environment=env, owner=sorted(svc.policy.teams)[0],
                                     region=svc.policy.regions[0]))
        st.session_state["loaded-product"] = None

    form, preview = st.columns([3, 2], gap="large")
    with form:
        values = render_form(svc.policy, environment=env, lock_identity=change)
    document = build_document(values)
    text = yaml.safe_dump(document, sort_keys=False)
    result = svc.validate(text, change=change)

    with preview:
        st.markdown(f"##### {icon('fact_check')} Validation")
        if not values.name:
            st.info("Enter a data product name to start validating.", icon=icon("info"))
            return
        valid = render_issues(result.issues, success="Configuration is valid and meets "
                                                     "platform policy.")
        st.markdown(f"##### {icon('description')} YAML configuration")
        final = to_yaml(result.product) if result.product else text
        yaml_preview(final, file_name=f"{values.name}.yaml", key="download-manifest")
        if not valid:
            return
        product = result.product
        st.markdown(f"##### {icon('account_tree')} Terraform plan preview")
        planned = planned_resources(product, svc.policy)
        st.caption(f"Project `{svc.policy.project_for(product)}`, state prefix "
                   f"`{state_prefix(product)}`. A preview of the module's resources; CI "
                   "produces the real `terraform plan` on the pull request.")
        st.dataframe(pd.DataFrame([{"resource": r.address, "detail": r.detail} for r in planned]),
                     hide_index=True, width="stretch")
        st.download_button("Download scaffolding (.zip)", zip_files(scaffold(product, svc.policy)),
                           file_name=f"{product.metadata.name}-scaffolding.zip",
                           mime="application/zip", icon=icon("folder"),
                           help=f"Manifest, {root_dir(product)}/ and product docs, ready "
                                "for a pull request.")

        allowed = svc.can_request_for(actor, product.metadata.owner)
        if not allowed:
            st.caption(f"{icon('lock')} Only members of {product.metadata.owner} or platform "
                       "admins can submit this request.")
        if st.button("Submit provisioning request", type="primary", icon=icon("rocket_launch"),
                     disabled=not allowed, width="stretch"):
            needed = svc.policy.environments[product.spec.environment].approvals_required

            def submit(_reason: str, _typed: str):
                request = svc.create(text, actor, kind="change" if change else "create")
                return svc.submit(request.id, actor)

            open_confirmation(Confirmation(
                title="Submit provisioning request",
                action_label="Submit for approval",
                environment=product.spec.environment,
                resources=_resources(product, svc.policy),
                impact="Creates a request for review. Nothing is provisioned until it is "
                       "approved and the deployment workflow runs.",
                authorisation=f"Member of {product.metadata.owner}; then {needed} approval(s) "
                              "from platform approvers.",
                symbol="rocket_launch",
            ), submit, _toast("Request submitted: {status}."))


def _actions(svc, actor, request: Request) -> None:
    product = request.model()
    resources = _resources(product, svc.policy)
    needed = svc.approvals_needed(request)
    buttons = st.container(horizontal=True, gap="small")
    is_owner = svc.can_request_for(actor, request.owner)
    can_approve = (svc.is_approver(actor) and actor.name != request.requested_by
                   and actor.name not in request.approvals)

    if request.status == Status.VALIDATED and is_owner:
        if buttons.button("Submit", icon=icon("rocket_launch"), key=f"submit-{request.id}"):
            open_confirmation(Confirmation(
                "Submit provisioning request", "Submit for approval", request.environment,
                resources, "Sends the request to approvers. Nothing is provisioned yet.",
                f"Member of {request.owner}."), lambda *_: svc.submit(request.id, actor),
                _toast("Submitted: {status}."))
    if request.status == Status.PENDING_APPROVAL and can_approve:
        if buttons.button("Approve", type="primary", icon=icon("verified"),
                          key=f"approve-{request.id}"):
            open_confirmation(Confirmation(
                "Approve provisioning request", "Approve", request.environment, resources,
                "Records your approval. When enough approvals are recorded, the request can be "
                "planned and applied by the deployment workflow.",
                f"Platform approver, not the requester. {needed} more approval(s) needed.",
                symbol="verified"), lambda *_: svc.approve(request.id, actor),
                _toast("Approval recorded: {status}."))
        if buttons.button("Request changes", icon=icon("edit"), key=f"changes-{request.id}"):
            open_confirmation(Confirmation(
                "Request changes", "Send back to requester", request.environment, resources,
                "Returns the request to Draft and clears approvals.",
                "Platform approver.", needs_reason=True, symbol="edit"),
                lambda reason, _typed: svc.request_changes(request.id, actor, reason),
                _toast("Changes requested."))
    if request.status == Status.APPROVED and (is_owner or svc.is_approver(actor)):
        if buttons.button("Dry run deployment", icon=icon("science"), key=f"dry-{request.id}"):
            try:
                svc.dry_run(request.id, actor)
                st.session_state["self-service-toast"] = "Dry run recorded. No infrastructure " \
                                                         "was changed."
                st.rerun()
            except ProvisioningError as exc:
                st.error(str(exc), icon=icon("error"))
    if request.status in (Status.DRAFT, Status.VALIDATED, Status.PENDING_APPROVAL) and is_owner:
        if buttons.button("Withdraw", icon=icon("cancel"), key=f"withdraw-{request.id}"):
            open_confirmation(Confirmation(
                "Withdraw request", "Withdraw", request.environment, resources,
                "Archives this request. You can create a new one later.",
                f"Member of {request.owner}.", symbol="cancel"),
                lambda *_: svc.withdraw(request.id, actor), _toast("Request withdrawn."))
    if request.status in (Status.APPROVED, Status.ACTIVE, Status.DEGRADED,
                          Status.FAILED) and is_owner:
        if buttons.button("Decommission", icon=icon("delete_sweep"),
                          key=f"decommission-{request.id}"):
            open_confirmation(Confirmation(
                "Request decommissioning", "Request decommissioning", request.environment,
                resources,
                "Starts decommissioning. After approval the catalogue entry is archived. "
                "Datasets are deletion protected: deleting data needs a separate, reviewed "
                "break-glass change.",
                f"Member of {request.owner}; then "
                f"{svc.policy.environments[request.environment].approvals_required} approval(s).",
                destructive=True, confirm_text=request.product, needs_reason=True,
                symbol="delete_sweep"),
                lambda reason, typed: svc.request_decommission(
                    request.id, actor, confirmation=typed, reason=reason),
                _toast("Decommissioning requested."))
    if request.status == Status.DECOMMISSIONING and can_approve:
        if buttons.button("Approve decommissioning", type="primary", icon=icon("delete_sweep"),
                          key=f"approve-decom-{request.id}"):
            open_confirmation(Confirmation(
                "Approve decommissioning", "Approve decommissioning", request.environment,
                resources, "Archives the catalogue entry once enough approvals are recorded. "
                "Data is retained.", "Platform approver, not the requester.", destructive=True,
                confirm_text=request.product, symbol="dangerous"),
                lambda *_: svc.approve_decommission(request.id, actor),
                _toast("Decommissioning approval recorded: {status}."))
    if actor is None:
        st.caption(f"{icon('lock')} Read-only: choose an identity (demo) or sign in to act.")


def _requests_tab(svc, actor, env: str) -> None:
    requests = svc.requests(env)
    if not requests:
        empty_state("No requests yet", f"No provisioning requests in {env}. Create one in the "
                    "Create tab.", symbol="pending")
        return
    frame = pd.DataFrame([{
        "request": r.id, "product": r.product, "type": r.kind, "status": status_text(r.status),
        "requested_by": r.requested_by, "approvals": len(r.approvals),
        "approvals_needed": svc.approvals_needed(r) if r.status == Status.PENDING_APPROVAL else 0,
        "updated": r.updated_at,
    } for r in requests])
    st.dataframe(frame, hide_index=True, width="stretch")
    chosen = st.selectbox("Review request", [r.id for r in requests],
                          format_func=lambda i: next(f"{r.product} · {r.id} · "
                                                     f"{status_text(r.status)}"
                                                     for r in requests if r.id == i))
    request = next(r for r in requests if r.id == chosen)
    with st.container(border=True):
        top = st.container(horizontal=True, vertical_alignment="center", gap="small")
        top.markdown(f"**{request.product}** ({request.kind})")
        with top:
            status_badge(request.status)
        st.caption(f"Requested by {request.requested_by} on {request.created_at}. "
                   f"Approvals: {', '.join(request.approvals) or 'none'}.")
        _actions(svc, actor, request)
        details, logs = st.tabs(["Manifest", "Deployments and logs"])
        with details:
            yaml_preview(request.manifest, file_name=f"{request.product}.yaml",
                         key=f"download-request-{request.id}")
        with logs:
            deployments = svc.deployments(request_id=request.id)
            if not deployments:
                st.caption("No deployments yet. Approved requests can be dry-run here; real "
                           "deployments run in the provision-data-product workflow.")
            for deployment in deployments:
                st.markdown(f"**{deployment.id}** · {deployment.mode.replace('_', ' ')} · "
                            f"{deployment.status.replace('_', ' ')} · {deployment.started_at}")
                if deployment.run_url:
                    st.link_button("Workflow run", deployment.run_url, icon=icon("link"))
                log_viewer(deployment.log, title="Sanitised log")


def render() -> None:
    header("self-service", "Request, review and approve data products through validated, "
           "audited workflows.")
    config = context.settings()
    mode_banner(config.demo)
    if message := st.session_state.pop("self-service-toast", None):
        st.toast(message, icon=icon("check_circle"))
    svc = context.service()
    actor = context.identity()
    env = context.environment()
    create, review, example, audit = st.tabs(["Create", "Requests", "Example YAML", "Audit log"])
    with create:
        try:
            _create_tab(svc, actor, env)
        except NotAuthorised as exc:
            st.error(str(exc), icon=icon("lock"))
    with review:
        _requests_tab(svc, actor, env)
    with example:
        st.markdown("The compact form below is accepted everywhere. Capabilities set to `true` "
                    "get names derived from the product name, and governance, monitoring and "
                    "access take platform defaults.")
        compact = compact_yaml(compact_document())
        yaml_preview(compact, file_name="audience-analytics.yaml", key="download-example")
        pasted = st.text_area("Validate any manifest", value=compact, height=260,
                              key="pasted-manifest")
        if st.button("Validate configuration", icon=icon("fact_check")):
            render_issues(svc.validate(pasted, change=True).issues)
    with audit:
        log = svc.audit_log(limit=200)
        if not log:
            empty_state("No audit events", "Actions on requests are recorded here.",
                        symbol="history")
        else:
            st.dataframe(pd.DataFrame(log), hide_index=True, width="stretch")
            st.caption("Append-only: the store rejects updates and deletes to audit rows.")
