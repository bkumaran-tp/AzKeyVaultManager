# AzKeyVaultManager - List Key Vault secrets (Azure CLI)

This small utility lists Azure Key Vaults and the secrets they contain using the Azure CLI (`az`). It is designed to help you quickly inspect configuration secrets across multiple resource groups.

Prerequisites

- Azure CLI installed and in your PATH (`az`).
- Logged in with an account that has access to the Key Vaults and secrets you wish to inspect: `az login` or use a cloud shell with default credentials.
- (Optional) If you want to fetch secret *values*, you need `get` permission on secrets for the Key Vault access policy or an appropriate RBAC role.

Files

- `scripts/list_keyvault_secrets.py`: main script. Run with Python 3.

New features

- `--vault`: specify one or more vault names to inspect directly (repeatable). When used, resource group filtering is ignored for those vaults.
- `--parallel N`: control maximum parallel worker threads for listing secrets and fetching values (default: 8). Useful for speeding up large inventories.
- `--output html`: render results as a formatted HTML table and open it in your default browser. Useful for quick visual inspection.

Usage

Basic (list all vaults in current subscription):

```bash
python3 scripts/list_keyvault_secrets.py
```

List vaults in one or more resource groups (repeat `-g`):

```bash
python3 scripts/list_keyvault_secrets.py -g myResourceGroup -g anotherRg
```

Include secret values (requires permission):

```bash
python3 scripts/list_keyvault_secrets.py -g myRg --show-values
```

Output options:
- `--output table` (default)
- `--output json`

Examples

List everything in the current subscription and show values:

```bash
python3 scripts/list_keyvault_secrets.py --all --show-values
```

List vaults in specific resource groups and print JSON:

```bash
python3 scripts/list_keyvault_secrets.py -g rg1 -g rg2 --output json
```

Notes

- The script uses the Azure CLI under the hood, so it will follow whatever subscription and credentials the CLI is currently configured to use.
- If you see permission errors when fetching secret values, ensure your account has the proper Key Vault access policy or RBAC role.

If you want, I can:
- Add a `--vault` flag to target specific vault names directly.
- Add CSV export or grouping by resource group.
- Add parallel requests to speed up large inventories.

TUI usage

After installing dependencies (`pip install -r requirements.txt`), run:

```bash
python scripts/keyvault_tui.py --all --show-values
```

The TUI supports commands: `filter <field> <substr>`, `clear`, `showvalues`, `hidevalues`, `refresh`, `next`, `prev`, `export <path>`, `pagesize <n>`, `quit`.

Web UI (Flask)

I added a small Flask-based web UI that serves a dynamic page at `/` and an API endpoint `/api/secrets` which calls the underlying inventory script. To run:

```bash
pip install -r requirements.txt
python scripts/web_app.py
# then open http://127.0.0.1:5000 in your browser
```

The page supports specifying a resource group or vault, choosing `Show values` (will re-run the inventory and requires Key Vault permissions), adjusting `Parallel`, refreshing, and exporting CSV.

Tailwind CSS build (optional)

If you'd like to use the locally built Tailwind CSS (recommended for offline or custom theming), install Node.js/npm and run:

```bash
npm install
npm run build:css
# Output will be written to `static/tailwind.css` and used by the web UI template.
```

Security note: This simple app runs locally and shells out to the Azure CLI. Do not expose it to untrusted networks without adding authentication.

