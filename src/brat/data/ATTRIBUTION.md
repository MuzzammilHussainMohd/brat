# Data Attribution

This directory contains data files derived from the Bluetooth SIG
Assigned Numbers repository and other sources.

## Bluetooth SIG Assigned Numbers

**Source:** https://bitbucket.org/bluetooth-SIG/public/

The Bluetooth SIG describes this as a publicly available repository
containing Assigned Numbers data.

**Files derived:**
- `company_ids.yaml` - Company Identifiers
- `service_uuids.yaml` - 16-bit Service UUIDs
- `health_services.yaml` - Health-related service UUIDs

**Snapshot Date:** 2026-12-06

**License/Terms:**

The Assigned Numbers document is marked "Bluetooth SIG Proprietary"
with use governed by SIG agreements.

**Redistribution Terms:** UNCLEAR, must be confirmed before public release.

## Medical Name Hints

**File:** `medical_name_hints.yaml`

**Source:** BRAT project list (initial set from SPEC-01)

These are common substrings in device names that may indicate medical
devices. This list was compiled from public device databases and
manufacturer documentation.

## Regenerating Data

To update the SIG data files from the latest Bluetooth SIG repository:

```bash
uv run python tools/data/update_sig_data.py
```

This downloads the current assigned numbers YAML files and regenerates
the local snapshots.
