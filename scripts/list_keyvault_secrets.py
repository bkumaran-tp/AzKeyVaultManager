#!/usr/bin/env python3
import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
import concurrent.futures
import tempfile
import webbrowser
import html as html_escape


def run_az(cmd_args):
    az = shutil.which("az")
    if not az:
        raise RuntimeError("Azure CLI ('az') not found in PATH. Please install and login (az login).")
    args = [az] + cmd_args + ["-o", "json"]
    try:
        proc = subprocess.run(args, capture_output=True, text=True, check=True)
        return json.loads(proc.stdout or '[]')
    except subprocess.CalledProcessError as ex:
        # Try to give meaningful error
        stderr = ex.stderr.strip() if ex.stderr else ''
        raise RuntimeError(f"az command failed: {' '.join(args)}\n{stderr}")


def list_vaults(resource_groups=None, subscription=None):
    args = ["keyvault", "list"]
    if resource_groups:
        # If multiple resource groups, collect per group
        all_vaults = []
        for rg in resource_groups:
            try:
                v = run_az(args + ["--resource-group", rg])
                all_vaults.extend(v)
            except RuntimeError as e:
                print(f"Warning: failed to list vaults in resource group '{rg}': {e}", file=sys.stderr)
        return all_vaults
    else:
        if subscription:
            return run_az(args + ["--subscription", subscription])
        return run_az(args)


def get_vault_info(vault_name):
    try:
        return run_az(["keyvault", "show", "--name", vault_name])
    except RuntimeError as e:
        print(f"Warning: couldn't get vault info for '{vault_name}': {e}", file=sys.stderr)
        return None


def list_secrets(vault_name):
    try:
        return run_az(["keyvault", "secret", "list", "--vault-name", vault_name])
    except RuntimeError as e:
        print(f"Warning: couldn't list secrets for vault '{vault_name}': {e}", file=sys.stderr)
        return []


def get_secret_value(vault_name, secret_name):
    try:
        data = run_az(["keyvault", "secret", "show", "--vault-name", vault_name, "--name", secret_name])
        return data.get("value")
    except RuntimeError as e:
        # Access denied or other issue
        return f"<error: {str(e).splitlines()[0]}>"


def format_date(s):
    if not s:
        return ""
    try:
        t = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return t.isoformat()
    except Exception:
        return s


