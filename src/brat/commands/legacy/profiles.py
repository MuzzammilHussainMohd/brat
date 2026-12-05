"""Legacy profiles command wrappers."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ...core.safety import ActionLevel
from ..base import CommandOutcome, EmptyRequest, register_command

if TYPE_CHECKING:
    from ...core.context import RunContext


class ProfilesListResult(BaseModel):
    """Result of profiles.list command."""

    profiles: list[dict[str, Any]]
    count: int


class ProfilesListCommand:
    """List discoverable profiles."""

    name = "profiles.list"
    summary = "List discoverable profiles"
    level = ActionLevel.OBSERVE
    request_model = EmptyRequest
    result_model = ProfilesListResult

    async def run(self, req: EmptyRequest, ctx: RunContext) -> CommandOutcome[ProfilesListResult]:
        """Execute profiles list."""
        from argparse import Namespace

        from ...core.console import Console
        from ..profiles import execute

        args = Namespace(
            profile_action="list",
            output="json",
            adapter=None,
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=ProfilesListResult(
                profiles=report.data.get("profiles", []),
                count=len(report.data.get("profiles", [])),
            ),
            status="ok",
        )


class ProfilesShowRequest(BaseModel):
    """Request for profiles.show command."""

    name: str


class ProfilesShowResult(BaseModel):
    """Result of profiles.show command."""

    profile: dict[str, Any]


class ProfilesShowCommand:
    """Print one profile in full."""

    name = "profiles.show"
    summary = "Print one profile in full"
    level = ActionLevel.OBSERVE
    request_model = ProfilesShowRequest
    result_model = ProfilesShowResult

    async def run(
        self, req: ProfilesShowRequest, ctx: RunContext
    ) -> CommandOutcome[ProfilesShowResult]:
        """Execute profiles show."""
        from argparse import Namespace

        from ...core.console import Console
        from ..profiles import execute

        args = Namespace(
            profile_action="show",
            name=req.name,
            output="json",
            adapter=None,
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=ProfilesShowResult(
                profile=report.data.get("profile", {}),
            ),
            status="ok",
        )


class ProfilesValidateRequest(BaseModel):
    """Request for profiles.validate command."""

    name: str | None = None


class ProfilesValidateResult(BaseModel):
    """Result of profiles.validate command."""

    valid: list[str]
    invalid: list[dict[str, Any]]


class ProfilesValidateCommand:
    """Check profiles are well formed."""

    name = "profiles.validate"
    summary = "Check profiles are well formed"
    level = ActionLevel.OBSERVE
    request_model = ProfilesValidateRequest
    result_model = ProfilesValidateResult

    async def run(
        self, req: ProfilesValidateRequest, ctx: RunContext
    ) -> CommandOutcome[ProfilesValidateResult]:
        """Execute profiles validate."""
        from argparse import Namespace

        from ...core.console import Console
        from ..profiles import execute

        args = Namespace(
            profile_action="validate",
            name=req.name,
            output="json",
            adapter=None,
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=ProfilesValidateResult(
                valid=report.data.get("valid", []),
                invalid=report.data.get("invalid", []),
            ),
            status="ok",
        )


register_command(ProfilesListCommand())
register_command(ProfilesShowCommand())
register_command(ProfilesValidateCommand())
