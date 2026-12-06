"""Fake btmgmt runner for testing management commands.

Mocks subprocess calls to btmgmt for testing without real Bluetooth hardware.
"""

from __future__ import annotations

from dataclasses import dataclass
from unittest import mock

import pytest


@dataclass
class BtmgmtResponse:
    """Response for a btmgmt command."""

    returncode: int = 0
    stdout: str = ""
    stderr: str = ""


def btmgmt_info_output(
    index: str = "hci0",
    addr: str = "00:11:22:33:44:55",
    version: int = 10,
    manufacturer: int = 2,
    name: str = "test-adapter",
    powered: bool = True,
    supported: list[str] | None = None,
    current: list[str] | None = None,
) -> str:
    """Generate btmgmt info output."""
    if supported is None:
        supported = [
            "powered",
            "connectable",
            "fast-connectable",
            "discoverable",
            "bondable",
            "link-security",
            "ssp",
            "br/edr",
            "hs",
            "le",
            "advertising",
            "secure-conn",
            "debug-keys",
            "privacy",
            "static-addr",
        ]
    if current is None:
        current = ["powered", "bondable", "ssp", "br/edr", "le", "secure-conn"] if powered else []

    return f"""{index}:   Primary controller
        addr {addr} version {version} manufacturer {manufacturer}
        supported settings: {" ".join(supported)}
        current settings: {" ".join(current)}
        name {name}
        short name {name[:8] if len(name) > 8 else name}
"""


class FakeBtmgmt:
    """Fake btmgmt subprocess runner.

    Records calls and returns configured responses.
    """

    def __init__(self):
        self.calls: list[tuple[list[str], dict]] = []
        self.responses: dict[tuple[str, ...], BtmgmtResponse] = {}
        self._default_response = BtmgmtResponse(
            returncode=1,
            stdout="",
            stderr="Unknown command",
        )

    def set_response(self, args: tuple[str, ...], response: BtmgmtResponse) -> None:
        """Set response for specific arguments."""
        self.responses[args] = response

    def set_info(
        self,
        index: str = "hci0",
        addr: str = "00:11:22:33:44:55",
        powered: bool = True,
        **kwargs,
    ) -> None:
        """Configure info response for an adapter."""
        output = btmgmt_info_output(index=index, addr=addr, powered=powered, **kwargs)
        self.set_response(("info",), BtmgmtResponse(stdout=output))
        self.set_response(("--index", index, "info"), BtmgmtResponse(stdout=output))

    def set_power_success(self, index: str = "hci0") -> None:
        """Configure successful power on/off."""
        for state in ("on", "off"):
            self.set_response(
                ("--index", index, "power", state),
                BtmgmtResponse(stdout=f"{index}: Set Powered: {state}\n"),
            )

    def set_static_addr_success(self, index: str = "hci0") -> None:
        """Configure successful static-addr."""
        # Match any static-addr command
        self._static_addr_index = index

    def set_permission_denied(self) -> None:
        """Configure permission denied error."""
        self._default_response = BtmgmtResponse(
            returncode=1,
            stdout="",
            stderr="Permission denied",
        )

    def set_socket_error(self) -> None:
        """Configure socket error (bluetoothd down)."""
        self._default_response = BtmgmtResponse(
            returncode=1,
            stdout="",
            stderr="Failed to open management socket",
        )

    def set_rfkill_blocked(self) -> None:
        """Configure rfkill blocked error."""
        self._default_response = BtmgmtResponse(
            returncode=1,
            stdout="",
            stderr="Blocked through rfkill",
        )

    def __call__(self, cmd: list[str], **kwargs) -> mock.MagicMock:
        """Mock subprocess.run behavior."""
        self.calls.append((cmd, kwargs))

        # Extract args (skip btmgmt binary path)
        args = tuple(cmd[1:]) if cmd and cmd[0].endswith("btmgmt") else tuple(cmd)

        # Check for static-addr match
        if hasattr(self, "_static_addr_index") and "static-addr" in args:
            result = mock.MagicMock()
            result.returncode = 0
            result.stdout = "Set static address: success\n"
            result.stderr = ""
            return result

        # Look up response
        response = self.responses.get(args, self._default_response)

        result = mock.MagicMock()
        result.returncode = response.returncode
        result.stdout = response.stdout
        result.stderr = response.stderr
        return result

    def get_calls(self, containing: str = "") -> list[list[str]]:
        """Get all calls containing a substring."""
        return [cmd for cmd, _ in self.calls if containing in " ".join(cmd)]


class _CombinedPatcher:
    """Combines multiple patchers into one context manager."""

    def __init__(self, *patchers):
        self.patchers = patchers
        self._mocks = []

    def __enter__(self):
        self._mocks = [p.__enter__() for p in self.patchers]
        return self._mocks

    def __exit__(self, *args):
        for p in reversed(self.patchers):
            p.__exit__(*args)


def patch_btmgmt(fake: FakeBtmgmt | None = None) -> _CombinedPatcher:
    """Create a patcher for btmgmt that only affects brat.hw.mgmt.

    Patches brat.hw.mgmt.subprocess.run (narrow scope) instead of
    the global subprocess.run. Also patches shutil.which inside mgmt.

    Args:
        fake: FakeBtmgmt instance. If None, creates one with defaults.

    Returns:
        A context manager that enables the patches.

    Usage:
        fake = FakeBtmgmt()
        fake.set_info(index="hci0", addr="AA:BB:CC:DD:EE:FF")
        with patch_btmgmt(fake):
            result = btmgmt_info()
    """
    if fake is None:
        fake = FakeBtmgmt()
        fake.set_info(index="hci0", addr="00:11:22:33:44:55", powered=True)
        fake.set_power_success("hci0")

    # Patch inside brat.hw.mgmt module only
    run_patcher = mock.patch("brat.hw.mgmt.subprocess.run", side_effect=fake)
    which_patcher = mock.patch("brat.hw.mgmt.shutil.which", return_value="/usr/bin/btmgmt")
    return _CombinedPatcher(run_patcher, which_patcher)


@pytest.fixture
def btmgmt_fixture():
    """Pytest fixture that returns a FakeBtmgmt and patch_btmgmt helper.

    Usage:
        def test_something(btmgmt_fixture):
            fake = FakeBtmgmt()
            fake.set_info(index="hci0", addr="00:11:22:33:44:55")
            with patch_btmgmt(fake):
                # ... test code that calls btmgmt ...
    """
    return FakeBtmgmt, patch_btmgmt


@pytest.fixture
def mock_btmgmt_simple():
    """Simple fixture that patches btmgmt with a default working adapter.

    Narrows patch to brat.hw.mgmt module only.

    Usage:
        def test_something(mock_btmgmt_simple):
            with mock_btmgmt_simple:
                # btmgmt info returns a working adapter
    """
    fake = FakeBtmgmt()
    fake.set_info(index="hci0", addr="00:11:22:33:44:55", powered=True)
    fake.set_power_success("hci0")
    fake.set_static_addr_success("hci0")

    return patch_btmgmt(fake)
