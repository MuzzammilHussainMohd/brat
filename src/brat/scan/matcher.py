"""Profile matching for scanned devices.

Matches devices against BRAT profiles based on:
- Name patterns (substring or regex)
- Service UUIDs
- Manufacturer data (company ID and optional prefix)

SPEC-01 §6.2: Profile match block format and scoring.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..data import normalize_uuid
from ..model.scan import ProfileMatch

# Default weights per SPEC-01 §6.2
DEFAULT_WEIGHTS = {
    "name": 0.3,
    "name_re": 0.3,
    "service_uuids": 0.5,
    "manufacturer": 0.4,
}

# Default match threshold
DEFAULT_THRESHOLD = 0.5

# Generic UUID weight multiplier (hits on generic UUIDs count less)
GENERIC_UUID_WEIGHT_MULTIPLIER = 0.25


@lru_cache(maxsize=1)
def _load_generic_uuids() -> frozenset[str]:
    """Load generic UUIDs that should not drive matching alone."""
    import yaml

    generic_path = Path(__file__).parent.parent / "data" / "generic_uuids.yaml"
    if not generic_path.exists():
        return frozenset()

    with generic_path.open() as f:
        data = yaml.safe_load(f)

    uuids = set()
    for entry in data.get("generic_service_uuids", []):
        uuid = entry.get("uuid", "")
        if uuid:
            uuids.add(normalize_uuid(uuid))
    return frozenset(uuids)


@dataclass
class MatchBlock:
    """Profile match block specification.

    Parsed from profile YAML match: block.
    """

    medical: bool = False
    name: list[str] = field(default_factory=list)
    name_re: str | None = None
    service_uuids: list[str] = field(default_factory=list)
    manufacturer: list[dict[str, Any]] = field(default_factory=list)
    weights: dict[str, float] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> MatchBlock:
        """Parse match block from profile dict."""
        if data is None:
            return cls()

        # Handle name as string or list
        name = data.get("name", [])
        if isinstance(name, str):
            name = [name]

        # Handle service_uuids
        service_uuids = data.get("service_uuids", [])
        if isinstance(service_uuids, str):
            service_uuids = [service_uuids]

        # Handle manufacturer as list of dicts
        manufacturer = data.get("manufacturer", [])
        if isinstance(manufacturer, dict):
            manufacturer = [manufacturer]
        elif isinstance(manufacturer, int):
            manufacturer = [{"id": manufacturer}]

        return cls(
            medical=bool(data.get("medical", False)),
            name=name,
            name_re=data.get("name_re"),
            service_uuids=service_uuids,
            manufacturer=manufacturer,
            weights=data.get("weights", {}),
        )


@dataclass
class ProfileMatcher:
    """Matches devices against a profile's match block.

    Usage:
        block = MatchBlock.from_dict(profile["match"])
        matcher = ProfileMatcher("glucosense", block)
        result = matcher.match(
            device_name="GlucoSense-1A2B",
            service_uuids=["6e400001-b5a3-f393-e0a9-e50e24dcca9e"],
            manufacturer_data={0x0059: "0102abcd"},
        )
        if result and result.score >= 0.5:
            print(f"Matched {result.profile} with score {result.score}")
    """

    profile_slug: str
    block: MatchBlock
    threshold: float = DEFAULT_THRESHOLD

    def match(
        self,
        device_name: str | None = None,
        service_uuids: list[str] | None = None,
        manufacturer_data: dict[int, str] | None = None,
    ) -> ProfileMatch | None:
        """Match a device against this profile.

        Args:
            device_name: Device's advertised name.
            service_uuids: List of advertised service UUIDs.
            manufacturer_data: Dict of company ID -> hex data.

        Returns:
            ProfileMatch if score >= threshold, None otherwise.
        """
        service_uuids = service_uuids or []
        manufacturer_data = manufacturer_data or {}

        hits: list[tuple[str, float]] = []
        total_weight = 0.0

        # Check name patterns
        if self.block.name:
            weight = self._weight("name")
            total_weight += weight
            if device_name and self._check_name(device_name):
                hits.append(("name", weight))

        # Check name regex
        if self.block.name_re:
            weight = self._weight("name_re")
            total_weight += weight
            if device_name and self._check_name_re(device_name):
                hits.append(("name_re", weight))

        # Check service UUIDs (generic UUIDs get reduced weight on hit)
        if self.block.service_uuids:
            base_weight = self._weight("service_uuids")
            total_weight += base_weight
            matched_uuid, is_generic = self._check_service_uuids(service_uuids)
            if matched_uuid:
                # Generic UUIDs count at 0.25× weight
                hit_weight = base_weight * (GENERIC_UUID_WEIGHT_MULTIPLIER if is_generic else 1.0)
                hits.append((f"service_uuid:{matched_uuid[:8]}", hit_weight))

        # Check manufacturer data
        if self.block.manufacturer:
            weight = self._weight("manufacturer")
            total_weight += weight
            matched_mfr = self._check_manufacturer(manufacturer_data)
            if matched_mfr:
                hits.append((f"manufacturer:{matched_mfr}", weight))

        # Calculate score
        if total_weight == 0:
            return None

        hit_weight = sum(w for _, w in hits)
        score = hit_weight / total_weight

        if score < self.threshold:
            return None

        # Count distinct matcher kinds for tie-breaking
        # name and name_re both count as "name" kind
        kinds_set = set()
        for reason, _ in hits:
            if reason in ("name", "name_re"):
                kinds_set.add("name")
            elif reason.startswith("service_uuid:"):
                kinds_set.add("service_uuid")
            elif reason.startswith("manufacturer:"):
                kinds_set.add("manufacturer")
            else:
                kinds_set.add(reason)

        return ProfileMatch(
            profile=self.profile_slug,
            score=round(score, 3),
            reasons=[name for name, _ in hits],
            kinds=len(kinds_set),
        )

    def _weight(self, matcher: str) -> float:
        """Get weight for a matcher, with fallback to defaults."""
        return self.block.weights.get(matcher, DEFAULT_WEIGHTS.get(matcher, 0.3))

    def _check_name(self, device_name: str) -> bool:
        """Check if device name matches any name pattern (case-insensitive)."""
        name_lower = device_name.lower()
        for pattern in self.block.name:
            if pattern.lower() in name_lower:
                return True
        return False

    def _check_name_re(self, device_name: str) -> bool:
        """Check if device name matches the regex pattern."""
        if not self.block.name_re:
            return False
        try:
            return bool(re.match(self.block.name_re, device_name))
        except re.error:
            return False

    def _check_service_uuids(self, device_uuids: list[str]) -> tuple[str | None, bool]:
        """Check if any device UUID matches profile UUIDs.

        Returns:
            Tuple of (matched_uuid, is_generic). is_generic is True if the
            matched UUID is in the generic UUIDs list (NUS, DFU, etc.).
            Prefers non-generic matches over generic ones.
        """
        generic_uuids = _load_generic_uuids()

        # Normalize all profile UUIDs
        profile_uuids = {normalize_uuid(u) for u in self.block.service_uuids}

        # Normalize and check device UUIDs - prefer non-generic matches
        generic_match: str | None = None
        for uuid in device_uuids:
            normalized = normalize_uuid(uuid)
            if normalized in profile_uuids:
                if normalized not in generic_uuids:
                    # Non-generic match - return immediately
                    return (normalized, False)
                elif generic_match is None:
                    # Generic match - save but keep looking
                    generic_match = normalized

        if generic_match:
            return (generic_match, True)
        return (None, False)

    def _check_manufacturer(self, manufacturer_data: dict[int, str]) -> str | None:
        """Check if manufacturer data matches profile patterns."""
        for mfr_spec in self.block.manufacturer:
            mfr_id = mfr_spec.get("id")
            if mfr_id is None:
                continue

            # Handle hex string or int ID
            if isinstance(mfr_id, str):
                mfr_id = int(mfr_id, 16) if mfr_id.startswith("0x") else int(mfr_id)

            if mfr_id not in manufacturer_data:
                continue

            # Check data prefix if specified
            prefix = mfr_spec.get("prefix")
            if prefix:
                data = manufacturer_data[mfr_id].lower()
                if not data.startswith(prefix.lower()):
                    continue

            return f"0x{mfr_id:04x}"

        return None


def match_profile(
    profile_slug: str,
    match_block: dict[str, Any] | None,
    device_name: str | None = None,
    service_uuids: list[str] | None = None,
    manufacturer_data: dict[int, str] | None = None,
    threshold: float = DEFAULT_THRESHOLD,
) -> ProfileMatch | None:
    """Convenience function to match a device against a profile.

    Args:
        profile_slug: Profile identifier.
        match_block: Profile's match: block dict.
        device_name: Device's advertised name.
        service_uuids: List of advertised service UUIDs.
        manufacturer_data: Dict of company ID -> hex data.
        threshold: Minimum score to report a match.

    Returns:
        ProfileMatch if score >= threshold, None otherwise.
    """
    block = MatchBlock.from_dict(match_block)
    matcher = ProfileMatcher(profile_slug, block, threshold=threshold)
    return matcher.match(
        device_name=device_name,
        service_uuids=service_uuids,
        manufacturer_data=manufacturer_data,
    )


def validate_match_block(match_block: dict[str, Any] | None) -> list[str]:
    """Validate a profile's match block.

    Args:
        match_block: The match: block dict from a profile.

    Returns:
        List of validation errors (empty if valid).
    """
    errors: list[str] = []

    if not match_block:
        return errors  # Empty match block is valid (no matching)

    # Check name field
    name = match_block.get("name")
    if name is not None:
        if isinstance(name, str):
            if not name:
                errors.append("match.name: empty string")
        elif isinstance(name, list):
            if not name:
                errors.append("match.name: empty list")
            for i, n in enumerate(name):
                if not isinstance(n, str):
                    errors.append(f"match.name[{i}]: must be string")
        else:
            errors.append("match.name: must be string or list of strings")

    # Check name_re field
    name_re = match_block.get("name_re")
    if name_re is not None:
        if not isinstance(name_re, str):
            errors.append("match.name_re: must be string")
        else:
            try:
                re.compile(name_re)
            except re.error as e:
                errors.append(f"match.name_re: invalid regex: {e}")

    # Check service_uuids field
    service_uuids = match_block.get("service_uuids")
    if service_uuids is not None:
        if isinstance(service_uuids, str):
            pass  # Single UUID is valid
        elif isinstance(service_uuids, list):
            for i, uuid in enumerate(service_uuids):
                if not isinstance(uuid, str):
                    errors.append(f"match.service_uuids[{i}]: must be string")
        else:
            errors.append("match.service_uuids: must be string or list")

    # Check manufacturer field
    manufacturer = match_block.get("manufacturer")
    if manufacturer is not None:
        if isinstance(manufacturer, int):
            pass  # Single ID is valid
        elif isinstance(manufacturer, dict):
            if "id" not in manufacturer:
                errors.append("match.manufacturer: missing 'id' field")
        elif isinstance(manufacturer, list):
            for i, mfr in enumerate(manufacturer):
                if isinstance(mfr, int):
                    pass
                elif isinstance(mfr, dict):
                    if "id" not in mfr:
                        errors.append(f"match.manufacturer[{i}]: missing 'id' field")
                else:
                    errors.append(f"match.manufacturer[{i}]: must be int or dict")
        else:
            errors.append("match.manufacturer: must be int, dict, or list")

    # Check weights field
    weights = match_block.get("weights")
    if weights is not None:
        if not isinstance(weights, dict):
            errors.append("match.weights: must be dict")
        else:
            valid_keys = {"name", "name_re", "service_uuids", "manufacturer"}
            for key, value in weights.items():
                if key not in valid_keys:
                    errors.append(f"match.weights: unknown key '{key}'")
                if not isinstance(value, (int, float)):
                    errors.append(f"match.weights.{key}: must be number")
                elif value < 0 or value > 1:
                    errors.append(f"match.weights.{key}: must be 0-1")

    return errors
