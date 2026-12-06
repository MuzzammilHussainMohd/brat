"""Hardware test fixtures.

Reusable fixtures for testing adapter discovery, doctor checks, and btmgmt
without real hardware.

Fixtures:
- SysfsBuilder: Creates fake /sys/class/bluetooth directory structures
- FakeBtmgmt: Mocks btmgmt subprocess calls (narrow scope: brat.hw.mgmt only)
- FakeBluezDbus: Mocks D-Bus adapter discovery
"""

from .btmgmt import FakeBtmgmt, btmgmt_fixture, btmgmt_info_output, patch_btmgmt
from .dbus import FakeBluezDbus, fake_dbus_fixture
from .sysfs import SysfsBuilder, sysfs_fixture

__all__ = [
    "SysfsBuilder",
    "sysfs_fixture",
    "FakeBtmgmt",
    "btmgmt_fixture",
    "btmgmt_info_output",
    "patch_btmgmt",
    "FakeBluezDbus",
    "fake_dbus_fixture",
]
