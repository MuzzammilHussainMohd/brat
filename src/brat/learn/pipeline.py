"""The learn loop: propose, verify, retry with counterexamples, emit.

    framing   -> verify_framing   -> (retry with failing frames)  -> accepted
    messages  -> verify_messages  -> (retry with failing frames)  -> accepted
    profile   <- emit (auto emulation rules) -> check_emulation

Each task gets at most `max_iterations` attempts. With `verify=False` (an
ablation) the first answer is accepted unchecked, so the effect of
verification can be measured. Without traffic nothing can be verified, and the
result says so rather than claiming success.

With the file-exchange backend a run stops at the first unanswered prompt and
reports it as pending; running again after the answer is written resumes from
there, because every earlier answer is replayed from the exchange directory.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..core.profile import Profile
from .emit import build_profile, check_emulation
from .hypothesis import (
    FRAMING_SCHEMA,
    MESSAGES_SCHEMA,
    SYSTEM,
    Evidence,
    framing_prompt,
    framing_to_config,
    messages_prompt,
    messages_to_blocks,
)
from .llm import LLMClient, LLMError
from .llm.file_exchange import LLMPending
from .verify import Verdict, verify_framing, verify_messages


@dataclass
class Attempt:
    task: str
    iteration: int
    verdict: dict
    answer: dict


@dataclass
class LearnResult:
    status: str  # done | pending | failed
    profile: dict | None = None
    attempts: list[Attempt] = field(default_factory=list)
    emulation: dict | None = None
    notes: list[str] = field(default_factory=list)
    pending: str | None = None

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "pending": self.pending,
            "notes": self.notes,
            "emulation": self.emulation,
            "attempts": [
                {"task": a.task, "iteration": a.iteration, "verdict": a.verdict}
                for a in self.attempts
            ],
        }


def _loop(
    task,
    client,
    run_index,
    max_iterations,
    verify,
    build_prompt,
    convert,
    check,
    schema,
    attempts,
    result,
):
    feedback = ""
    for iteration in range(1, max_iterations + 1):
        answer = client.complete(
            task, SYSTEM, build_prompt(feedback), schema, schema_name=task, run_index=run_index
        ).data
        converted = convert(answer)
        verdict: Verdict = (
            check(converted)
            if verify
            else Verdict(None, notes=["verification disabled (ablation)"])
        )
        attempts.append(Attempt(task, iteration, verdict.to_dict(), answer))
        if not verify or verdict.passed in (True, None):
            if verdict.passed is None and verify:
                result.notes.append(f"{task}: accepted unverified ({'; '.join(verdict.notes)})")
            return converted, verdict
        feedback = verdict.feedback()
    result.notes.append(
        f"{task}: still failing after {max_iterations} attempts; using the last answer"
    )
    return converted, verdict


def learn(
    evidence: Evidence,
    client: LLMClient,
    slug: str,
    base_profile: Profile | None = None,
    max_iterations: int = 3,
    verify: bool = True,
    run_index: int = 0,
) -> LearnResult:
    result = LearnResult(status="failed")
    attempts = result.attempts
    trace = evidence.trace
    try:
        framing, framing_verdict = _loop(
            "framing",
            client,
            run_index,
            max_iterations,
            verify,
            lambda fb: framing_prompt(evidence, feedback=fb),
            lambda answer: framing_to_config(answer, name=slug),
            lambda cfg: verify_framing(cfg, trace),
            FRAMING_SCHEMA,
            attempts,
            result,
        )
        if verify and framing_verdict.passed is False:
            result.notes.append("framing never verified; message inference skipped")
            return result

        def check_messages(blocks):
            messages, state_machine = blocks
            protocol = dict(framing, messages=messages)
            if state_machine:
                protocol["state_machine"] = state_machine
            return verify_messages(protocol, trace)

        (messages, state_machine), message_verdict = _loop(
            "messages",
            client,
            run_index,
            max_iterations,
            verify,
            lambda fb: messages_prompt(evidence, framing, feedback=fb),
            messages_to_blocks,
            check_messages,
            MESSAGES_SCHEMA,
            attempts,
            result,
        )
    except LLMPending as pending:
        result.status = "pending"
        result.pending = str(pending.prompt_path)
        return result
    except LLMError as exc:
        result.notes.append(f"model call failed: {exc}")
        return result

    verified = message_verdict.verified_fields if verify else set()
    gatt = [s.to_dict() for s in base_profile.services] if base_profile else None
    try:
        doc, notes = build_profile(
            slug,
            framing,
            messages,
            state_machine,
            trace,
            verified,
            gatt,
            provenance={
                "model": client.config.model,
                "provider": client.config.provider,
                "verified": bool(verify),
                "run_index": run_index,
            },
        )
    except (ValueError, StopIteration) as exc:
        result.notes.append(f"could not assemble a profile from the accepted answers: {exc}")
        return result
    if base_profile:
        base = base_profile.to_dict()
        for key in ("match", "advertising", "security"):
            if key in base:
                doc[key] = base[key]
    result.notes.extend(notes)
    result.profile = doc
    result.emulation = check_emulation(doc["protocol"], trace) if trace else None
    result.status = "done" if (not verify or message_verdict.passed is not False) else "failed"
    return result


def write_profile(doc: dict, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "# Learned by `brat learn run`. Every field carries provenance: method, cited\n"
        "# evidence, model confidence, and whether offline verification passed.\n"
    )
    p.write_text(header + yaml.safe_dump(doc, sort_keys=False, width=100, allow_unicode=True))
    return p
