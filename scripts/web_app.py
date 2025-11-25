#!/usr/bin/env python3
"""Small Flask app to browse Key Vault secrets inventory.

This app calls the existing `list_keyvault_secrets.py` script to produce JSON
and exposes a simple web UI to search, filter and optionally show secret values.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any, Dict, List, Optional

from flask import Flask, jsonify, render_template, request
import time

# simple in-memory caches
vaults_cache = {}  # key -> (ts, data)
rgstats_cache = {}
CACHE_TTL = 300


app = Flask(__name__, template_folder=os.path.join(os.path.dirname(__file__), "../templates"), static_folder=os.path.join(os.path.dirname(__file__), "../static"))


def run_inventory(show_values: bool = False, resource_groups: Optional[List[str]] = None, vaults: Optional[List[str]] = None, parallel: int = 8, subscription: Optional[str] = None) -> Any:
    script_path = os.path.join(os.path.dirname(__file__), "list_keyvault_secrets.py")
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
        return json.loads(proc.stdout or "[]")
    except subprocess.CalledProcessError as e:
        return {"error": "inventory failed", "stderr": e.stderr or str(e)}
    except Exception as e:
        return {"error": str(e)}


def list_vaults(resource_group: Optional[str] = None, subscription: Optional[str] = None) -> Any:
    """Return a list of vaults (names) optionally filtered by resource group."""
    az = "az"
    cmd = [az, "keyvault", "list", "-o", "json"]
    if resource_group:
        cmd.extend(["--resource-group", resource_group])
    if subscription:
        cmd.extend(["--subscription", subscription])
    try:
        proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
        data = json.loads(proc.stdout or "[]")
        # return list of names
        return [ {"name": v.get("name"), "resourceGroup": v.get("resourceGroup") } for v in data ]
    except subprocess.CalledProcessError as e:
        return {"error": "az keyvault list failed", "stderr": e.stderr or str(e)}
    except Exception as e:
        return {"error": str(e)}


def _cache_get(cache: dict, key: str):
    entry = cache.get(key)
    if not entry:
        return None
    ts, data = entry
    if time.time() - ts > CACHE_TTL:
        try:
            del cache[key]
        except KeyError:
            pass
        return None
    return data


def _cache_set(cache: dict, key: str, data: Any):
    cache[key] = (time.time(), data)


@app.route("/api/secrets")
def api_secrets():
    show_values = request.args.get("show_values", "0").lower() in ("1", "true", "yes", "on")
    parallel = int(request.args.get("parallel", "8"))
    subscription = request.args.get("subscription")
    rgs = request.args.getlist("rg")
    vaults = request.args.getlist("vault")
    data = run_inventory(show_values, rgs if rgs else None, vaults if vaults else None, parallel, subscription)
    return jsonify(data)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/vaults")
def api_vaults():
    """Return vaults for a given resource group (or all vaults if no rg)."""
    rg = request.args.get("rg")
    subscription = request.args.get("subscription")
    key = f"vaults:{subscription or ''}:{rg or ''}"
    cached = _cache_get(vaults_cache, key)
    if cached is not None:
        return jsonify(cached)
    data = list_vaults(rg if rg else None, subscription)
    _cache_set(vaults_cache, key, data)
    return jsonify(data)


@app.route("/api/rgstats")
def api_rgstats():
    """Return resource groups with counts of secrets (quick inventory)."""
    subscription = request.args.get("subscription")
    key = f"rgstats:{subscription or ''}"
    cached = _cache_get(rgstats_cache, key)
    if cached is not None:
        return jsonify(cached)

    # run a light inventory (no secret values) to collect counts
    data = run_inventory(False, None, None, parallel=4, subscription=subscription)
    if isinstance(data, dict) and data.get("error"):
        return jsonify(data)

    counts = {}
    for item in data:
        rg = item.get("resourceGroup") or "(none)"
        counts[rg] = counts.get(rg, 0) + 1

    out = [{"resourceGroup": rg, "count": counts[rg]} for rg in sorted(counts.keys())]
    _cache_set(rgstats_cache, key, out)
    return jsonify(out)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
