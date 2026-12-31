# KathirVault

A Windows desktop tool that generates a rooftop solar customer's paperwork — warranty cards, EB annexures, SLDs, datasheets, signed invoices, geotag sheets and more — straight from the CRM export, with built-in checks so nothing goes out missing or wrong.

Staff run `KathirVault.exe`; there is nothing to install and no server. It is distributed as a single `.exe` with a `config/` folder next to it.

## What it solves

A rooftop solar installer (here, for the Kerala and Tamil Nadu PM Surya Ghar / state subsidy process) has to hand each customer a stack of documents: warranty cards, EB-linked annexures, single-line diagrams, panel/inverter datasheets, a signed sales invoice, geotagged installation photos, and more. Getting any one of these wrong — a missing serial number, an un-signed invoice, an SLD that doesn't match the installed capacity — causes rework or a rejected subsidy claim.

KathirVault:
- Pulls customer data from a CRM export (CSV/XLSX) or directly from Zoho CRM (read-only).
- Fills in missing EB-related fields (section, tariff, supply voltage, connected load) by reading the customer's KSEB bill or TNEB service-details PDF — never overwriting what's already in the sheet.
- Picks the right SLD, panel datasheet and inverter datasheet for each customer by matching their system's specs against a folder of named PDF files (no manual lookup).
- Runs a set of checks before generating anything, so a document is only produced once the data behind it is complete and consistent; every problem is reported as a plain sentence a staff member can act on.
- Stamps a signature onto the sales invoice, merges geotag photos into one PDF, and builds the EB annexure from an inverter spec table.
- Keeps a record of what was generated for each customer so documents are never silently overwritten (re-runs create v2, v3, ... instead).

## How it's built

- **UI**: an HTML/JS window (`kvdocs/webui/`) shown in a native window via `pywebview`, talking to the Python engine through a small JS-API bridge (`kvdocs/webapi.py`). A Tkinter window (`--classic`) is kept as a fallback.
- **Engine** (`kvdocs/`): plain Python modules, each responsible for one thing — reading EB PDFs, choosing library files, running checks, generating documents, syncing settings across laptops, etc. (see below).
- **Packaging**: PyInstaller (`build_exe.bat`) bundles everything into one `KathirVault.exe`, including the web UI assets.
- **Config-driven**: adding a new document type is a config change (a template + a catalog entry), not a code change.

## Key modules

| Module | Responsibility |
|---|---|
| `config.py` | Loads `config/`: field definitions, app paths, and each state's rules and document catalog |
| `checks.py` | Pre-generation validation — stops a document rather than generate it with bad data |
| `generate.py` | Fills templates, converts to PDF, and only moves finished documents into the customer's folder once every one of them succeeded |
| `eb.py` / `tn_eb.py` | Reads KSEB / TNEB bill PDFs (text-only, no OCR) to fill missing EB fields, matched by consumer number |
| `post_kseb.py` | Fills the commissioning date from a post-installation KSEB bill |
| `sld.py` | Chooses the matching single-line diagram from a folder of PDFs named by spec |
| `library.py` | Chooses matching panel/inverter datasheets the same way |
| `inverter_specs.py` | Looks up an inverter model's electrical values from an Excel table, for the annexure |
| `invoice.py` | Finds the customer's sales invoice PDF and stamps the signature onto page 1 |
| `geotag.py` | Merges a customer's installation photos into one PDF |
| `importer.py` | Reads a CRM export and merges it into the working sheet — plan first, then apply, so staff can review changes before they're written |
| `zoho.py` | Optional read-only alternative to a CRM export: pulls customers (and, optionally, invoice PDFs from Zoho Books) directly from Zoho |
| `mapping.py` | Saved column-mapping profiles, so a new CRM export layout only needs a new profile |
| `settings_sync.py` | Keeps templates, rules and library files in sync across every laptop via a shared folder, without a server |
| `watch.py` | Lets the window refresh itself when underlying files change, without a restart |
| `dashboard.py` | Read-only counts and lists for the Dashboard page |
| `gui.py` | The Tkinter fallback window (`--classic`) |
| `webapi.py` | Bridge between the HTML window and the engine above |

## Running it

Staff use the built executable:

```
KathirVault.exe                      the normal window
KathirVault.exe --classic            the earlier Tkinter window (kept as a backup)
KathirVault.exe --import             CRM import wizard on its own
KathirVault.exe --zoho               read from Zoho, then the same wizard
KathirVault.exe --selftest <consumer no> [doc ids...]   headless check, writes selftest.txt
```

To run from source instead (for development):

```
pip install -r requirements.txt
Start.bat
```

To rebuild the executable:

```
build_exe.bat
```

## Configuration

- `config/fields.json` — the customer data fields the tool knows about.
- `config/zoho_config.example.json` → copy to `zoho_config.json` and fill in to enable reading from Zoho CRM (and optionally Zoho Books for invoice PDFs). This file holds the Zoho login and is never committed or synced.
- `config/zoho_fields.example.json` → which Zoho fields to read; safe to share across laptops.
- `config/states/<state>/` (not included here; populated per deployment) — each state's document catalog, Word templates, and the SLD/datasheet/library folders.

Customer data, generated output, EB PDFs, invoices, geotag photos and the Zoho login never leave the local machine except through the shared-settings sync described in `settings_sync.py`, and that sync explicitly excludes the Zoho credentials and per-laptop app settings.

## Tests

```
pytest
```

Covers checks/generation logic, EB PDF reading (Kerala and Tamil Nadu), the importer, library/SLD matching, settings sync, the warranty-card and annexure builders, and more (`source/tests/`).
