#!/usr/bin/env python3
"""
Interactive TUI for Key Vault secrets inventory.

This script calls `list_keyvault_secrets.py --output json` under the hood
and provides a simple interactive terminal viewer using `rich`.

Features:
- paging, filtering by `resourceGroup`, `vault`, `secret` substring
- toggle show-values (re-runs the underlying script when needed)
- refresh, export CSV
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
from typing import Any, Dict, List, Optional

from rich.console import Console
from rich.table import Table

console = Console()


def run_inventory(show_values: bool, resource_groups: Optional[List[str]] = None, vaults: Optional[List[str]] = None, parallel: int = 8, subscription: Optional[str] = None) -> List[Dict[str, Any]]:
    script_path = os.path.join(os.path.dirname(__file__), "list_keyvault_secrets.py")
    if not os.path.exists(script_path):
        console.print(f"[red]Error:[/red] inventory script not found at {script_path}")
        sys.exit(2)

    cmd = [sys.executable, script_path, "--output", "json", "--parallel", str(parallel)]
    if show_values:
        cmd.append("--show-values")
    if resource_groups:
        for rg in resource_groups:
            cmd.extend(["-g", rg])
    if vaults:
        for v in vaults:
            cmd.extend(["--vault", v])
    if subscription:
        cmd.extend(["--subscription", subscription])

    try:
        proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error:[/red] failed to run inventory: {e}\n{e.stderr}")
        return []

    try:
        data = json.loads(proc.stdout or "[]")
    except Exception as e:
        console.print(f"[red]Error:[/red] failed to parse JSON output: {e}")
        return []

    return data


def display_page(rows: List[Dict[str, Any]], page: int, page_size: int, show_values: bool, filters: Dict[str, str]):
    total = len(rows)
    start = page * page_size
    end = min(total, start + page_size)

    table = Table(show_lines=False)
    table.add_column("#", style="dim", width=6)
    table.add_column("ResourceGroup", style="cyan")
    table.add_column("Vault", style="green")
    table.add_column("Secret", style="magenta")
    table.add_column("Enabled", style="yellow")
    table.add_column("Expires", style="dim")
    if show_values:
        table.add_column("Value", style="white")

    for i, r in enumerate(rows[start:end], start=start + 1):
        vals = [str(i), r.get("resourceGroup", ""), r.get("vault", ""), r.get("secret", ""), r.get("enabled", ""), r.get("expires", "")]
        if show_values:
            vals.append(str(r.get("value", "")))
        table.add_row(*vals)

    console.clear()
    console.print(table)
    console.print(f"Showing {start + 1}-{end} of {total} rows. Page {page + 1}. Filters: {filters}")


def apply_filters(rows: List[Dict[str, Any]], filters: Dict[str, str]) -> List[Dict[str, Any]]:
    if not filters:
        return rows
    out = []
    for r in rows:
        ok = True
        for k, v in filters.items():
            rv = str(r.get(k, "") or "")
            if v.lower() not in rv.lower():
                ok = False
                break
        if ok:
            out.append(r)
    return out


def export_csv(rows: List[Dict[str, Any]], path: str):
    cols = ["resourceGroup", "vault", "secret", "enabled", "expires", "value"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([r.get(c, "") for c in cols])
    console.print(f"Wrote CSV to {path}")


def repl(initial_rows: List[Dict[str, Any]], initial_show_values: bool, resource_groups: Optional[List[str]], vaults: Optional[List[str]], parallel: int, subscription: Optional[str]):
    rows = initial_rows
    show_values = initial_show_values
    filters: Dict[str, str] = {}
    page = 0
    page_size = 20

    while True:
        filtered = apply_filters(rows, filters)
        if not filtered:
            console.print("No rows match filters.")
        display_page(filtered, page, page_size, show_values, filters)

        console.print("Commands: [bold]filter <field> <substr>[/], [bold]clear[/], [bold]showvalues[/], [bold]hidevalues[/], [bold]refresh[/], [bold]next[/], [bold]prev[/], [bold]export <path>[/], [bold]pagesize <n>[/], [bold]quit[/]")
        try:
            cmd = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\nExiting.")
            return
        if not cmd:
            continue
        parts = cmd.split()
        c = parts[0].lower()
        if c == "quit" or c == "q" or c == "exit":
            return
        elif c == "filter" and len(parts) >= 3:
            field = parts[1]
            value = " ".join(parts[2:])
            if field not in ("resourceGroup", "vault", "secret"):
                console.print("Supported filter fields: resourceGroup, vault, secret")
                continue
            filters[field] = value
            page = 0
        elif c == "clear":
            filters = {}
            page = 0
        elif c == "showvalues":
            if show_values:
                console.print("Values already shown.")
                continue
            show_values = True
            console.print("Fetching values (this will re-run the inventory)...")
            rows = run_inventory(show_values, resource_groups, vaults, parallel, subscription)
            page = 0
        elif c == "hidevalues":
            if not show_values:
                console.print("Values already hidden.")
                continue
            show_values = False
            console.print("Reloading without values (this will re-run the inventory)...")
            rows = run_inventory(show_values, resource_groups, vaults, parallel, subscription)
            page = 0
        elif c == "refresh":
            console.print("Refreshing inventory...")
            rows = run_inventory(show_values, resource_groups, vaults, parallel, subscription)
            page = 0
        elif c == "next":
            page += 1
        elif c == "prev":
            page = max(0, page - 1)
        elif c == "export" and len(parts) >= 2:
            path = " ".join(parts[1:])
            export_csv(apply_filters(rows, filters), path)
        elif c == "pagesize" and len(parts) == 2:
            try:
                page_size = max(1, int(parts[1]))
                page = 0
            except ValueError:
                console.print("Invalid number for pagesize")
        else:
            console.print("Unknown command. Type 'help' for commands.")


def main():
    p = argparse.ArgumentParser(description="TUI for KeyVault secrets (uses list_keyvault_secrets.py)")
    p.add_argument("-g", "--resource-group", action="append", help="Resource group to include (repeatable)")
    p.add_argument("--vault", action="append", help="Vault name to include (repeatable)")
    p.add_argument("--show-values", action="store_true", help="Fetch secret values (requires permission)")
    p.add_argument("--parallel", type=int, default=8, help="Parallel workers forwarded to underlying script")
    p.add_argument("--subscription", help="Subscription id or name to scope the list (optional).")
    args = p.parse_args()

    initial = run_inventory(args.show_values, args.resource_group, args.vault, args.parallel, args.subscription)
    repl(initial, args.show_values, args.resource_group, args.vault, args.parallel, args.subscription)


if __name__ == "__main__":
    main()
