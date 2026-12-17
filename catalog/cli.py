"""Data product platform CLI: python -m catalog <command> (or the `platform` script).

The CLI and the dashboard call the same service layer (catalog.provisioning) and the
same validation. Local commands identify the caller with --as or PLATFORM_USER. That
identity is trusted on the local machine only; it is not authentication.
"""

import argparse
import json
import os
import sys
from pathlib import Path

from . import validate as validate_command
from .manifest import compact_document, compact_yaml, to_yaml
from .policy import DEFAULT_POLICY, load_policy
from .provisioning import DEFAULT_DB, Identity, ProvisioningError, ProvisioningService
from .registry import DEFAULT_CATALOGUE, load_catalogue, products, search
from .terraform import planned_resources, scaffold
from .validation import validate_text


def _service(args) -> ProvisioningService:
    policy = load_policy(args.policy)
    catalogue = products(load_catalogue(args.catalogue))
    return ProvisioningService(policy, args.db, catalogue)


def _identity(args) -> Identity | None:
    name = args.actor or os.getenv("PLATFORM_USER")
    return Identity(name, source="cli") if name else None


def _load_valid(path: Path, service: ProvisioningService, *, change: bool = False):
    result = service.validate(path.read_text(encoding="utf-8"), change=change)
    if not result.ok:
        for issue in result.errors:
            print(f"error: {issue.location}: {issue.message}", file=sys.stderr)
        raise SystemExit(1)
    return result.product


def cmd_init(args) -> int:
    text = compact_yaml(compact_document(args.name, args.owner, args.environment, args.region,
                                         not args.no_bigquery, not args.no_pubsub))
    result = validate_text(text, load_policy(args.policy))
    if not result.ok:
        for issue in result.errors:
            print(f"error: {issue.location}: {issue.message} ({issue.remediation})",
                  file=sys.stderr)
        return 1
    if args.expand:
        text = to_yaml(result.product)
    sys.stdout.write(text)
    return 0


def cmd_list(args) -> int:
    policy = load_policy(args.policy)
    service = ProvisioningService(policy, args.db)
    entries = search(load_catalogue(args.catalogue, policy), args.query or "",
                     environment=args.environment, owner=args.owner)
    rows = []
    for entry in entries:
        product = entry.product
        if product is None:
            rows.append({"name": entry.name, "status": "invalid", "file": str(entry.path)})
            continue
        status, _ = service.product_status(product.metadata.name, product.spec.environment)
        rows.append({
            "name": product.metadata.name, "owner": product.metadata.owner,
            "environment": product.spec.environment, "status": status.value,
            "classification": product.spec.governance.classification,
            "capabilities": product.capabilities(), "file": str(entry.path),
        })
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            print(f"{row['name']:<32} {row.get('environment', '-'):<8} "
                  f"{row['status']:<18} {row.get('owner', '-')}")
    return 0


def cmd_plan(args) -> int:
    service = _service(args)
    product = _load_valid(args.file, service, change=True)
    print(f"Plan preview for {product.metadata.name} ({product.spec.environment}), "
          f"project {service.policy.project_for(product)}.")
    print("This is a preview of the module's resources, not terraform plan output.")
    for resource in planned_resources(product, service.policy):
        print(f"  + {resource.address}\n      {resource.detail}")
    return 0


def cmd_scaffold(args) -> int:
    service = _service(args)
    product = _load_valid(args.file, service, change=True)
    out = args.out.resolve()
    for relative, content in scaffold(product, service.policy).items():
        target = (out / relative).resolve()
        if out not in target.parents:
            raise SystemExit(f"refusing to write outside {out}")
        if target.exists() and not args.force:
            print(f"skip (exists): {relative}", file=sys.stderr)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        print(f"wrote {relative}")
    return 0


