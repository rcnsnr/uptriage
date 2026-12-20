"""uptriage command-line interface (argparse).

Shared options work both before and after the subcommand (parents parser).
Exit codes follow the fixed contract in plan 03 section 6.3.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from uptriage import __version__
from uptriage.errors import UptriageError
from uptriage.model import TIER_SHORT


def _common() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    common.add_argument(
        "--config",
        metavar="PATH",
        help="config file (default /etc/uptriage/config.toml)",
    )
    common.add_argument("--profile", metavar="ID", help="force profile instead of auto-detection")
    common.add_argument("--format", choices=["text", "json"], help="output format (default text)")
    common.add_argument("--no-tui", action="store_true", help="use the command-line interface")
    common.add_argument("--color", choices=["auto", "always", "never"])
    common.add_argument(
        "--exit-zero", action="store_true", help="always exit 0 (for informational scripting)"
    )
    common.add_argument("-v", "--verbose", action="store_true")
    common.add_argument("-q", "--quiet", action="store_true")
    return common


IMPLEMENTED_PLANES = ("apt",)
KNOWN_PLANES = (*IMPLEMENTED_PLANES, "snap", "flatpak", "fwupd")


def _planes(value: str) -> tuple[str, ...]:
    """Parse and validate --planes in the multi-plane shape plan 03 specifies.

    Only apt exists today; naming another plane fails loudly at parse time
    instead of being silently ignored.
    """
    planes = tuple(dict.fromkeys(part.strip() for part in value.split(",") if part.strip()))
    if not planes:
        raise argparse.ArgumentTypeError("at least one plane is required")
    unknown = sorted(set(planes) - set(KNOWN_PLANES))
    if unknown:
        raise argparse.ArgumentTypeError(f"unknown plane(s): {', '.join(unknown)}")
    unimplemented = sorted(set(planes) - set(IMPLEMENTED_PLANES))
    if unimplemented:
        raise argparse.ArgumentTypeError(
            "plane(s) not implemented yet (planned for v0.4.0): " + ", ".join(unimplemented)
        )
    return planes


def build_parser() -> argparse.ArgumentParser:
    common = _common()
    parser = argparse.ArgumentParser(
        prog="uptriage",
        description="GPU-aware update triage for NVIDIA GB10 systems.",
        epilog="Run without a command to open the TUI. Use --no-tui for a command-line scan.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[_common()],
    )
    parser.set_defaults(
        config=None,
        profile=None,
        format="text",
        no_tui=False,
        tier=None,
        with_doctor=False,
        write_state=False,
        notify=False,
        refresh=False,
        color="auto",
        exit_zero=False,
        verbose=False,
        quiet=False,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=(
            f"uptriage {__version__}\n"
            "Maintainer: uptriage maintainers\n"
            "License: Apache-2.0\n"
            "Source: https://github.com/rcnsnr/uptriage\n"
            "Issues: https://github.com/rcnsnr/uptriage/issues"
        ),
        help="show the version and project metadata, then exit",
    )

    sub = parser.add_subparsers(dest="command")

    p_scan = sub.add_parser(
        "scan", parents=[common], help="discover and classify pending updates (read-only)"
    )
    p_scan.add_argument(
        "--planes",
        default=("apt",),
        type=_planes,
        metavar="PLANES",
        help="comma-separated package planes to scan (implemented: apt)",
    )
    p_scan.add_argument(
        "--tier",
        action="append",
        choices=sorted(TIER_SHORT.values()),
        type=str.upper,
        help="only show this tier (repeatable), e.g. --tier T2",
    )
    p_scan.add_argument(
        "--with-doctor", action="store_true", help="include doctor findings in the report"
    )
    p_scan.add_argument(
        "--refresh",
        action="store_true",
        help="run apt-get update first, unless the package lock is held (requires root)",
    )
    p_scan.add_argument(
        "--write-state",
        action="store_true",
        help="store the report, doctor findings, MOTD and metrics for headless use (root)",
    )
    p_scan.add_argument(
        "--notify", action="store_true", help="send configured notifications for new events (root)"
    )
    p_notify = sub.add_parser("notify", parents=[common], help="notification utilities")
    p_notify.add_argument("action", choices=["test"], help="send a test message to every channel")
    p_timer = sub.add_parser(
        "timer", parents=[common], help="enable, disable or show an uptriage systemd timer"
    )
    p_timer.add_argument("action", choices=["enable", "disable", "status"])
    p_timer.add_argument("name", choices=["scan"], help="timer to manage")
    p_report = sub.add_parser(
        "report",
        parents=[_common()],
        conflict_handler="resolve",
        help="print the last stored scan in another format (no new scan)",
    )
    p_report.add_argument(
        "--format",
        choices=["text", "json", "motd", "prometheus", "oneline"],
        help="output format (default text)",
    )
    sub.add_parser("status", parents=[common], help="one-line summary of the last stored scan")
    p_doctor = sub.add_parser(
        "doctor", parents=[common], help="report system health and hygiene findings (read-only)"
    )
    p_doctor.add_argument("--only", metavar="IDS", help="comma-separated finding IDs")
    p_doctor.add_argument(
        "--severity",
        choices=["info", "warning", "critical"],
        default="info",
        help="minimum severity to report (default info)",
    )
    p_explain = sub.add_parser(
        "explain", parents=[common], help="explain one package's classification"
    )
    p_explain.add_argument("package", metavar="PACKAGE")

    sub.add_parser("profile", parents=[common], help="show detected profile and detection signals")

    p_plan = sub.add_parser("plan", parents=[common], help="simulate a package update plan")
    _plan_arguments(p_plan)
    p_plan.add_argument("--save", action="store_true", help="save the plan and print its ID (root)")
    p_apply = sub.add_parser("apply", parents=[common], help="apply an approved APT plan (root)")
    _plan_arguments(p_apply)
    p_apply.add_argument("--plan", metavar="ID", help="revalidate and apply a saved plan")
    p_apply.add_argument("--yes", action="store_true", help="approve explicit non-platform tiers")
    p_apply.add_argument("--download-only", action="store_true", help="prepare package downloads")
    p_preboot = sub.add_parser(
        "preboot", parents=[common], help="check the next kernel and GPU module"
    )
    p_preboot.add_argument("--kernel", metavar="VERSION", help="check a specific installed kernel")
    p_history = sub.add_parser("history", parents=[common], help="show local transaction records")
    p_history.add_argument("--show", metavar="ID", help="show one transaction")
    p_history.add_argument("--last", type=int, default=10, metavar="N", help="limit results")
    sub.add_parser("tui", parents=[common], help="open the interactive Textual interface")

    return parser


def _plan_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--tiers", metavar="TIERS", help="comma-separated update tiers")
    parser.add_argument(
        "--package", action="append", metavar="NAME", help="select an exact package"
    )
    parser.add_argument("--include-vendor", action="store_true", help="opt in to vendor changes")
    parser.add_argument(
        "--include-platform", action="store_true", help="opt in to platform changes"
    )
    parser.add_argument(
        "--allow-branch-change", action="store_true", help="allow driver branch confirmation"
    )


def _dispatch(args: argparse.Namespace) -> int:
    if args.command in {
        "scan",
        "doctor",
        "report",
        "status",
        "notify",
        "timer",
        "explain",
        "profile",
        "preboot",
    }:
        from uptriage import commands

        discovery = {
            "scan": commands.cmd_scan,
            "doctor": commands.cmd_doctor,
            "report": commands.cmd_report,
            "status": commands.cmd_status,
            "notify": commands.cmd_notify,
            "timer": commands.cmd_timer,
            "explain": commands.cmd_explain,
            "profile": commands.cmd_profile,
            "preboot": commands.cmd_preboot,
        }
        return discovery[args.command](args)
    if args.command in {"apply", "plan", "history"}:
        from uptriage.apply import workflow

        planning = {
            "apply": workflow.cmd_apply,
            "plan": workflow.cmd_plan,
            "history": workflow.cmd_history,
        }
        return planning[args.command](args)
    from uptriage.tui import cmd_tui

    return cmd_tui(args)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    from uptriage.util import log

    log.setup(verbose=args.verbose, quiet=args.quiet)

    if args.no_tui and args.command == "tui":
        parser.error("--no-tui cannot be used with the tui command")
    if args.command is None:
        args.command = "scan" if args.no_tui or args.format == "json" else "tui"

    try:
        code = _dispatch(args)
    except UptriageError as exc:
        print(f"uptriage: error: {exc}", file=sys.stderr)
        return exc.exit_code
    except (EOFError, KeyboardInterrupt):
        print("uptriage: interrupted", file=sys.stderr)
        return 22
    except OSError as exc:
        print(f"uptriage: error: {exc}", file=sys.stderr)
        return 1

    if args.exit_zero and args.command not in {"apply", "tui"}:
        return 0
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
