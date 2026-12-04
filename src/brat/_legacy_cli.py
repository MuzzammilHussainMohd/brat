"""BRAT command line interface."""

from __future__ import annotations

import argparse
import asyncio
import sys

from . import __version__
from .core.consent import first_run_gate
from .core.console import Console
from .core.findings import Severity
from .core.profile import ProfileError
from .core.protocol import ProtocolError
from .core.report import OUTPUT_FORMATS, emit

EPILOG = """\
typical workflow:
  brat doctor                                    check the environment first
  brat scan                                      find devices, fingerprint them
  brat posture --address AA:BB:CC:DD:EE:FF       does it demand authentication?
  brat clone   --address AA:BB:CC:DD:EE:FF       write a profile from the device
  brat impersonate --profile mydevice --confirm  become it, log what connects
  brat drive --profile mydevice -a AA:.. --confirm  drive the real device instead

Recon and posture commands only read. `impersonate`, `inject`, and `drive`
transmit and require --confirm. Point them only at hardware you own or are
authorised to test.
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="brat",
        description="BRAT - BLE Recon and Attack Toolkit. "
        "Clone a device into a profile, then become it.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"brat {__version__}")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "-o",
        "--output",
        choices=OUTPUT_FORMATS,
        default="text",
        help="output format (default: text)",
    )
    common.add_argument("--adapter", help="HCI adapter to use, e.g. hci0")
    common.add_argument("--no-color", action="store_true", help="disable ANSI colour output")
    common.add_argument(
        "--yes", action="store_true", help="accept the first-run terms non-interactively"
    )
    common.add_argument(
        "--fail-at",
        choices=[s.name.lower() for s in Severity],
        default="high",
        help="exit non-zero if a finding at or above this severity is reported (default: high)",
    )

    sub = parser.add_subparsers(dest="command", metavar="<command>")

    # -- doctor -------------------------------------------------------------
    sub.add_parser(
        "doctor",
        parents=[common],
        help="check adapter, BlueZ, and peripheral-mode readiness",
        description="Verify this machine can do what you are about to ask of it.",
    )

    # -- scan ---------------------------------------------------------------
    p_scan = sub.add_parser(
        "scan",
        parents=[common],
        help="passive discovery with profile fingerprinting",
        description="Listen for advertisements and match them against known profiles.",
    )
    p_scan.add_argument("-t", "--timeout", type=float, default=8.0, help="scan duration in seconds")
    p_scan.add_argument("--name", help="only show devices whose name contains this")
    p_scan.add_argument("--address", help="only show this address")
    p_scan.add_argument("--min-rssi", type=int, help="ignore devices weaker than this")
    p_scan.add_argument("--no-profiles", action="store_true", help="skip profile fingerprinting")

    # -- enum ---------------------------------------------------------------
    p_enum = sub.add_parser(
        "enum",
        parents=[common],
        help="connect and dump the full GATT tree",
        description="Walk every service, characteristic, and descriptor on a device.",
    )
    p_enum.add_argument("-a", "--address", required=True, help="target MAC address")
    p_enum.add_argument("-t", "--timeout", type=float, default=20.0, help="connection timeout")
    p_enum.add_argument(
        "--read-values",
        action="store_true",
        help="also read every readable characteristic",
    )

    # -- posture ------------------------------------------------------------
    p_post = sub.add_parser(
        "posture",
        parents=[common],
        help="security posture check - does it demand authentication?",
        description="Connect cold and report what the device let an unauthenticated "
        "peer do. Generic: works on any device.",
    )
    p_post.add_argument("-a", "--address", required=True, help="target MAC address")
    p_post.add_argument("-t", "--timeout", type=float, default=20.0, help="connection timeout")
    p_post.add_argument(
        "-p", "--profile", help="profile to check expectations against (auto-detected if omitted)"
    )
    p_post.add_argument(
        "--probe-writes",
        action="store_true",
        help="confirm write exposure with zero-length writes "
        "(skips firmware-update characteristics, and any unrecognised vendor "
        "characteristic that looks like a control point - see --probe-unknown-writes)",
    )
    p_post.add_argument(
        "--probe-unknown-writes",
        action="store_true",
        help="also probe control-point-shaped characteristics from vendors BRAT "
        "does not recognise (write + notify/indicate, no read). Off by default: "
        "an unrecognised control point on an unfamiliar device is exactly the "
        "shape of a firmware-update endpoint, and a zero-length write to one can "
        "reboot or brick the device.",
    )
    p_post.add_argument(
        "--check-pairing",
        action="store_true",
        help="attempt Just Works pairing, then unpair, to test the association model",
    )

    # -- clone --------------------------------------------------------------
    p_clone = sub.add_parser(
        "clone",
        parents=[common],
        help="capture a device into a reusable YAML profile",
        description="Walk a device's advertising data and GATT tree and write a "
        "profile that `brat impersonate` can serve.",
    )
    p_clone.add_argument("-a", "--address", required=True, help="device to clone")
    p_clone.add_argument("-t", "--timeout", type=float, default=20.0, help="connection timeout")
    p_clone.add_argument(
        "-f", "--output-file", help="where to write the profile (default: profiles/<slug>.yaml)"
    )
    p_clone.add_argument("--slug", help="profile slug (default: derived from device name)")
    p_clone.add_argument("--name", help="human-readable device name for the profile")
    p_clone.add_argument("--vendor", help="vendor name for the profile")
    p_clone.add_argument(
        "--no-values",
        action="store_true",
        help="capture structure only, do not read characteristic values",
    )
    p_clone.add_argument(
        "--no-protocol-stub",
        action="store_true",
        help="omit the commented protocol scaffold from the generated file",
    )
    p_clone.add_argument(
        "--protocol-from",
        metavar="PROFILE|FILE",
        help="copy the protocol: block from an existing profile slug or YAML file, "
        "so the clone can answer the client instead of only logging it",
    )

    # -- impersonate --------------------------------------------------------
    p_imp = sub.add_parser(
        "impersonate",
        parents=[common],
        help="serve a profile as a rogue peripheral [transmits]",
        description="Advertise as the profiled device and log everything a "
        "connecting central sends. Requires --confirm.",
    )
    p_imp.add_argument("-p", "--profile", required=True, help="profile to serve")
    p_imp.add_argument("--name", help="override the advertised name")
    p_imp.add_argument("--duration", type=float, help="stop automatically after this many seconds")
    p_imp.add_argument(
        "--payload",
        action="append",
        metavar="NAME=FILE",
        help="load a binary blob referenceable as {blob.NAME} (repeatable)",
    )
    p_imp.add_argument("--session-log", help="write the full session log to this JSON file")
    p_imp.add_argument(
        "--confirm", action="store_true", help="required: acknowledge that this transmits"
    )

    # -- inject -------------------------------------------------------------
    p_inj = sub.add_parser(
        "inject",
        parents=[common],
        help="serve a profile and feed the client fabricated data [transmits]",
        description="Run the rogue peripheral with an extra rule that replies to a "
        "chosen command with attacker-controlled content. Requires --confirm.",
    )
    p_inj.add_argument("-p", "--profile", required=True, help="profile to serve")
    p_inj.add_argument("--name", help="override the advertised name")
    p_inj.add_argument(
        "--on-cmd", help="trigger: respond when the client sends this command, e.g. 0x93"
    )
    p_inj.add_argument(
        "--push",
        action="store_true",
        help="trigger on any decoded frame rather than a specific command",
    )
    p_inj.add_argument(
        "--inject",
        metavar="TEMPLATE",
        help="payload template to send, e.g. '02{ts:u32be}{rand:64}' or '{blob.data}'",
    )
    p_inj.add_argument(
        "--inject-raw",
        metavar="TEMPLATE",
        help="send these bytes verbatim, bypassing frame construction",
    )
    p_inj.add_argument(
        "--as-cmd", help="command byte for the injected frame (default: the trigger command)"
    )
    p_inj.add_argument("--direction", help="value for the frame's direction field, if it has one")
    p_inj.add_argument("--delay", type=float, default=0.2, help="delay before injecting")
    p_inj.add_argument("--repeat", type=int, default=1, help="send the payload this many times")
    p_inj.add_argument("--interval", type=float, default=1.0, help="delay between repeats")
    p_inj.add_argument("--duration", type=float, help="stop automatically after this many seconds")
    p_inj.add_argument(
        "--payload",
        action="append",
        metavar="NAME=FILE",
        help="load a binary blob referenceable as {blob.NAME} (repeatable)",
    )
    p_inj.add_argument("--session-log", help="write the full session log to this JSON file")
    p_inj.add_argument(
        "--confirm", action="store_true", help="required: acknowledge that this transmits"
    )

    # -- drive --------------------------------------------------------------
    p_drv = sub.add_parser(
        "drive",
        parents=[common],
        help="connect to a real device and issue protocol commands [transmits]",
        description="Act as a rogue central: connect to the named device without "
        "pairing and send it correctly framed protocol commands. Where `posture` "
        "reports that the command channel is writable, this reports what the device "
        "does when someone writes to it. Requires --confirm.",
        epilog="Send a read-back command before and after a state-changing one to\n"
        "prove the change came from the command:\n"
        "  brat drive -p dev -a AA:BB:CC:DD:EE:FF --send 30 --send 20:00 --send 30 --confirm\n",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p_drv.add_argument("-p", "--profile", required=True, help="profile supplying the protocol")
    p_drv.add_argument("-a", "--address", required=True, help="target MAC address")
    p_drv.add_argument("--cmd", help="command byte to send, e.g. 0x20")
    p_drv.add_argument("--payload", help="payload hex for --cmd, e.g. 00")
    p_drv.add_argument(
        "--send",
        action="append",
        metavar="CMD[:PAYLOAD]",
        help="add a command to the sequence, in order (repeatable), e.g. --send 20:00",
    )
    p_drv.add_argument("-t", "--timeout", type=float, default=20.0, help="connection timeout")
    p_drv.add_argument(
        "--wait",
        type=float,
        default=2.0,
        help="seconds to collect replies after each command (default: 2)",
    )
    p_drv.add_argument("--gap", type=float, default=0.0, help="pause between commands (default: 0)")
    p_drv.add_argument(
        "--op-timeout",
        type=float,
        default=10.0,
        help="give up on a single GATT operation after this long (default: 10). "
        "A device demanding pairing makes BlueZ hang rather than return an error, "
        "so this is what turns 'secure device' into a result instead of a hang.",
    )
    p_drv.add_argument("--session-log", help="write the full exchange to this JSON file")
    p_drv.add_argument(
        "--confirm", action="store_true", help="required: acknowledge that this transmits"
    )

    # -- profiles -----------------------------------------------------------
    p_prof = sub.add_parser(
        "profiles",
        parents=[common],
        help="list, show, and validate device profiles",
    )
    prof_sub = p_prof.add_subparsers(dest="profile_action", metavar="<action>")
    prof_sub.add_parser("list", parents=[common], help="list discoverable profiles")
    p_show = prof_sub.add_parser("show", parents=[common], help="print one profile in full")
    p_show.add_argument("name", help="profile slug or path")
    p_val = prof_sub.add_parser("validate", parents=[common], help="check profiles are well formed")
    p_val.add_argument("name", nargs="?", help="profile slug or path (default: all)")

    # -- protocol -----------------------------------------------------------
    p_proto = sub.add_parser(
        "protocol",
        parents=[common],
        help="infer a frame layout from a capture, or decode against a profile",
        description="A GATT walk sees the pipe, not the frames. Run `impersonate` "
        "with --session-log to collect frames, `protocol infer` to draft a block "
        "from them, and `protocol decode` to check the block you wrote.",
    )
    proto_sub = p_proto.add_subparsers(dest="protocol_action", metavar="<action>")

    p_infer = proto_sub.add_parser(
        "infer",
        parents=[common],
        help="guess a frame layout from a session log",
    )
    p_infer.add_argument(
        "-s", "--session-log", required=True, help="session log written by impersonate"
    )
    p_infer.add_argument("--name", default="inferred", help="name for the generated protocol block")
    p_infer.add_argument(
        "--min-frames",
        type=int,
        default=3,
        help="frames required before a shared layout is meaningful (default: 3)",
    )
    p_infer.add_argument(
        "--include-tx",
        action="store_true",
        help="also analyse frames we sent, not just ones the client wrote",
    )

    p_dec = proto_sub.add_parser(
        "decode",
        parents=[common],
        help="decode frames against a profile's protocol block",
    )
    p_dec.add_argument("-p", "--profile", required=True, help="profile slug or path")
    p_dec.add_argument("-s", "--session-log", help="session log to decode in full")
    p_dec.add_argument("hex", nargs="*", help="frame bytes as hex, if not using a log")
    p_dec.add_argument("--include-tx", action="store_true", help="also decode frames we sent")

    p_syn = proto_sub.add_parser(
        "synth",
        parents=[common],
        help="generate synthetic traffic from a ground-truth profile",
        description="Write a capture a client and device described by a v2 profile "
        "would plausibly exchange, optionally re-encoded as a variant (other checksum, "
        "byte order, framing). The answer key goes to a separate labels file.",
    )
    p_syn.add_argument(
        "-p", "--profile", required=True, help="ground-truth profile (needs protocol.messages)"
    )
    p_syn.add_argument(
        "--variant",
        action="append",
        default=[],
        metavar="NAME",
        help="re-encode the protocol (repeatable); `--variant list` shows them",
    )
    p_syn.add_argument("--sessions", type=int, default=3, help="client sessions (default: 3)")
    p_syn.add_argument(
        "--steps", type=int, default=12, help="random commands per session (default: 12)"
    )
    p_syn.add_argument("--seed", type=int, default=0, help="random seed (default: 0)")
    p_syn.add_argument(
        "-d", "--out-dir", help="directory to write the capture into (required unless listing)"
    )

    # -- score --------------------------------------------------------------
    p_score = sub.add_parser(
        "score",
        parents=[common],
        help="compare an inferred profile with ground truth",
        description="Field-boundary precision/recall, type, semantic, clinical and "
        "state-machine accuracy of an inferred profile against a ground-truth one.",
    )
    p_score.add_argument("inferred", help="inferred profile slug or path")
    p_score.add_argument("truth", help="ground-truth profile slug or path")
    p_score.add_argument(
        "--trace", help="score framing on this capture instead of traffic synthesised from truth"
    )

    # -- learn --------------------------------------------------------------
    p_learn = sub.add_parser(
        "learn",
        parents=[common],
        help="model-assisted protocol learning (evidence extraction)",
        description="Work out a device's protocol from its companion app and traffic. "
        "`evidence` extracts the app code that builds and parses BLE payloads.",
    )
    learn_sub = p_learn.add_subparsers(dest="learn_action", metavar="<action>")
    p_ev = learn_sub.add_parser(
        "evidence", parents=[common], help="extract per-characteristic evidence bundles from an APK"
    )
    p_ev.add_argument("apk", help="companion app APK")
    p_ev.add_argument(
        "-d", "--out-dir", required=True, help="directory to write bundles and reports to"
    )
    p_ev.add_argument("--jadx", help="path to the jadx launcher (default: $BRAT_JADX, then PATH)")
    p_ev.add_argument(
        "--cache",
        default="~/.cache/brat/jadx",
        help="where decompiled output is cached (default: %(default)s)",
    )
    p_ev.add_argument(
        "--max-chars", type=int, default=40_000, help="size cap per bundle (default: %(default)s)"
    )
    p_ev.add_argument(
        "--uuid", action="append", help="only build bundles for this UUID (repeatable)"
    )
    p_es = learn_sub.add_parser(
        "score-evidence", parents=[common], help="score evidence bundles against ground truth"
    )
    p_es.add_argument("evidence_dir", help="directory written by `brat learn evidence`")
    p_es.add_argument("truth", help="evidence ground-truth YAML (expected classes per UUID)")
    p_es.add_argument("--mapping", help="R8 mapping.txt, for scoring an obfuscated build")
    p_run = learn_sub.add_parser(
        "run", parents=[common], help="infer and verify a protocol from evidence and traffic"
    )
    p_run.add_argument("--slug", required=True, help="name for the learned profile")
    p_run.add_argument(
        "-d", "--out-dir", default="runs", help="where run folders go (default: %(default)s)"
    )
    p_run.add_argument("--evidence", help="directory written by `brat learn evidence`")
    p_run.add_argument("--trace", help="captured traffic: BRAT trace, session log, or drive log")
    p_run.add_argument(
        "--profile", help="cloned profile supplying GATT, match and advertising blocks"
    )
    p_run.add_argument("--llm", help="model config YAML (provider, model, ...)")
    p_run.add_argument(
        "--exchange", help="answer prompts through files in this directory instead of an API"
    )
    p_run.add_argument(
        "--model", help="label recorded for --exchange answers (default: file-exchange)"
    )
    p_run.add_argument("--truth", help="ground-truth profile to score the result against")
    p_run.add_argument(
        "--max-iterations", type=int, default=3, help="attempts per task (default: %(default)s)"
    )
    p_run.add_argument(
        "--run-index", type=int, default=0, help="repeat number; part of the cache key"
    )
    p_run.add_argument(
        "--cache", default="~/.cache/brat/llm", help="response cache (default: %(default)s)"
    )
    p_run.add_argument("--no-cache", action="store_true", help="always call the model")
    p_run.add_argument(
        "--no-static", action="store_true", help="ablation: ignore app-code evidence"
    )
    p_run.add_argument(
        "--no-traffic", action="store_true", help="ablation: ignore captured traffic"
    )
    p_run.add_argument(
        "--no-verify", action="store_true", help="ablation: accept the first answer unchecked"
    )

    return parser


# Commands that transmit, and therefore need the terms acknowledged.
_TRANSMITTING = {"impersonate", "inject", "drive"}

_MODULES = {
    "doctor": "doctor",
    "scan": "scan",
    "enum": "enumerate",
    "posture": "posture",
    "clone": "clone",
    "impersonate": "impersonate",
    "inject": "inject",
    "drive": "drive",
    "profiles": "profiles",
    "protocol": "protocol",
    "score": "score",
    "learn": "learn",
}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 0

    console = Console(force_color=False if args.no_color else None)
    if args.output != "text":
        # Structured output must stay parseable, so styling and progress chatter
        # go to stderr-free silence rather than into the document.
        console = Console(stream=sys.stderr, force_color=False)

    if args.command in _TRANSMITTING and not first_run_gate(console, assume_yes=args.yes):
        return 2

    if args.command == "profiles" and not getattr(args, "profile_action", None):
        args.profile_action = "list"

    if args.command == "protocol" and not getattr(args, "protocol_action", None):
        parser.parse_args([args.command, "--help"])
        return 2

    if args.command == "learn" and not getattr(args, "learn_action", None):
        parser.parse_args([args.command, "--help"])
        return 2

    import importlib

    module = importlib.import_module(f".commands.{_MODULES[args.command]}", package="brat")

    try:
        report = asyncio.run(module.execute(args, console))
    except KeyboardInterrupt:
        console.write()
        console.warn("Interrupted.")
        return 130
    except (ProfileError, ProtocolError, ValueError) as exc:
        console.error(str(exc))
        return 2
    except PermissionError as exc:
        console.error(f"{exc}")
        console.info("Peripheral mode and raw HCI access usually need sudo.")
        return 2
    except Exception as exc:  # noqa: BLE001
        from .core.peripheral import PeripheralError

        if isinstance(exc, PeripheralError):
            console.error(str(exc))
            return 2
        console.error(f"{type(exc).__name__}: {exc}")
        console.info("Run `brat doctor` to check the environment.")
        return 1

    emit(report, args.output, console, text_renderer=_renderer_for(module))

    return report.findings.exit_code(Severity.parse(args.fail_at))


def _renderer_for(module):
    render = getattr(module, "render", None)
    if render is None:
        return None

    def wrapper(report, console):
        render(report, console)

    return wrapper


if __name__ == "__main__":
    sys.exit(main())
