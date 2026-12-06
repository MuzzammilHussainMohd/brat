# SPEC-01 M1: Model, Data Files, Enrichment, Matching

## What this milestone added

M1 builds the scan command's data layer: Pydantic models for scan results, YAML data files for BLE enrichment (company IDs, service UUIDs, health services), profile matching logic with weighted scoring, and medical device tagging with confidence levels. No radio code—everything works from cached/replayed data. Coverage on new modules is 94%: `data/__init__.py` at 98%, `scan/matcher.py` at 91%, `scan/medical.py` at 98%, `model/scan.py` at 100%.

Also refined the btmgmt fixture to patch `brat.hw.mgmt.subprocess.run` instead of the global `subprocess.run`, per user request.

## How the pieces connect

```
Data layer:
  src/brat/data/
    company_ids.yaml      → load_company_ids() → {0x004C: "Apple", ...}
    service_uuids.yaml    → load_service_uuids() → {"00001800-...": "Generic Access"}
    health_services.yaml  → load_health_services() → {"00001808-...": {"name": "Glucose"}}
    medical_hints.yaml    → load_medical_hints() → ["glucose", "insulin", "cgm", ...]

Matching flow:
  Profile YAML match: block → MatchBlock.from_dict() → ProfileMatcher.match()
    → ProfileMatch(profile="glucosense", score=0.75, reasons=["name", "service_uuid"])

Medical tagging:
  ScanDevice → MedicalTagger
    .check_service_uuids() → sig_health_service reason
    .check_name()          → name_hint reason  
    .add_profile_medical() → profile_medical reason
    .build() → MedicalTag(confidence="high"|"low", reasons=[...])

Models:
  ScanResult
    ├── ScanFilters (name, addresses, medical, profile, ...)
    ├── ScanTotals (devices, live, cached_only, medical, matched)
    └── ScanDevice[]
         ├── RssiStats (last, min, max, avg, samples)
         ├── MedicalTag? (confidence, reasons[])
         └── ProfileMatch[] (profile, score, reasons)
```

## Key code to read

1. **src/brat/data/__init__.py:26-66** - Cached data loaders using `@lru_cache`. `normalize_uuid()` expands 16-bit SIG UUIDs to 128-bit format for consistent lookups.

2. **src/brat/scan/matcher.py:31-75** - `MatchBlock` dataclass parsing from profile YAML. Handles name as string or list, manufacturer as int/dict/list, weights with defaults.

3. **src/brat/scan/matcher.py:78-175** - `ProfileMatcher` class. Weighted scoring across name/name_re/service_uuids/manufacturer. Only reports matches above threshold (default 0.5).

4. **src/brat/scan/medical.py:21-139** - `MedicalTagger` accumulates reasons, then `build()` determines confidence. High confidence requires SIG health service, profile medical flag, or vendor UUID from medical profile. Name hints alone → low confidence.

5. **src/brat/model/scan.py:1-200** - Frozen Pydantic models for scan output. `ScanDevice` aggregates all device state. `ScanResult` wraps the full scan session.

6. **tests/fixtures/hw/btmgmt.py:135-165** - Narrowed patch scope to `brat.hw.mgmt.subprocess.run` instead of global, so other subprocess calls aren't intercepted.

## Try it yourself

```bash
# Run M1 tests
uv run pytest tests/unit/test_data_loader.py tests/unit/test_scan_matcher.py \
  tests/unit/test_scan_medical.py tests/unit/test_scan_models.py -v

# Check coverage on new modules
uv run pytest tests/unit/test_data_loader.py tests/unit/test_scan_matcher.py \
  tests/unit/test_scan_medical.py tests/unit/test_scan_models.py \
  --cov=src/brat/data --cov=src/brat/scan --cov-report=term-missing

# Output should show:
#   brat.data: 98%
#   brat.scan.matcher: 91%
#   brat.scan.medical: 98%
#   model/scan.py: 100%
#   TOTAL: 94%

# Try the data loaders
uv run python -c "
from brat.data import get_company_name, is_health_service, matches_medical_hint
print(f'Company 0x004C: {get_company_name(0x004C)}')
print(f'Is 0x1808 health service: {is_health_service(\"0x1808\")}')
print(f'Medical hint in \"GlucoMeter\": {matches_medical_hint(\"GlucoMeter\")}')
"
```

## New concepts

- **UUID normalization** - 16-bit UUIDs (0x1808) expand to 128-bit (00001808-0000-1000-8000-00805f9b34fb) for consistent lookup. All lookups use the 128-bit form.

- **Weighted scoring** - Profile match blocks specify weights for each matcher type. Final score = sum(matched weights) / sum(all weights). Default weights: name 0.3, name_re 0.3, service_uuids 0.5, manufacturer 0.4.

- **Medical confidence levels** - High confidence requires objective signals (SIG health service UUID, profile `medical: true`, vendor UUID from medical profile). Name hints alone ("glucose", "cgm") are low confidence—useful for flagging but not definitive.

- **Narrowed patching** - `patch("brat.hw.mgmt.subprocess.run")` only intercepts calls made through the mgmt module's import, leaving other subprocess usage unaffected.

## Decisions you made

1. **lru_cache for data files** - Data files are small (~100KB each) and change only on BRAT updates. Caching in memory avoids repeated YAML parsing during scan loops.

2. **Separate health_services from service_uuids** - Not all SIG services are medical. The health_services file explicitly marks medical services and can include vendor-specific medical UUIDs.

3. **Confidence model** - Per SPEC-01 §6.3, name hints alone are not sufficient for high confidence. A device named "GlucoMeter" could be a toy; a device advertising the Glucose service (0x1808) is definitively medical.

4. **Frozen Pydantic models** - Scan results are immutable after creation. This prevents accidental mutation during JSON serialization or multi-threaded access.

## What's fragile

1. **SIG data staleness** - The company_ids.yaml and service_uuids.yaml are snapshots. `tools/data/update_sig_data.py` can regenerate them, but new BLE devices may not match until data is updated.

2. **Regex in name_re** - User-defined regexes in profiles could be invalid or slow. `validate_match_block()` catches invalid regex but doesn't guard against pathological patterns.

3. **Cache invalidation** - `clear_cache()` exists but isn't called automatically. Hot-reloading profiles after modifying data files requires explicit cache clearing.
