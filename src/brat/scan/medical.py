"""Medical device tagging.

Tags BLE devices as medical based on:
1. SIG health service UUIDs (high confidence)
2. Profile with medical: true (high confidence)
3. Vendor UUID from medical profile (high confidence)
4. Device name hints (low confidence only)

SPEC-01 §6.3: Confidence rules are strict - no other heuristics allowed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..data import is_health_service, matches_medical_hint
from ..model.scan import MedicalReason, MedicalTag


@dataclass
class MedicalTagger:
    """Accumulates medical tagging reasons for a device.

    Usage:
        tagger = MedicalTagger()
        tagger.check_service_uuids(device.service_uuids)
        tagger.check_name(device.name)
        tag = tagger.build()  # Returns MedicalTag or None
    """

    reasons: list[MedicalReason] = field(default_factory=list)

    def check_service_uuids(self, uuids: list[str]) -> None:
        """Check if any service UUIDs are health services.

        Args:
            uuids: List of service UUIDs (any format).
        """
        for uuid in uuids:
            health_info = is_health_service(uuid)
            if health_info:
                self.reasons.append(
                    MedicalReason(
                        kind="sig_health_service",
                        detail=f"advertises {health_info['name']} ({uuid[:8]}...)",
                    )
                )

    def check_service_data(self, service_data: dict[str, str]) -> None:
        """Check if any service data UUIDs are health services.

        Args:
            service_data: Dict of UUID -> hex data.
        """
        for uuid in service_data:
            health_info = is_health_service(uuid)
            if health_info:
                self.reasons.append(
                    MedicalReason(
                        kind="sig_health_service",
                        detail=f"service data for {health_info['name']} ({uuid[:8]}...)",
                    )
                )

    def check_name(self, name: str | None) -> None:
        """Check if device name matches medical hints.

        Args:
            name: Device name to check.
        """
        if not name:
            return

        hint = matches_medical_hint(name)
        if hint:
            self.reasons.append(
                MedicalReason(
                    kind="name_hint",
                    detail=f"name contains '{hint}'",
                )
            )

    def add_profile_medical(self, profile_slug: str) -> None:
        """Mark as medical due to matched profile with medical: true.

        Args:
            profile_slug: The profile that matched.
        """
        self.reasons.append(
            MedicalReason(
                kind="profile_medical",
                detail=f"matches profile '{profile_slug}' (medical: true)",
            )
        )

    def add_vendor_uuid(self, profile_slug: str, uuid: str) -> None:
        """Mark as medical due to vendor UUID from medical profile.

        Args:
            profile_slug: The profile that matched.
            uuid: The vendor UUID that matched.
        """
        self.reasons.append(
            MedicalReason(
                kind="vendor_uuid",
                detail=f"vendor UUID {uuid[:8]}... from medical profile '{profile_slug}'",
            )
        )

    def build(self) -> MedicalTag | None:
        """Build the final MedicalTag from accumulated reasons.

        Returns:
            MedicalTag with appropriate confidence, or None if no reasons.
        """
        if not self.reasons:
            return None

        # Determine confidence per SPEC-01 §4.3:
        # - sig_health_service -> high
        # - profile_medical -> high
        # - vendor_uuid from medical profile -> high
        # - name_hint only -> low

        has_high_confidence = any(
            r.kind in ("sig_health_service", "profile_medical", "vendor_uuid") for r in self.reasons
        )

        confidence = "high" if has_high_confidence else "low"

        return MedicalTag(
            confidence=confidence,  # type: ignore[arg-type]
            reasons=self.reasons,
        )

    def clear(self) -> None:
        """Clear accumulated reasons."""
        self.reasons = []


def tag_medical(
    service_uuids: list[str],
    service_data: dict[str, str] | None = None,
    name: str | None = None,
    matched_profile: str | None = None,
    profile_is_medical: bool = False,
    vendor_uuid_from_profile: str | None = None,
) -> MedicalTag | None:
    """Convenience function to tag a device as medical.

    Args:
        service_uuids: List of advertised service UUIDs.
        service_data: Dict of service data UUID -> hex value.
        name: Device name.
        matched_profile: Slug of matched profile (if any).
        profile_is_medical: True if matched profile has medical: true.
        vendor_uuid_from_profile: Vendor UUID that matched a medical profile.

    Returns:
        MedicalTag or None.
    """
    tagger = MedicalTagger()
    tagger.check_service_uuids(service_uuids)

    if service_data:
        tagger.check_service_data(service_data)

    tagger.check_name(name)

    if matched_profile and profile_is_medical:
        tagger.add_profile_medical(matched_profile)

    if matched_profile and vendor_uuid_from_profile:
        tagger.add_vendor_uuid(matched_profile, vendor_uuid_from_profile)

    return tagger.build()
