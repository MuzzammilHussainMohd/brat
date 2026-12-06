"""Tests for core/consent.py safety gating.

Tests first_run_gate, show_banner, and require_confirm.
Target: ≥85% coverage.
"""

from __future__ import annotations

import os
from pathlib import Path
from unittest import mock

from brat.core.consent import (
    BANNER,
    LEGAL,
    _marker_path,
    first_run_gate,
    require_confirm,
    show_banner,
)


class FakeConsole:
    """Fake console that records output."""

    def __init__(self):
        self.output: list[str] = []
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def write(self, text: str = "") -> None:
        self.output.append(text)

    def error(self, text: str) -> None:
        self.errors.append(text)

    def warn(self, text: str) -> None:
        self.warnings.append(text)

    def rule(self, title: str = "") -> None:
        self.output.append(f"--- {title} ---")

    def bullet(self, text: str, indent: int = 0) -> None:
        self.output.append(f"{' ' * indent}• {text}")

    def cyan(self, text: str) -> str:
        return f"[cyan]{text}[/cyan]"

    def bold(self, text: str) -> str:
        return f"[bold]{text}[/bold]"

    def dim(self, text: str) -> str:
        return f"[dim]{text}[/dim]"


class TestMarkerPath:
    """Tests for _marker_path."""

    def test_uses_xdg_config_home(self) -> None:
        """Uses XDG_CONFIG_HOME when set."""
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/custom/config"}):
            path = _marker_path()
            assert str(path) == "/custom/config/brat/acknowledged"

    def test_falls_back_to_home(self) -> None:
        """Falls back to ~/.config when XDG not set."""
        env = dict(os.environ)
        env.pop("XDG_CONFIG_HOME", None)

        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch("pathlib.Path.home", return_value=Path("/home/testuser")),
        ):
            path = _marker_path()
            assert str(path) == "/home/testuser/.config/brat/acknowledged"


class TestShowBanner:
    """Tests for show_banner."""

    def test_writes_banner(self) -> None:
        """show_banner writes the BRAT banner."""
        console = FakeConsole()
        show_banner(console)

        output_text = "\n".join(console.output)
        # Banner contains ASCII art and "BLE Recon and Attack Toolkit"
        assert "BLE" in output_text or "ble" in output_text.lower()
        assert "toolkit" in output_text.lower()


class TestFirstRunGate:
    """Tests for first_run_gate."""

    def test_already_acknowledged(self, tmp_path: Path) -> None:
        """Returns True when marker file exists."""
        marker = tmp_path / "brat" / "acknowledged"
        marker.parent.mkdir(parents=True)
        marker.write_text("acknowledged\n")

        console = FakeConsole()

        with mock.patch("brat.core.consent._marker_path", return_value=marker):
            result = first_run_gate(console)

        assert result is True
        assert len(console.output) == 0  # No output when already acknowledged

    def test_assume_yes_bypasses_prompt(self, tmp_path: Path) -> None:
        """--yes flag bypasses interactive prompt."""
        marker = tmp_path / "brat" / "acknowledged"

        console = FakeConsole()

        with mock.patch("brat.core.consent._marker_path", return_value=marker):
            result = first_run_gate(console, assume_yes=True)

        assert result is True
        assert any("--yes" in w for w in console.warnings)
        assert marker.exists()

    def test_non_tty_requires_yes(self, tmp_path: Path) -> None:
        """Non-TTY without --yes fails."""
        marker = tmp_path / "brat" / "acknowledged"

        console = FakeConsole()

        with (
            mock.patch("brat.core.consent._marker_path", return_value=marker),
            mock.patch("sys.stdin.isatty", return_value=False),
        ):
            result = first_run_gate(console)

        assert result is False
        assert any("--yes" in e for e in console.errors)

    def test_user_agrees(self, tmp_path: Path) -> None:
        """User typing 'i agree' succeeds."""
        marker = tmp_path / "brat" / "acknowledged"

        console = FakeConsole()

        with (
            mock.patch("brat.core.consent._marker_path", return_value=marker),
            mock.patch("sys.stdin.isatty", return_value=True),
            mock.patch("builtins.input", return_value="i agree"),
        ):
            result = first_run_gate(console)

        assert result is True
        assert marker.exists()

    def test_user_disagrees(self, tmp_path: Path) -> None:
        """User typing something else fails."""
        marker = tmp_path / "brat" / "acknowledged"

        console = FakeConsole()

        with (
            mock.patch("brat.core.consent._marker_path", return_value=marker),
            mock.patch("sys.stdin.isatty", return_value=True),
            mock.patch("builtins.input", return_value="no"),
        ):
            result = first_run_gate(console)

        assert result is False
        assert not marker.exists()
        assert any("not acknowledged" in e.lower() for e in console.errors)

    def test_eof_error(self, tmp_path: Path) -> None:
        """EOFError during input returns False."""
        marker = tmp_path / "brat" / "acknowledged"

        console = FakeConsole()

        with (
            mock.patch("brat.core.consent._marker_path", return_value=marker),
            mock.patch("sys.stdin.isatty", return_value=True),
            mock.patch("builtins.input", side_effect=EOFError),
        ):
            result = first_run_gate(console)

        assert result is False

    def test_keyboard_interrupt(self, tmp_path: Path) -> None:
        """KeyboardInterrupt during input returns False."""
        marker = tmp_path / "brat" / "acknowledged"

        console = FakeConsole()

        with (
            mock.patch("brat.core.consent._marker_path", return_value=marker),
            mock.patch("sys.stdin.isatty", return_value=True),
            mock.patch("builtins.input", side_effect=KeyboardInterrupt),
        ):
            result = first_run_gate(console)

        assert result is False

    def test_read_only_home(self, tmp_path: Path) -> None:
        """Read-only home doesn't block first run."""
        marker = tmp_path / "brat" / "acknowledged"

        console = FakeConsole()

        with (
            mock.patch("brat.core.consent._marker_path", return_value=marker),
            mock.patch("sys.stdin.isatty", return_value=True),
            mock.patch("builtins.input", return_value="i agree"),
            mock.patch.object(Path, "mkdir", side_effect=OSError("read-only")),
        ):
            # Should still return True even if marker can't be written
            result = first_run_gate(console)

        assert result is True

    def test_shows_legal_text(self, tmp_path: Path) -> None:
        """Shows the legal/terms text."""
        marker = tmp_path / "brat" / "acknowledged"

        console = FakeConsole()

        with (
            mock.patch("brat.core.consent._marker_path", return_value=marker),
            mock.patch("sys.stdin.isatty", return_value=True),
            mock.patch("builtins.input", return_value="i agree"),
        ):
            first_run_gate(console)

        output_text = "\n".join(console.output)
        # Check some key phrases from LEGAL are present
        assert "transmit" in output_text.lower() or "impersonate" in output_text.lower()