def cmd_request(args) -> int:
    service = _service(args)
    actor = _identity(args)
    action = args.action
    if action == "list":
        for request in service.requests(args.environment):
            needed = service.approvals_needed(request)
            print(f"{request.id}  {request.product:<28} {request.environment:<8} "
                  f"{request.kind:<7} {request.status.value:<17} by {request.requested_by}"
                  + (f" ({needed} approval(s) needed)" if request.status == "pending_approval"
                     else ""))
        return 0
    if action in ("create", "change"):
        request = service.create(args.target.read_text(encoding="utf-8"), actor, kind=action)
    elif action == "submit":
        request = service.submit(args.target, actor)
    elif action == "approve":
        request = service.approve(args.target, actor)
    elif action == "reject":
        request = service.request_changes(args.target, actor, args.comment or "")
    elif action == "withdraw":
        request = service.withdraw(args.target, actor)
    elif action == "dry-run":
        deployment = service.dry_run(args.target, actor)
        print(deployment.log)
        return 0
    elif action == "decommission":
        request = service.request_decommission(args.target, actor, confirmation=args.confirm or "",
                                               reason=args.comment or "")
    elif action == "approve-decommission":
        request = service.approve_decommission(args.target, actor)
    else:  # pragma: no cover - argparse restricts choices
        raise SystemExit(f"unknown action {action}")
    print(f"{request.id} {request.product} ({request.environment}): {request.status.value}")
    return 0


def cmd_record(args) -> int:
    service = _service(args)
    deployment = service.record_deployment(
        args.request, _identity(args), outcome=args.outcome, run_url=args.run_url,
        commit_sha=args.commit, plan_ref=args.plan_ref)
    print(f"recorded deployment {deployment.id}: {deployment.status}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="platform", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--catalogue", type=Path, default=DEFAULT_CATALOGUE)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--as", dest="actor", help="local identity (default: $PLATFORM_USER)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("validate", help="validate manifests (default: the catalogue); "
                   "see `validate --help`")

    init = sub.add_parser("init", help="print a new compact manifest")
    init.add_argument("--name", default="audience-analytics")
    init.add_argument("--owner", default="data-engineering")
    init.add_argument("--environment", default="dev", choices=["dev", "staging", "prod"])
    init.add_argument("--region", default="europe-west2")
    init.add_argument("--no-bigquery", action="store_true")
    init.add_argument("--no-pubsub", action="store_true")
    init.add_argument("--expand", action="store_true", help="print the detailed form")
    init.set_defaults(func=cmd_init)

    listing = sub.add_parser("list", help="list catalogue products and their status")
    listing.add_argument("--query")
    listing.add_argument("--environment", choices=["dev", "staging", "prod"])
    listing.add_argument("--owner")
    listing.add_argument("--json", action="store_true")
    listing.set_defaults(func=cmd_list)

    plan = sub.add_parser("plan", help="preview the resources a manifest would create")
    plan.add_argument("file", type=Path)
    plan.set_defaults(func=cmd_plan)

    scaffold_parser = sub.add_parser("scaffold", help="write manifest, Terraform root and docs")
    scaffold_parser.add_argument("file", type=Path)
    scaffold_parser.add_argument("--out", type=Path, default=Path("."))
    scaffold_parser.add_argument("--force", action="store_true")
    scaffold_parser.set_defaults(func=cmd_scaffold)

    request = sub.add_parser("request", help="manage provisioning requests")
    request.add_argument("action", choices=["list", "create", "change", "submit", "approve",
                                            "reject", "withdraw", "dry-run", "decommission",
                                            "approve-decommission"])
    request.add_argument("target", nargs="?", help="manifest file or request ID")
    request.add_argument("--environment", choices=["dev", "staging", "prod"])
    request.add_argument("--comment", help="reason for rejecting or decommissioning")
    request.add_argument("--confirm", help="product name, to confirm decommissioning")
    request.set_defaults(func=cmd_request)

    record = sub.add_parser("record-deployment",
                            help="record a workflow run as deployment evidence (admins only)")
    record.add_argument("request")
    record.add_argument("--outcome", required=True, choices=["succeeded", "failed"])
    record.add_argument("--run-url", required=True)
    record.add_argument("--commit", required=True)
    record.add_argument("--plan-ref")
    record.set_defaults(func=cmd_record)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # `validate` keeps the existing catalog.validate interface and its own options.
    if argv[:1] == ["validate"]:
        return validate_command.main(argv[1:])
    args = build_parser().parse_args(argv)
    if args.command == "request" and args.action != "list" and not args.target:
        build_parser().error("this action needs a manifest file or request ID")
    try:
        if args.command == "request" and args.action in ("create", "change"):
            args.target = Path(args.target)
        return args.func(args)
    except ProvisioningError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
