"""Tests for brat/data/__init__.py data loading.

Target: ≥90% coverage on data module.
"""

from __future__ import annotations

import time

from brat.data import (
    clear_cache,
    get_company_name,
    get_service_name,
    is_health_service,
    load_company_ids,
    load_health_services,
    load_medical_hints,
    load_service_uuids,
    matches_medical_hint,
    normalize_uuid,
)


class TestNormalizeUuid:
    """Tests for normalize_uuid function."""

    def test_16bit_int(self) -> None:
        """16-bit int UUID expands to 128-bit."""
        result = normalize_uuid(0x1808)
        assert result == "00001808-0000-1000-8000-00805f9b34fb"

    def test_16bit_hex_string(self) -> None:
        """16-bit hex string expands to 128-bit."""
        result = normalize_uuid("0x1808")
        assert result == "00001808-0000-1000-8000-00805f9b34fb"

    def test_16bit_bare_hex(self) -> None:
        """4-char hex string expands to 128-bit."""
        result = normalize_uuid("1808")
        assert result == "00001808-0000-1000-8000-00805f9b34fb"

    def test_32bit_hex(self) -> None:
        """8-char hex string expands to 128-bit."""
        result = normalize_uuid("12345678")
        assert result == "12345678-0000-1000-8000-00805f9b34fb"

    def test_128bit_already_normalized(self) -> None:
        """128-bit UUID is lowercased."""
        result = normalize_uuid("6E400001-B5A3-F393-E0A9-E50E24DCCA9E")
        assert result == "6e400001-b5a3-f393-e0a9-e50e24dcca9e"

    def test_128bit_already_lowercase(self) -> None:
        """128-bit lowercase UUID is unchanged."""
        uuid = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
        result = normalize_uuid(uuid)
        assert result == uuid

    def test_unknown_format(self) -> None:
        """Unknown format returns lowercase."""
        result = normalize_uuid("weird-uuid-format")
        assert result == "weird-uuid-format"


class TestLoadCompanyIds:
    """Tests for load_company_ids function."""

    def test_loads_companies(self) -> None:
        """Company IDs are loaded."""
        clear_cache()
        companies = load_company_ids()
        assert isinstance(companies, dict)
        assert len(companies) > 0

    def test_known_company(self) -> None:
        """Known company IDs are present."""
        companies = load_company_ids()
        # Apple is 0x004C
        assert 0x004C in companies
        assert "Apple" in companies[0x004C]

    def test_caching(self) -> None:
        """Results are cached."""
        clear_cache()
        companies1 = load_company_ids()
        companies2 = load_company_ids()
        assert companies1 is companies2  # Same object


class TestLoadServiceUuids:
    """Tests for load_service_uuids function."""

    def test_loads_services(self) -> None:
        """Service UUIDs are loaded."""
        clear_cache()
        services = load_service_uuids()
        assert isinstance(services, dict)
        assert len(services) > 0

    def test_known_service(self) -> None:
        """Known service UUIDs are present."""
        services = load_service_uuids()
        # Generic Access is 0x1800
        assert "00001800-0000-1000-8000-00805f9b34fb" in services
        assert "Generic Access" in services["00001800-0000-1000-8000-00805f9b34fb"]

    def test_caching(self) -> None:
        """Results are cached."""
        clear_cache()
        services1 = load_service_uuids()
        services2 = load_service_uuids()
        assert services1 is services2


class TestLoadHealthServices:
    """Tests for load_health_services function."""

    def test_loads_health_services(self) -> None:
        """Health services are loaded."""
        clear_cache()
        health = load_health_services()
        assert isinstance(health, dict)
        assert len(health) > 0

    def test_glucose_service(self) -> None:
        """Glucose service is present."""
        health = load_health_services()
        glucose_uuid = "00001808-0000-1000-8000-00805f9b34fb"
        assert glucose_uuid in health
        assert health[glucose_uuid]["name"] == "Glucose"

    def test_excludes_non_medical(self) -> None:
        """Services with medical: false are excluded."""
        health = load_health_services()
        # HTTP Proxy (0x1823) is marked medical: false
        http_proxy_uuid = "00001823-0000-1000-8000-00805f9b34fb"
        assert http_proxy_uuid not in health


