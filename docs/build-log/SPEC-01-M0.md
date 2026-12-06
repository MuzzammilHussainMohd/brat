# SPEC-01 M0: Hardware Test Fixtures

## What this milestone added

M0 builds reusable test fixtures for BRAT's hardware layer—fake sysfs, fake btmgmt, fake BlueZ D-Bus—so adapter discovery, doctor checks, and consent gates can be tested without real Bluetooth hardware. These fixtures replace scattered mocks with composable builders that any test can use. Coverage on the target modules now exceeds 85%: `hw/adapters.py` at 97%, `hw/doctor.py` at 96%, and `core/consent.py` at 100%. Along the way, two bugs were fixed: `hw/doctor.py` referenced a nonexistent `adapter.name` field (now `chipset_guess`), and `__version__` access on bleak/bumble now uses `getattr` with a fallback.

## How the pieces connect

```
Test setup:
  SysfsBuilder(tmp_path)
    .add_usb_adapter(index="hci0", vid="0bda", pid="8771", serial="BRAT001")
    .build()
    → creates tmp_path/sys/class/bluetooth/hci0/{address, device → USB info}

  FakeBtmgmt()
    .set_info(index="hci0", addr="AA:BB:CC:DD:EE:FF", powered=True)
    → mock.patch("subprocess.run", side_effect=fake)

  FakeBluezDbus()
    .add_working_adapter()
    → mock async _bluez_adapters() to return configured adapters

Test → fixture → module under test → assertions

Fixture location:
  tests/fixtures/hw/{sysfs.py, btmgmt.py, dbus.py}
```

## Key code to read

1. **tests/fixtures/hw/sysfs.py:35-75** - `SysfsBuilder` class that creates fake `/sys/class/bluetooth` trees with configurable adapters, USB info, and symlinks. Chained builder pattern makes test setup readable.

2. **tests/fixtures/hw/btmgmt.py:60-100** - `FakeBtmgmt` class that records subprocess calls and returns configured responses. `set_info()` configures what `btmgmt info` returns, `set_permission_denied()` simulates EPERM.

3. **tests/fixtures/hw/dbus.py:70-130** - `FakeBluezDbus` class that builds mock D-Bus ObjectManager results. `add_zephyr_adapter()` creates the problematic nRF52840 state for peripheral-mode tests.

4. **tests/unit/test_hw_adapters_coverage.py:85-130** - Tests for `_stable_id_for_hci` using the sysfs builder to exercise USB-with-serial, USB-without-serial, and fallback paths.

5. **tests/unit/test_consent.py:95-170** - Tests for `first_run_gate` covering marker file exists, `--yes` bypass, non-TTY rejection, user agreement, and read-only home edge case.

6. **src/brat/hw/doctor.py:296-307** - Fixed bleak/bumble version detection to use `getattr(bleak, "__version__", "installed")` instead of direct attribute access that crashes when the attribute is missing.

## Try it yourself

```bash
# Run the new coverage tests
uv run pytest tests/unit/test_hw_adapters_coverage.py -v

# Check coverage on target modules
uv run pytest -q --cov=brat.hw.adapters --cov=brat.hw.doctor --cov=brat.core.consent --cov-report=term-missing

# Output should show:
#   brat.core.consent: 100%
#   brat.hw.adapters: 97%
#   brat.hw.doctor: 96%

# See the fixtures in action - create a fake sysfs tree
uv run python -c "
from pathlib import Path
import tempfile
from tests.fixtures.hw.sysfs import SysfsBuilder
with tempfile.TemporaryDirectory() as d:
    bt = SysfsBuilder(Path(d)).add_usb_adapter(vid='0bda', pid='8771', serial='BRAT001').build()
    print(f'Created: {bt}')
    print(f'Address: {(bt / \"hci0\" / \"address\").read_text().strip()}')
"
```

## New concepts

- **SysfsBuilder** - Builder pattern for constructing fake `/sys/class/bluetooth` directory trees. Each `add_*` method returns `self` so calls can be chained. The `build()` method creates the actual directories and files in `tmp_path`.

- **FakeBtmgmt** - A callable class that acts as a `subprocess.run` replacement. It records every call for assertions and returns pre-configured `MagicMock` results based on argument patterns.

- **Fixture fixtures** - Pytest fixtures that return other fixtures (builders). `sysfs_fixture` returns a `SysfsBuilder` instance; tests call `.add_adapter()` to configure their scenario.

- **Coverage gating** - M0's acceptance criterion requires specific coverage percentages per module. The `--cov=module.path` pytest flag isolates measurement to target modules only.

## Decisions you made

1. **Fixtures in tests/fixtures/hw/ not tests/fakes/** - The existing `tests/fakes/dbus.py` is for bless's D-Bus layer. These new fixtures are for the hw module's adapter discovery layer. Separate directories keep concerns clear.

2. **Fixed hw/doctor.py bugs** - The `adapter.name` reference was clearly wrong (AdapterInfo has no such field). Used `chipset_guess` as the meaningful fallback. The `__version__` AttributeError needed a defensive `getattr`.

3. **Builder pattern for sysfs** - Direct Path manipulation would work but scatter the structure knowledge across tests. A builder with named methods like `add_zephyr_adapter()` documents the scenario being tested.

4. **FakeBluezDbus returns dicts not models** - The `commands/doctor.py` code works with dicts from D-Bus, not `AdapterInfo` models. The fixture matches what the code actually consumes.

## What's fragile

1. **Sysfs structure assumptions** - The fixtures assume a specific layout for USB device info (idVendor, idProduct, serial under the symlink target). If kernel sysfs layout changes, fixtures need updating.

2. **D-Bus interface names** - `FakeBluezDbus` builds specific interface names like `org.bluez.LEAdvertisingManager1`. BlueZ deprecating or renaming these would require fixture updates.

3. **Mock scope** - Tests that patch `subprocess.run` globally can interfere with other code that runs subprocesses. The fixtures don't isolate patching to just btmgmt calls, so a test that accidentally triggers other subprocess use will get unexpected results.
