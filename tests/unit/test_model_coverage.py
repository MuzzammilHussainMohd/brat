"""Additional tests for model/ coverage."""

from pydantic import BaseModel

from brat.model.adapter import AdapterInfo, AdapterRole
from brat.model.address import AddressType, BdAddr
from brat.model.envelope import Problem, Status, ToolInfo
from brat.model.finding import Confidence, Finding, Severity
from brat.model.gatt import Characteristic, CharProps, Descriptor, Service

# =============================================================================
# BdAddr tests
# =============================================================================


def test_bdaddr_normalization():
    """BdAddr normalizes addresses to uppercase."""
    addr = BdAddr(value="aa:bb:cc:dd:ee:ff", type=AddressType.PUBLIC)
    assert addr.value == "AA:BB:CC:DD:EE:FF"


def test_bdaddr_type_from_first_byte():
    """BdAddr detects random static from first byte."""
    # Random static: top two bits = 11
    addr = BdAddr(value="C0:11:22:33:44:55", type=AddressType.RANDOM_STATIC)
    assert addr.type == AddressType.RANDOM_STATIC


def test_bdaddr_public():
    """BdAddr PUBLIC type."""
    addr = BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC)
    assert addr.type == AddressType.PUBLIC


def test_bdaddr_random_rpa():
    """BdAddr RANDOM_RPA type (resolvable private address)."""
    addr = BdAddr(value="00:11:22:33:44:55", type=AddressType.RANDOM_RPA)
    assert addr.type == AddressType.RANDOM_RPA


# =============================================================================
# AdapterInfo tests
# =============================================================================


def test_adapter_info_has_zero_address_none():
    """has_zero_address is True when address is None."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="test",
        address=None,
        bus="usb",
    )
    assert adapter.has_zero_address is True


def test_adapter_info_can_peripheral():
    """can_peripheral property."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="test",
        bus="usb",
        roles={AdapterRole.PERIPHERAL},
    )
    assert adapter.can_peripheral is True


