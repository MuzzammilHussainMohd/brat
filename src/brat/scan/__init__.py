"""BRAT scan module.

Provides device scanning, aggregation, medical tagging, and profile matching.
"""

from .engine import Aggregator, DeviceState, ScanEngine
from .matcher import ProfileMatcher, match_profile
from .medical import MedicalTagger, tag_medical

__all__ = [
    "Aggregator",
    "DeviceState",
    "ProfileMatcher",
    "ScanEngine",
    "match_profile",
    "MedicalTagger",
    "tag_medical",
]
