#!/usr/bin/env python3
"""Keep the WeBuddhist library in step with a rails vault, one environment at a time.

    library.py <text|translation|commentary|transliteration|audio> <command> --env <dev|testing|prod> [NOTES …]

Run it from the vault root. Without notes or folders, it takes all notes of that kind.

  status   what differs between the notes and the library, and the command for it
  push     create what is missing
  update   change what differs
  replace  audio: send a new recording, and delete the old one
  delete   delete annotations, tags, the alignment or audio of the named notes, never a text or an edition

Each command prints what it would do. It does it with --yes, and on a protected environment (prod) also --confirm prod.
--only limits a command to these parts:
"""
from __future__ import annotations

import argparse
import collections
import sys
from datetime import datetime
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from webuddhist import envs, vault  # noqa: E402
from webuddhist.api import ApiError, Client  # noqa: E402
from webuddhist.plan import execute, make_plans  # noqa: E402

ANNOTATIONS = ("toc", "yigchungs", "durchens", "footnotes")
PARTS = {
    "text": {
        "push": ("text", "edition", *ANNOTATIONS),
        "update": ("details", "segments", *ANNOTATIONS, "ids"),
        "delete": (*ANNOTATIONS, "tags"),
    },
    "translation": {
        "push": ("text", "edition", *ANNOTATIONS, "alignment"),
        "update": ("details", "segments", *ANNOTATIONS, "alignment", "ids"),
        "delete": (*ANNOTATIONS, "tags", "alignment"),
    },
    "transliteration": {
        "push": ("edition", "yigchungs", "durchens", "footnotes"),
        "update": ("details", "segments", "yigchungs", "durchens", "footnotes", "ids"),
        "delete": ("yigchungs", "durchens", "footnotes"),
    },
    "audio": {
        "push": ("audio", "recording", "cues"),
        "update": ("audio", "recording"),
        "replace": (),
        "delete": ("cues", "recording", "audio"),
    },
}
PARTS["commentary"] = PARTS["translation"]


def parse_args(argv):
    parts = "\n".join(
        f"  {kind} {command}: {', '.join(names)}"
        for kind, commands in PARTS.items() for command, names in commands.items() if names
    )
    parser = argparse.ArgumentParser(description=f"{__doc__}\n{parts}",
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kind", choices=PARTS)
    parser.add_argument("command", choices=["status", "push", "update", "replace", "delete"])
    parser.add_argument("paths", nargs="*", help="notes or folders")
    parser.add_argument("--env", required=True, choices=sorted(envs.ENVIRONMENTS))
    parser.add_argument("--only", help="parts, separated by commas")
    parser.add_argument("--yes", action="store_true", help="do it")
    parser.add_argument("--confirm", metavar="ENV", help="the name of the protected environment to change")
    parser.add_argument("--confirm-remove", action="store_true",
                        help="the person has seen which segments or tags are removed, and agreed")
    parser.add_argument("--report", nargs="?", const="", metavar="FILE",
                        help="write a Markdown report (default: 4-SYSTEM/reports/<env>/<kind>-<command>.md)")
    parser.add_argument("--artist-op", help="audio: only notes whose artist has this [op:ID]")
    parser.add_argument("--audio-dir", help="audio: the folder with the audio files")
    args = parser.parse_args(argv)
    if args.command != "status":
        if args.command not in PARTS[args.kind]:
            parser.error(f"there is no {args.command} for {args.kind}")
        allowed = PARTS[args.kind][args.command]
        args.parts = set(args.only.split(",")) if args.only else set(allowed)
        if not args.parts <= set(allowed):
            parser.error(f"--only can have {', '.join(allowed)}")
        if args.command == "delete" and not (args.paths and args.only):
            parser.error("delete needs the notes and --only")
        if args.yes:
            envs.check_confirmed(envs.ENVIRONMENTS[args.env], args.confirm)
    return args


def status(items, env, fix) -> list[str]:
    """Print the flags of each note, and return lines for the report."""
    counts = collections.Counter(flag for item in items for flag in item.flags)
    print(f"\nNotes on {env.name}: {len(items)}")
    for flag, count in counts.most_common():
        print(f"  {flag:22} {count:4}" + (f"   -> {fix[flag]}" if flag in fix else ""))
    report = []
    for item in sorted(items, key=lambda item: (sorted(item.flags), item.title)):
        details = [f"{flag}: {detail}" if detail else flag for flag, detail in item.flags.items()]
        report.append(f"- {item.link}: {'; '.join(details)}")
        if "ok" not in item.flags:
            print("\n    ".join([f"\n{item.title}", *details]))
    return report


def write_report(path, title, sections):
    lines = [f"# {title}", "", f"Generated {datetime.now():%Y-%m-%d %H:%M}.", ""]
    for heading, content in sections.items():
        lines += [f"## {heading}", "", *(content or ["Nothing."]), ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"report: {path}")


def main(argv=None):
    args = parse_args(argv)
    env = envs.get(args.env)
    if args.kind == "audio":
        from webuddhist import audio as module
        library = module.Library(env, Client(env), args.audio_dir)
        assess = partial(module.assess_all, library=library, artist_op=args.artist_op)
    else:
        from webuddhist import text as module
        library = module.Library(env, Client(env), args.kind)
        keep_edits = args.command != "status" and args.yes
        assess = partial(module.assess_all, args.kind, library=library, keep_edits=keep_edits)

    items, failed, sections = assess(args.paths), 0, {}
    if args.command != "status":
        get_steps = getattr(module, args.command)
        plans = make_plans(items, module.STOP, lambda item: get_steps(item, library, args.parts))
        if args.yes and not args.confirm_remove and any(step.removes for plan in plans for step in plan.steps):
            raise SystemExit("This removes segments or tags that others can use: run it without --yes, show the person "
                             "which ones, and add --confirm-remove when they agree.")
        failed, sections["Changes" if args.yes else "Plan"] = execute(plans, yes=args.yes)
        planned = {plan.link for plan in plans if plan.steps}
        print(f"\n{'Sent' if args.yes else 'Planned'}: {len(planned) - failed}, failed: {failed}, "
              f"not possible: {len(plans) - len(planned)}{'' if args.yes else '. Add --yes to send the plan.'}")
        items = assess([item.path for item in items if item.link in planned]) if args.yes and planned else []
    if items:
        sections["State"] = status(items, env, module.FIX)
    if args.report is not None:
        default = vault.REPORTS / env.name / f"{args.kind}-{args.command}.md"
        write_report(Path(args.report or default), f"{args.kind.capitalize()} {args.command} on {env.name}", sections)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ApiError as error:
        sys.exit(str(error))
