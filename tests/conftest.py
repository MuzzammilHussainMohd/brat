"""Shared pytest fixtures and configuration."""

import pytest


def pytest_configure(config: pytest.Config) -> None:
    """Register custom markers."""
    config.addinivalue_line("markers", "hardware: requires real Bluetooth hardware")
    config.addinivalue_line("markers", "vhci: requires VHCI kernel module and root")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip hardware and vhci tests by default unless explicitly requested."""
    run_hardware = config.getoption("-m", default="") and "hardware" in config.getoption("-m", "")
    run_vhci = config.getoption("-m", default="") and "vhci" in config.getoption("-m", "")

    skip_hardware = pytest.mark.skip(reason="needs --m hardware to run")
    skip_vhci = pytest.mark.skip(reason="needs -m vhci to run")

    for item in items:
        if "hardware" in item.keywords and not run_hardware:
            item.add_marker(skip_hardware)
        if "vhci" in item.keywords and not run_vhci:
            item.add_marker(skip_vhci)
