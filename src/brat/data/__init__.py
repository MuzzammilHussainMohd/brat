"""BRAT enrichment data files.

Provides lookup tables for BLE device identification:
- Company IDs (manufacturer names)
- Service UUIDs (SIG service names)
- Health services (medical device detection)
- Medical name hints (device name patterns)

Data is loaded lazily and cached in memory.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass

import yaml

_DATA_DIR = Path(__file__).parent


@lru_cache(maxsize=1)
def load_company_ids() -> dict[int, str]:
    """Load company ID to name mapping.

    Returns:
        Dict mapping company ID (int) to company name (str).
    """
    path = _DATA_DIR / "company_ids.yaml"
    with path.open() as f:
        data = yaml.safe_load(f)

    result: dict[int, str] = {}
    for key, name in data.get("companies", {}).items():
        # Handle both hex string keys ("0x004C") and int keys
        if isinstance(key, str):
            company_id = int(key, 16) if key.startswith("0x") else int(key)
        else:
            company_id = int(key)
        result[company_id] = name

    return result


@lru_cache(maxsize=1)
def load_service_uuids() -> dict[str, str]:
    """Load service UUID to name mapping.

    Returns:
        Dict mapping UUID (normalized lowercase) to service name.
        16-bit UUIDs are expanded to 128-bit format.
    """
    path = _DATA_DIR / "service_uuids.yaml"
    with path.open() as f:
        data = yaml.safe_load(f)

    result: dict[str, str] = {}
    for key, name in data.get("services", {}).items():
        uuid = normalize_uuid(key)
        result[uuid] = name

    return result


@lru_cache(maxsize=1)
def load_health_services() -> dict[str, dict[str, str]]:
    """Load health service definitions.

    Returns:
        Dict mapping UUID (normalized lowercase) to service info dict.
    """
    path = _DATA_DIR / "health_services.yaml"
    with path.open() as f:
        data = yaml.safe_load(f)

    result: dict[str, dict[str, str]] = {}
    for svc in data.get("services", []):
        # Skip non-medical services
        if svc.get("medical") is False:
            continue

        uuid = normalize_uuid(svc["uuid"])
        result[uuid] = {
            "name": svc["name"],
            "source": svc.get("source", ""),
        }

    return result


@lru_cache(maxsize=1)
def load_medical_hints() -> list[str]:
    """Load medical device name hints.

    Returns:
        List of lowercase substrings that suggest medical devices.
    """
    path = _DATA_DIR / "medical_name_hints.yaml"
    with path.open() as f:
        data = yaml.safe_load(f)

    return [hint.lower() for hint in data.get("hints", [])]


def normalize_uuid(uuid: str | int) -> str:
    """Normalize a UUID to lowercase 128-bit format.

    Args:
        uuid: UUID as int (16-bit), hex string ("0x1808"), or 128-bit string.

    Returns:
        Lowercase 128-bit UUID string.
    """
    # Handle integer (16-bit)
    if isinstance(uuid, int):
        return f"0000{uuid:04x}-0000-1000-8000-00805f9b34fb"

    # Handle hex string like "0x1808"
    if uuid.startswith("0x"):
        val = int(uuid, 16)
        return f"0000{val:04x}-0000-1000-8000-00805f9b34fb"

    # Already 128-bit format - normalize to lowercase
    if len(uuid) == 36 and uuid.count("-") == 4:
        return uuid.lower()

    # 32-bit UUID (8 hex chars)
    if len(uuid) == 8 and all(c in "0123456789abcdefABCDEF" for c in uuid):
        return f"{uuid.lower()}-0000-1000-8000-00805f9b34fb"

    # 16-bit UUID (4 hex chars)
    if len(uuid) == 4 and all(c in "0123456789abcdefABCDEF" for c in uuid):
        return f"0000{uuid.lower()}-0000-1000-8000-00805f9b34fb"

    # Unknown format - return as lowercase
    return uuid.lower()


def get_company_name(company_id: int) -> str | None:
    """Get company name for a manufacturer ID.

    Args:
        company_id: Bluetooth SIG company identifier.

    Returns:
        Company name or None if unknown.
    """
    return load_company_ids().get(company_id)


def get_service_name(uuid: str) -> str | None:
    """Get service name for a UUID.

    Args:
        uuid: Service UUID (any format).

    Returns:
        Service name or None if unknown.
    """
    normalized = normalize_uuid(uuid)
    return load_service_uuids().get(normalized)


def is_health_service(uuid: str) -> dict[str, str] | None:
    """Check if a UUID is a health service.

    Args:
        uuid: Service UUID (any format).

    Returns:
        Service info dict if health service, None otherwise.
    """
    normalized = normalize_uuid(uuid)
    return load_health_services().get(normalized)


def matches_medical_hint(name: str) -> str | None:
    """Check if a device name matches any medical hint.

    Args:
        name: Device name to check.

    Returns:
        The matching hint or None.
    """
    if not name:
        return None

    name_lower = name.lower()
    for hint in load_medical_hints():
        if hint in name_lower:
            return hint
    return None


def clear_cache() -> None:
    """Clear all cached data. Used for testing."""
    load_company_ids.cache_clear()
    load_service_uuids.cache_clear()
    load_health_services.cache_clear()
    load_medical_hints.cache_clear()