class TestRequireConfirm:
    """Tests for require_confirm."""

    def test_already_confirmed(self) -> None:
        """Returns True when already confirmed."""
        console = FakeConsole()

        result = require_confirm(
            console=console,
            confirmed=True,
            action="test",
            detail="test action",
            consequences=["something"],
        )

        assert result is True
        assert len(console.output) == 0  # No output when confirmed

    def test_not_confirmed_prints_plan(self) -> None:
        """Prints what would happen when not confirmed."""
        console = FakeConsole()

        result = require_confirm(
            console=console,
            confirmed=False,
            action="impersonate",
            detail="impersonate device AA:BB:CC:DD:EE:FF",
            consequences=[
                "Transmit on the radio",
                "Appear as that device",
            ],
        )

        assert result is False

        output_text = "\n".join(console.output)
        # Should describe the action
        assert "impersonate" in output_text.lower()
        assert "AA:BB:CC:DD:EE:FF" in output_text

        # Should list consequences
        assert "transmit" in output_text.lower()

        # Should show how to confirm
        assert "--confirm" in output_text

    def test_error_message_includes_action(self) -> None:
        """Error message includes the action name."""
        console = FakeConsole()

        require_confirm(
            console=console,
            confirmed=False,
            action="inject",
            detail="inject into connection",
            consequences=["Modify traffic"],
        )

        assert any("inject" in e.lower() for e in console.errors)
        assert any("--confirm" in e for e in console.errors)


class TestBannerContent:
    """Tests for BANNER and LEGAL constants."""

    def test_banner_has_ble(self) -> None:
        """BANNER contains 'BLE'."""
        assert "BLE" in BANNER or "ble" in BANNER.lower()

    def test_banner_has_toolkit(self) -> None:
        """BANNER mentions Toolkit."""
        assert "toolkit" in BANNER.lower()

    def test_legal_mentions_impersonate(self) -> None:
        """LEGAL mentions impersonate command."""
        assert "impersonate" in LEGAL.lower()

    def test_legal_mentions_inject(self) -> None:
        """LEGAL mentions inject command."""
        assert "inject" in LEGAL.lower()

    def test_legal_mentions_authorisation(self) -> None:
        """LEGAL mentions authorization/authorisation."""
        assert "authori" in LEGAL.lower()

    def test_legal_mentions_scope(self) -> None:
        """LEGAL mentions scope of testing."""
        assert "scope" in LEGAL.lower()
