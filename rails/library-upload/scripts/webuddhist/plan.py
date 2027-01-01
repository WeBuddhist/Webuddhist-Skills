"""Every change is planned and printed first, and sent only with --yes.

The steps of a note depend on each other, so a note stops at its first failure, and the run goes on with the next note.
The ids are noted as soon as the library returns them, so a run that failed can simply be repeated.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .api import ApiError


class Impossible(Exception):
    """Why a command can't do what is asked for a note."""


@dataclass
class Step:
    label: str
    run: Callable[[], str | None]                   # returns what the person should know about the result
    details: list[str] = field(default_factory=list)
    removes: bool = False                           # it needs --confirm-remove


@dataclass
class NotePlan:
    title: str
    link: str
    steps: list[Step] = field(default_factory=list)
    problem: str | None = None


def make_plans(items, stop, get_steps) -> list[NotePlan]:
    """The plan of each item that has something to do, or a reason why it can't. Flags in `stop` are such reasons."""
    plans = []
    for item in items:
        plan = NotePlan(item.title, item.link)
        plan.problem = next((f"{flag}: {detail}" for flag, detail in item.flags.items() if flag in stop), None)
        if not plan.problem:
            try:
                plan.steps = get_steps(item)
            except Impossible as reason:
                plan.problem = str(reason)
        if plan.steps or plan.problem:
            plans.append(plan)
    return plans


def execute(plans, *, yes: bool) -> tuple[int, list[str]]:
    """Print the plans, and run them if `yes`. Returns the number of failed notes, and lines for the report."""
    failed, report = 0, []
    for plan in plans:
        if plan.problem:
            print(f"skip   {plan.title}\n         {plan.problem}")
            report.append(f"- {plan.link}: **not done**: {plan.problem}")
            continue
        print(f"{'send' if yes else 'plan'}   {plan.title}")
        report.append(f"- {plan.link}")
        for step in plan.steps:
            print("\n           ".join([f"         {step.label}", *step.details]))
            report.append(f"  - {step.label}")
            if yes:
                try:
                    result = step.run()
                except ApiError as error:
                    failed += 1
                    result = f"FAILED: {error}"
                if result:
                    print(f"           {result}")
                    report[-1] += f": {result}"
                if result and result.startswith("FAILED"):
                    break
    return failed, report
