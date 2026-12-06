"""BRAT data models.

Pydantic v2 models for all BRAT data structures. This package imports nothing
from the rest of BRAT - it is the foundation layer that everything else builds on.
"""

from .adapter import AdapterInfo, AdapterRole
from .address import AddressType, BdAddr
from .device import AdvRecord, Device
from .envelope import Envelope, Problem, Status, ToolInfo
from .finding import Confidence, Evidence, Finding, Severity
from .gatt import Characteristic, Descriptor, Service
from .scan import (
    MedicalReason,
    MedicalTag,
    ProfileMatch,
    RssiStats,
    ScanDevice,
    ScanFilters,
    ScanResult,
    ScanTotals,
)

__all__ = [
    # Address
    "AddressType",
    "BdAddr",
    # Adapter
    "AdapterInfo",
    "AdapterRole",
    # Device
    "AdvRecord",
    "Device",
    # GATT
    "Service",
    "Characteristic",
    "Descriptor",
    # Finding
    "Severity",
    "Confidence",
    "Evidence",
    "Finding",
    # Envelope
    "Status",
    "Problem",
    "ToolInfo",
    "Envelope",
    # Scan
    "RssiStats",
    "MedicalReason",
    "MedicalTag",
    "ProfileMatch",
    "ScanDevice",
    "ScanFilters",
    "ScanTotals",
    "ScanResult",
]
