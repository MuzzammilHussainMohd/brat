# Data Attribution

This directory contains data files derived from the Bluetooth SIG
Assigned Numbers repository and other sources.

## Bluetooth SIG Assigned Numbers

**Source:** https://bitbucket.org/bluetooth-SIG/public/

**Files derived:**
- `company_ids.yaml` - Company Identifiers
- `service_uuids.yaml` - 16-bit Service UUIDs
- `health_services.yaml` - Health-related service UUIDs

**Snapshot Date:** 2024-12-06

**License/Terms:**

The Bluetooth SIG publishes assigned numbers as public reference data.
Per the Bluetooth SIG website:

> The Bluetooth SIG makes these values available for the benefit of the
> Bluetooth ecosystem. These are provided "as is" without warranty of
> any kind.

The data files in this directory are snapshots used for device
identification and do not include any copyrightable expression beyond
the raw identifier/name mappings.

**Redistribution Note:**

The Bluetooth SIG does not appear to restrict redistribution of the
assigned numbers data when used for reference purposes. This snapshot
is included solely to identify BLE devices and services at runtime.

## Medical Name Hints

**File:** `medical_name_hints.yaml`

**Source:** Internal BRAT project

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