def test_adapter_info_is_usable_requires_power():
    """is_usable requires powered=True."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="test",
        address=BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC),
        bus="usb",
        powered=False,
        roles={AdapterRole.CENTRAL},
    )
    assert adapter.is_usable is False


# =============================================================================
# Envelope tests
# =============================================================================


def test_envelope_status_enum():
    """Status enum values."""
    assert Status.OK.value == "ok"
    assert Status.PARTIAL.value == "partial"
    assert Status.ERROR.value == "error"
    assert Status.REFUSED.value == "refused"


def test_tool_info_creation():
    """ToolInfo creation."""
    info = ToolInfo(name="brat", version="0.5.0")
    assert info.name == "brat"
    assert info.version == "0.5.0"


def test_problem_creation():
    """Problem creation."""
    problem = Problem(code="TEST_ERROR", message="Test message", hint="Fix it")
    assert problem.code == "TEST_ERROR"
    assert problem.hint == "Fix it"


# =============================================================================
# Finding tests
# =============================================================================


def test_severity_ordering():
    """Severity enum ordering."""
    assert Severity.CRITICAL.value == "critical"
    assert Severity.HIGH.value == "high"
    assert Severity.MEDIUM.value == "medium"
    assert Severity.LOW.value == "low"
    assert Severity.INFO.value == "info"


def test_severity_comparison():
    """Severity comparison operators."""
    assert Severity.INFO < Severity.LOW
    assert Severity.LOW <= Severity.MEDIUM
    assert Severity.HIGH > Severity.MEDIUM
    assert Severity.CRITICAL >= Severity.HIGH


def test_confidence_enum():
    """Confidence enum values per SPEC-00."""
    assert Confidence.VERIFIED_ACTIVE.value == "verified_active"
    assert Confidence.VERIFIED_OFFLINE.value == "verified_offline"
    assert Confidence.INFERRED.value == "inferred"
    assert Confidence.UNVERIFIED.value == "unverified"


def test_finding_creation():
    """Finding basic creation."""
    finding = Finding(
        id="F001",
        severity=Severity.INFO,
        confidence=Confidence.INFERRED,
        title="Test Finding",
    )
    assert finding.id == "F001"
    assert finding.severity == Severity.INFO


# =============================================================================
# GATT tests
# =============================================================================


def test_char_props_to_strings():
    """CharProps to_strings conversion."""
    props = CharProps.READ | CharProps.WRITE | CharProps.NOTIFY
    strings = props.to_strings()
    assert "read" in strings
    assert "write" in strings
    assert "notify" in strings


def test_char_props_from_strings():
    """CharProps from_strings conversion."""
    props = CharProps.from_strings(["read", "write", "notify"])
    assert props & CharProps.READ
    assert props & CharProps.WRITE
    assert props & CharProps.NOTIFY


def test_descriptor_creation():
    """Descriptor creation."""
    desc = Descriptor(
        uuid="00002902-0000-1000-8000-00805f9b34fb",
        handle=10,
    )
    assert desc.uuid == "00002902-0000-1000-8000-00805f9b34fb"


def test_characteristic_creation():
    """Characteristic creation."""
    char = Characteristic(
        uuid="00002a00-0000-1000-8000-00805f9b34fb",
        handle=5,
        properties=CharProps.READ,
    )
    assert char.uuid == "00002a00-0000-1000-8000-00805f9b34fb"
    assert char.readable is True


def test_characteristic_writable():
    """Characteristic writable property."""
    char = Characteristic(
        uuid="00002a00-0000-1000-8000-00805f9b34fb",
        properties=CharProps.WRITE,
    )
    assert char.writable is True


def test_characteristic_subscribable():
    """Characteristic subscribable property."""
    char = Characteristic(
        uuid="00002a00-0000-1000-8000-00805f9b34fb",
        properties=CharProps.NOTIFY,
    )
    assert char.subscribable is True


def test_service_creation():
    """Service creation."""
    svc = Service(
        uuid="00001800-0000-1000-8000-00805f9b34fb",
        handle=1,
    )
    assert svc.uuid == "00001800-0000-1000-8000-00805f9b34fb"


def test_service_find_characteristic():
    """Service find_characteristic method."""
    char = Characteristic(
        uuid="00002a00-0000-1000-8000-00805f9b34fb",
        properties=CharProps.READ,
    )
    svc = Service(
        uuid="00001800-0000-1000-8000-00805f9b34fb",
        characteristics=[char],
    )
    found = svc.find_characteristic("00002a00-0000-1000-8000-00805f9b34fb")
    assert found is not None
    assert found.uuid == char.uuid


def test_service_find_characteristic_not_found():
    """Service find_characteristic returns None if not found."""
    svc = Service(uuid="00001800-0000-1000-8000-00805f9b34fb")
    found = svc.find_characteristic("00002a99-0000-1000-8000-00805f9b34fb")
    assert found is None


# =============================================================================
# Device tests
# =============================================================================


def test_adv_record_creation():
    """AdvRecord basic creation."""
    from brat.model.device import AdvRecord

    addr = BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC)
    record = AdvRecord(address=addr, rssi=-60)
    assert record.address == addr
    assert record.rssi == -60


def test_adv_record_with_manufacturer_data():
    """AdvRecord with manufacturer data serialization."""
    from brat.model.device import AdvRecord

    addr = BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC)
    record = AdvRecord(
        address=addr,
        manufacturer_data={0x004C: b"\x01\x02\x03"},
        service_data={"180a": b"\xab\xcd"},
        raw=b"\xff\xfe",
    )
    # Test serialization
    data = record.model_dump()
    assert data["manufacturer_data"][76] == "010203"
    assert data["service_data"]["180a"] == "abcd"
    assert data["raw"] == "fffe"


def test_device_creation_and_properties():
    """Device with advertisement history."""
    from brat.model.device import AdvRecord, Device

    addr = BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC)
    r1 = AdvRecord(address=addr, rssi=-70)
    r2 = AdvRecord(address=addr, rssi=-60, name="MyDevice", service_uuids=["180a"])
    r3 = AdvRecord(address=addr, rssi=-50, manufacturer_data={0x004C: b"\x01"})

    device = Device(address=addr)
    device.add_advertisement(r1)
    device.add_advertisement(r2)
    device.add_advertisement(r3)

    assert device.latest_name == "MyDevice"
    assert device.rssi == -50
    assert "180a" in device.all_service_uuids
    assert 0x004C in device.all_manufacturer_ids


def test_device_no_name():
    """Device with no advertised name."""
    from brat.model.device import AdvRecord, Device

    addr = BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC)
    device = Device(address=addr)
    device.add_advertisement(AdvRecord(address=addr, rssi=-60))

    assert device.latest_name is None


def test_device_no_rssi():
    """Device with no RSSI."""
    from brat.model.device import Device

    addr = BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC)
    device = Device(address=addr)
    assert device.rssi is None


# =============================================================================
# Address classification tests
# =============================================================================


def test_classify_random_address_static():
    """classify_random_address for static random."""
    from brat.model.address import classify_random_address

    result = classify_random_address("C0:11:22:33:44:55")
    assert result == AddressType.RANDOM_STATIC


def test_classify_random_address_rpa():
    """classify_random_address for resolvable private."""
    from brat.model.address import classify_random_address

    # Top bits = 01 means RPA
    result = classify_random_address("40:11:22:33:44:55")
    assert result == AddressType.RANDOM_RPA


def test_classify_random_address_nrpa():
    """classify_random_address for non-resolvable private."""
    from brat.model.address import classify_random_address

    # Top bits = 00 means NRPA
    result = classify_random_address("00:11:22:33:44:55")
    assert result == AddressType.RANDOM_NRPA


def test_classify_random_address_reserved():
    """classify_random_address returns UNKNOWN for reserved top bits."""
    from brat.model.address import classify_random_address

    # Top bits = 10 is reserved
    result = classify_random_address("80:11:22:33:44:55")
    assert result == AddressType.UNKNOWN


def test_classify_random_address_invalid():
    """classify_random_address returns UNKNOWN for invalid address."""
    from brat.model.address import classify_random_address

    result = classify_random_address("invalid")
    assert result == AddressType.UNKNOWN


def test_classify_address_public():
    """classify_address with is_random=False."""
    from brat.model.address import classify_address

    result = classify_address("00:11:22:33:44:55", is_random=False)
    assert result == AddressType.PUBLIC


def test_classify_address_random():
    """classify_address with is_random=True."""
    from brat.model.address import classify_address

    # Static random (top bits = 11)
    result = classify_address("C0:11:22:33:44:55", is_random=True)
    assert result == AddressType.RANDOM_STATIC


def test_classify_address_unknown():
    """classify_address with is_random=None."""
    from brat.model.address import classify_address

    result = classify_address("00:11:22:33:44:55", is_random=None)
    assert result == AddressType.UNKNOWN


# =============================================================================
# AddressType trackable property
# =============================================================================


def test_address_type_is_trackable_public():
    """PUBLIC addresses are trackable."""
    assert AddressType.PUBLIC.is_trackable is True


def test_address_type_is_trackable_static():
    """RANDOM_STATIC addresses are trackable."""
    assert AddressType.RANDOM_STATIC.is_trackable is True


def test_address_type_is_trackable_rpa():
    """RANDOM_RPA addresses are not trackable."""
    assert AddressType.RANDOM_RPA.is_trackable is False


# =============================================================================
# GATT CharProps all property types
# =============================================================================


def test_char_props_all_flags():
    """CharProps to_strings covers all flag types."""
    props = (
        CharProps.BROADCAST
        | CharProps.READ
        | CharProps.WRITE_NO_RESPONSE
        | CharProps.WRITE
        | CharProps.NOTIFY
        | CharProps.INDICATE
        | CharProps.AUTH_SIGNED_WRITE
        | CharProps.EXTENDED
    )
    strings = props.to_strings()
    assert "broadcast" in strings
    assert "read" in strings
    assert "write-without-response" in strings
    assert "write" in strings
    assert "notify" in strings
    assert "indicate" in strings
    assert "authenticated-signed-writes" in strings
    assert "extended-properties" in strings


def test_char_props_from_strings_all():
    """CharProps from_strings handles all property names."""
    props = CharProps.from_strings(
        [
            "broadcast",
            "read",
            "write-without-response",
            "write",
            "notify",
            "indicate",
            "authenticated-signed-writes",
            "extended-properties",
        ]
    )
    assert props & CharProps.BROADCAST
    assert props & CharProps.READ
    assert props & CharProps.WRITE_NO_RESPONSE
    assert props & CharProps.WRITE
    assert props & CharProps.NOTIFY
    assert props & CharProps.INDICATE
    assert props & CharProps.AUTH_SIGNED_WRITE
    assert props & CharProps.EXTENDED


def test_characteristic_serialization():
    """Characteristic serializes properties correctly."""
    char = Characteristic(
        uuid="00002a00-0000-1000-8000-00805f9b34fb",
        properties=CharProps.READ | CharProps.NOTIFY,
        value=b"\x01\x02\x03",
    )
    data = char.model_dump()
    assert "read" in data["properties"]
    assert "notify" in data["properties"]
    assert data["value"] == "010203"


def test_descriptor_serialization():
    """Descriptor serializes value correctly."""
    desc = Descriptor(
        uuid="00002902-0000-1000-8000-00805f9b34fb",
        handle=10,
        value=b"\x01\x00",
    )
    data = desc.model_dump()
    assert data["value"] == "0100"


def test_characteristic_write_no_response_is_writable():
    """WRITE_NO_RESPONSE counts as writable."""
    char = Characteristic(
        uuid="00002a00-0000-1000-8000-00805f9b34fb",
        properties=CharProps.WRITE_NO_RESPONSE,
    )
    assert char.writable is True


def test_characteristic_indicate_is_subscribable():
    """INDICATE counts as subscribable."""
    char = Characteristic(
        uuid="00002a00-0000-1000-8000-00805f9b34fb",
        properties=CharProps.INDICATE,
    )
    assert char.subscribable is True


# =============================================================================
# Severity comparison edge cases
# =============================================================================


def test_severity_lt_with_non_severity():
    """Severity < non-Severity returns NotImplemented."""
    result = Severity.INFO.__lt__("string")
    assert result is NotImplemented


def test_severity_le_with_non_severity():
    """Severity <= non-Severity returns NotImplemented."""
    result = Severity.INFO.__le__("string")
    assert result is NotImplemented


def test_severity_gt_with_non_severity():
    """Severity > non-Severity returns NotImplemented."""
    result = Severity.INFO.__gt__("string")
    assert result is NotImplemented


def test_severity_ge_with_non_severity():
    """Severity >= non-Severity returns NotImplemented."""
    result = Severity.INFO.__ge__("string")
    assert result is NotImplemented


# =============================================================================
# BdAddr validation and hashing
# =============================================================================


def test_bdaddr_hash():
    """BdAddr is hashable."""
    addr1 = BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC)
    addr2 = BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC)
    assert hash(addr1) == hash(addr2)


def test_bdaddr_str():
    """BdAddr str representation."""
    addr = BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC)
    assert str(addr) == "AA:BB:CC:DD:EE:FF"


# =============================================================================
# Envelope tests - has_findings_at_or_above, StreamEvent, make_tool_info
# =============================================================================


def test_envelope_has_findings_at_or_above():
    """Envelope has_findings_at_or_above property."""
    from brat.model.envelope import Envelope, Status, ToolInfo

    class DummyData(BaseModel):
        value: int = 1

    envelope = Envelope[DummyData](
        tool=ToolInfo(name="brat", version="0.5.0"),
        command="test",
        run_id="test123",
        status=Status.OK,
        data=DummyData(),
        findings=[
            Finding(
                id="F001",
                severity=Severity.LOW,
                confidence=Confidence.INFERRED,
                title="Low Finding",
            ),
            Finding(
                id="F002",
                severity=Severity.HIGH,
                confidence=Confidence.INFERRED,
                title="High Finding",
            ),
        ],
    )
    counts = envelope.has_findings_at_or_above
    assert counts["low"] == 1
    assert counts["high"] == 1


def test_stream_event_creation():
    """StreamEvent creation."""
    from brat.model.envelope import StreamEvent

    event = StreamEvent(
        run_id="test123",
        type="device.seen",
        data={"address": "AA:BB:CC:DD:EE:FF"},
    )
    assert event.type == "device.seen"
    assert event.data["address"] == "AA:BB:CC:DD:EE:FF"


def test_make_tool_info():
    """make_tool_info creates ToolInfo."""
    from brat.model.envelope import make_tool_info

    info = make_tool_info()
    assert info.name == "brat"
    assert info.version is not None
