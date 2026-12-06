"""BRAT scan module.

Provides device scanning, aggregation, medical tagging, and profile matching.
"""

from .matcher import ProfileMatcher, match_profile
from .medical import MedicalTagger, tag_medical

__all__ = [
    "ProfileMatcher",
    "match_profile",
    "MedicalTagger",
    "tag_medical",
]