def main():
    p = argparse.ArgumentParser(description="List Key Vaults and their secrets across resource groups (uses Azure CLI).")
    p.add_argument("-g", "--resource-group", action="append", help="Resource group to search (can be provided multiple times). If omitted and --all not set, will list all vaults in the subscription.")
    p.add_argument("--all", action="store_true", help="Include all vaults in current subscription (default if no -g provided).")
    p.add_argument("--subscription", help="Subscription id or name to scope the list (optional).")
    p.add_argument("--vault", action="append", help="Vault name to include (can be provided multiple times). If provided, resource groups are ignored for those vaults.")
    p.add_argument("--parallel", type=int, default=8, help="Maximum parallel worker threads to use when fetching secrets/values (default: 8).")
    p.add_argument("--show-values", action="store_true", help="Also fetch secret values (requires access).")
    p.add_argument("--output", choices=["table", "json", "html"], default="table", help="Output format.")
    args = p.parse_args()

    if args.resource_group is None and not args.all:
        # default: list all vaults in subscription
        args.all = True

    vaults = []
    # If specific vault names supplied, get their info directly
    if args.vault:
        for vn in args.vault:
            vi = get_vault_info(vn)
            if vi:
                vaults.append(vi)
        if not vaults:
            print("No valid vaults found for provided --vault names.", file=sys.stderr)
            sys.exit(2)
    else:
        try:
            vaults = list_vaults(resource_groups=args.resource_group, subscription=args.subscription if args.subscription else None)
        except RuntimeError as e:
            print(f"Error listing vaults: {e}", file=sys.stderr)
            sys.exit(2)

    rows = []

    # Use a thread pool to list secrets across vaults and optionally fetch values in parallel.
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.parallel)) as executor:
        # Submit list_secrets tasks for each vault
        list_futures = {executor.submit(list_secrets, v.get("name")): v for v in vaults}
        # Collect secrets per vault
        vault_secrets = {}
        for fut in concurrent.futures.as_completed(list_futures):
            v = list_futures[fut]
            name = v.get("name")
            rg = v.get("resourceGroup") or v.get("properties", {}).get("resourceGroup") or ""
            try:
                secrets = fut.result()
            except Exception as e:
                print(f"Warning: error listing secrets for vault '{name}': {e}", file=sys.stderr)
                secrets = []
            vault_secrets[name] = {"vault_obj": v, "secrets": secrets, "resourceGroup": rg}

        # If we need values, submit secret value fetches across all secrets
        value_futures = {}
        if args.show_values:
            for vault_name, info in vault_secrets.items():
                for s in info["secrets"]:
                    sid = s.get("id", "")
                    secret_name = sid.split('/')[-1] if sid else s.get("name")
                    if not secret_name:
                        continue
                    f = executor.submit(get_secret_value, vault_name, secret_name)
                    value_futures[f] = (vault_name, secret_name)

        # Prepare rows; wait for value futures as needed
        value_results = {}
        if args.show_values:
            for fut in concurrent.futures.as_completed(value_futures):
                vault_name, secret_name = value_futures[fut]
                try:
                    value_results[(vault_name, secret_name)] = fut.result()
                except Exception as e:
                    value_results[(vault_name, secret_name)] = f"<error: {e}>"

        # Build rows
        for vault_name, info in vault_secrets.items():
            v = info["vault_obj"]
            rg = info["resourceGroup"]
            secrets = info["secrets"]
            if not secrets:
                rows.append({
                    "resourceGroup": rg,
                    "vault": vault_name,
                    "secret": "<no-secrets-or-error>",
                    "enabled": "",
                    "expires": "",
                    "value": "" if not args.show_values else ""
                })
                continue
            for s in secrets:
                sid = s.get("id", "")
                secret_name = sid.split('/')[-1] if sid else s.get("name")
                attrs = s.get("attributes") or {}
                enabled = attrs.get("enabled")
                expires = format_date(attrs.get("exp") or attrs.get("expires"))
                val = None
                if args.show_values and secret_name:
                    val = value_results.get((vault_name, secret_name), f"<hidden>")
                rows.append({
                    "resourceGroup": rg,
                    "vault": vault_name,
                    "secret": secret_name,
                    "enabled": str(enabled),
                    "expires": expires,
                    "value": val if val is not None else ("<hidden>" if not args.show_values else "")
                })

    if args.output == "json":
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return

    if args.output == "html":
        # render an HTML file and open in the default browser
        def render_html(rows):
            cols = ["resourceGroup", "vault", "secret", "enabled", "expires"]
            if args.show_values:
                cols.append("value")

            title = "Key Vault Secrets"
            rows_html = []
            for r in rows:
                cells = []
                for c in cols:
                    v = r.get(c, "")
                    if v is None:
                        v = ""
                    # escape HTML
                    cells.append(f"<td>{html_escape.escape(str(v))}</td>")
                rows_html.append("<tr>" + "".join(cells) + "</tr>")

            table_header = "".join(f"<th>{html_escape.escape(c)}</th>" for c in cols)
            html_content = f"""
            <!doctype html>
            <html>
            <head>
              <meta charset="utf-8">
              <title>{html_escape.escape(title)}</title>
              <style>
                body {{ font-family: Arial, Helvetica, sans-serif; padding: 16px; }}
                table {{ border-collapse: collapse; width: 100%; }}
                th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
                th {{ background: #f2f2f2; position: sticky; top: 0; }}
                tr:nth-child(even) {{ background: #fbfbfb; }}
                .value {{ font-family: monospace; white-space: pre-wrap; word-break: break-word; }}
              </style>
            </head>
            <body>
              <h1>{html_escape.escape(title)}</h1>
              <p>Generated: {html_escape.escape(datetime.utcnow().isoformat() + 'Z')}</p>
              <table>
                <thead><tr>{table_header}</tr></thead>
                <tbody>
                {''.join(rows_html)}
                </tbody>
              </table>
            </body>
            </html>
            """
            return html_content

        html_data = render_html(rows)
        # write to a temp file in the current directory so users can keep it if desired
        fname = f"keyvault_secrets_{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}.html"
        out_path = fname
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(html_data)
        try:
            webbrowser.open(f"file://{out_path}")
        except Exception:
            print(f"Wrote HTML to {out_path}")
        return

    # table output
    cols = ["resourceGroup", "vault", "secret", "enabled", "expires"]
    if args.show_values:
        cols.append("value")

    # compute widths
    widths = {c: len(c) for c in cols}
    for r in rows:
        for c in cols:
            widths[c] = max(widths[c], len(str(r.get(c, '')) if r.get(c) is not None else ''))

    # header
    hdr = "  ".join(c.ljust(widths[c]) for c in cols)
    sep = "  ".join("-" * widths[c] for c in cols)
    print(hdr)
    print(sep)
    for r in rows:
        print("  ".join(str(r.get(c, '') or '').ljust(widths[c]) for c in cols))


if __name__ == '__main__':
    main()
