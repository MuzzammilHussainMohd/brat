#!/usr/bin/env bash
# flash_hci.sh - Flash firmware to a Bluetooth HCI controller
#
# SPEC-00 §7.6: Trimmed script - no address fix, no hardcoded hci0.
# Address configuration should be done via `brat adapter setup`.
#
# Usage: flash_hci.sh <hci_index> <firmware_file>
# Example: flash_hci.sh hci0 /lib/firmware/intel/ibt-19-0-4.sfi
#
# Note: BRAT never calls sudo. If elevated privileges are needed,
# the script will tell you the exact command to run.

set -euo pipefail

usage() {
    echo "Usage: $0 <hci_index> <firmware_file>"
    echo ""
    echo "Arguments:"
    echo "  hci_index      HCI device index (e.g., hci0, hci1)"
    echo "  firmware_file  Path to firmware file"
    echo ""
    echo "Example:"
    echo "  $0 hci0 /lib/firmware/intel/ibt-19-0-4.sfi"
    exit 1
}

if [[ $# -lt 2 ]]; then
    usage
fi

HCI_INDEX="$1"
FIRMWARE="$2"

# Validate HCI index format
if [[ ! "$HCI_INDEX" =~ ^hci[0-9]+$ ]]; then
    echo "Error: Invalid HCI index: $HCI_INDEX" >&2
    echo "Expected format: hciN (e.g., hci0)" >&2
    exit 2
fi

# Check firmware file exists
if [[ ! -f "$FIRMWARE" ]]; then
    echo "Error: Firmware file not found: $FIRMWARE" >&2
    exit 2
fi

# Check if btmgmt is available
if ! command -v btmgmt &>/dev/null; then
    echo "Error: btmgmt not found. Install BlueZ:" >&2
    echo "  sudo apt install bluez" >&2
    exit 3
fi

# Check permissions
if [[ $EUID -ne 0 ]]; then
    echo "Error: This operation requires elevated privileges." >&2
    echo "Run with:" >&2
    echo "  sudo $0 $HCI_INDEX $FIRMWARE" >&2
    exit 4
fi

echo "Flashing firmware to $HCI_INDEX..."
echo "Firmware: $FIRMWARE"

# Power off the controller first
echo "Powering off $HCI_INDEX..."
btmgmt --index "$HCI_INDEX" power off || true

# The actual flash mechanism is controller-specific.
# For Intel controllers, use btmon + hcitool.
# For other controllers, use controller-specific tools.
#
# This is a template - implement based on your controller type.
echo ""
echo "Note: Firmware flashing is controller-specific."
echo "For Intel: use btmon to capture the firmware load sequence"
echo "For Nordic: use nrfutil or west flash"
echo "For other: consult vendor documentation"
echo ""

# Power back on
echo "Powering on $HCI_INDEX..."
btmgmt --index "$HCI_INDEX" power on

echo "Done. Use 'brat adapter setup $HCI_INDEX' to configure the address."