class TestLoadMedicalHints:
    """Tests for load_medical_hints function."""

    def test_loads_hints(self) -> None:
        """Medical hints are loaded."""
        clear_cache()
        hints = load_medical_hints()
        assert isinstance(hints, list)
        assert len(hints) > 0

    def test_all_lowercase(self) -> None:
        """All hints are lowercase."""
        hints = load_medical_hints()
        for hint in hints:
            assert hint == hint.lower()

    def test_known_hints(self) -> None:
        """Known hints are present."""
        hints = load_medical_hints()
        assert "glucose" in hints
        assert "insulin" in hints
        assert "ecg" in hints


class TestGetCompanyName:
    """Tests for get_company_name function."""

    def test_known_company(self) -> None:
        """Returns name for known company."""
        name = get_company_name(0x004C)
        assert name is not None
        assert "Apple" in name

    def test_unknown_company(self) -> None:
        """Returns None for unknown company."""
        name = get_company_name(0xFFFF)
        assert name is None


class TestGetServiceName:
    """Tests for get_service_name function."""

    def test_known_service(self) -> None:
        """Returns name for known service."""
        name = get_service_name("0x1800")
        assert name is not None
        assert "Generic Access" in name

    def test_unknown_service(self) -> None:
        """Returns None for unknown service."""
        name = get_service_name("12345678-1234-1234-1234-123456789abc")
        assert name is None

    def test_normalizes_uuid(self) -> None:
        """UUID is normalized before lookup."""
        name1 = get_service_name("0x1800")
        name2 = get_service_name("00001800-0000-1000-8000-00805f9b34fb")
        assert name1 == name2


class TestIsHealthService:
    """Tests for is_health_service function."""

    def test_known_health_service(self) -> None:
        """Returns info for health service."""
        result = is_health_service("0x1808")
        assert result is not None
        assert result["name"] == "Glucose"

    def test_non_health_service(self) -> None:
        """Returns None for non-health service."""
        result = is_health_service("0x1800")  # Generic Access
        assert result is None

    def test_unknown_uuid(self) -> None:
        """Returns None for unknown UUID."""
        result = is_health_service("12345678-1234-1234-1234-123456789abc")
        assert result is None


class TestMatchesMedicalHint:
    """Tests for matches_medical_hint function."""

    def test_matching_name(self) -> None:
        """Returns hint for matching name."""
        hint = matches_medical_hint("GlucoMeter Pro")
        assert hint is not None
        assert hint == "gluco"

    def test_case_insensitive(self) -> None:
        """Matching is case-insensitive."""
        hint = matches_medical_hint("INSULIN PUMP")
        assert hint is not None
        assert hint == "insulin"

    def test_non_matching_name(self) -> None:
        """Returns None for non-matching name."""
        hint = matches_medical_hint("Bluetooth Speaker")
        assert hint is None

    def test_empty_name(self) -> None:
        """Returns None for empty name."""
        hint = matches_medical_hint("")
        assert hint is None

    def test_null_name(self) -> None:
        """Returns None for None name."""
        hint = matches_medical_hint(None)  # type: ignore[arg-type]
        assert hint is None


class TestClearCache:
    """Tests for clear_cache function."""

    def test_clears_all_caches(self) -> None:
        """clear_cache clears all cached data."""
        # Load all data to populate caches
        load_company_ids()
        load_service_uuids()
        load_health_services()
        load_medical_hints()

        # Clear and verify caches are empty (by checking cache_info)
        clear_cache()

        # After clearing, next call should reload
        # This is verified by the cache_info.hits being 0
        assert load_company_ids.cache_info().hits == 0  # type: ignore[attr-defined]


class TestDataLoadPerformance:
    """Test that data loading meets performance requirements."""

    def test_all_data_loads_under_100ms(self) -> None:
        """All data files load in under 100ms per SPEC-01 §6.1."""
        clear_cache()

        start = time.perf_counter()
        load_company_ids()
        load_service_uuids()
        load_health_services()
        load_medical_hints()
        elapsed = time.perf_counter() - start

        assert elapsed < 0.1, f"Data loading took {elapsed * 1000:.1f}ms, expected < 100ms"
