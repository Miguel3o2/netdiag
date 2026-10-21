

from __future__ import annotations
import json
from dataclasses import asdict
from datetime import datetime

from src.models import (
    DiagnosticReport, Fault, Severity, OSILayer,
)
from src.remediation.engine import RemediationPlan

_RESET  = "\033[0m"
_BOLD   = "\033[1m"
_RED    = "\033[91m"
_YELLOW = "\033[93m"
_CYAN   = "\033[96m"
_GREEN  = "\033[92m"
_DIM    = "\033[2m"
_WHITE  = "\033[97m"


def _sev_colour(severity: Severity) -> str:
    return {
        Severity.CRITICAL: _RED,
        Severity.HIGH:     _YELLOW,
        Severity.MEDIUM:   _CYAN,
        Severity.LOW:      _DIM,
    }.get(severity, _WHITE)


def _layer_label(layer: OSILayer) -> str:
    return {
        OSILayer.L1_PHYSICAL:    "L1 Physical",
        OSILayer.L2_DATALINK:    "L2 Data Link",
        OSILayer.L3_NETWORK:     "L3 Network",
        OSILayer.L4_TRANSPORT:   "L4 Transport",
        OSILayer.L7_APPLICATION: "L7 Application",
    }.get(layer, str(layer))



def terminal(
    report: DiagnosticReport,
    plans: list[RemediationPlan] | None = None,
    verbose: bool = False,
) -> str:
    lines: list[str] = []
    lines.append(f"\n{_BOLD}{'═'*70}{_RESET}")
    lines.append(
        f"{_BOLD}  NetDiag — Troubleshooting Automation Tool{_RESET}"
        f"  {_DIM}v1.0{_RESET}"
    )
    lines.append(f"  Topology: {_BOLD}{report.topology_name}{_RESET}"
                 f"  |  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"{'═'*70}\n")

    passed = report.checks_passed
    failed = report.checks_failed
    total  = report.checks_run
    status_colour = _GREEN if report.is_healthy else _RED

    lines.append(f"  {_BOLD}Checks run:{_RESET} {total}   "
                 f"{_GREEN}Passed: {passed}{_RESET}   "
                 f"{_RED}Failed: {failed}{_RESET}   "
                 f"Faults found: {status_colour}{_BOLD}{len(report.faults)}{_RESET}")

    if report.is_healthy:
        lines.append(f"\n  {_GREEN}✓ Network is healthy — no faults detected.{_RESET}\n")
        lines.append(f"{'─'*70}\n")
        return "\n".join(lines)

    lines.append("")

    by_layer: dict[OSILayer, list[Fault]] = {}
    for fault in report.faults:
        by_layer.setdefault(fault.layer, []).append(fault)

    for layer in sorted(by_layer.keys(), key=lambda l: l.value):
        lines.append(f"  {_BOLD}{_layer_label(layer)}{_RESET}")
        lines.append(f"  {'─'*66}")

        for i, fault in enumerate(by_layer[layer], 1):
            sev_col = _sev_colour(fault.severity)
            sev_label = f"[{fault.severity.value.upper():8s}]"

            lines.append(
                f"  {sev_col}{_BOLD}{sev_label}{_RESET}  "
                f"{_BOLD}{fault.device}{_RESET}  {fault.context}"
            )

            if verbose and fault.detail:
                for k, v in fault.detail.items():
                    lines.append(f"    {_DIM}{k}: {v}{_RESET}")

        lines.append("")

    if plans:
        lines.append(f"\n{'═'*70}")
        lines.append(f"{_BOLD}  Remediation Plans{_RESET}")
        lines.append(f"{'═'*70}\n")

        for idx, plan in enumerate(plans, 1):
            fault = plan.fault
            sev_col = _sev_colour(fault.severity)

            lines.append(
                f"  {_BOLD}{idx}. [{_layer_label(fault.layer)}] "
                f"{sev_col}{fault.severity.value.upper()}{_RESET}{_BOLD} — "
                f"{fault.device}{_RESET}: {fault.context}"
            )
            lines.append(f"\n  {_BOLD}Root cause:{_RESET}")
            for line in _wrap(plan.root_cause, 66, "  "):
                lines.append(line)

            lines.append(f"\n  {_BOLD}Steps:{_RESET}")
            for step in plan.steps:
                lines.append(f"  {step}")

            lines.append(f"\n  {_BOLD}Verify:{_RESET}")
            for cmd in plan.verify_commands:
                lines.append(f"  {_CYAN}> {cmd}{_RESET}")

            if plan.escalate_if:
                lines.append(f"\n  {_YELLOW}⚠ Escalate if:{_RESET} {plan.escalate_if}")

            lines.append(f"\n  {'─'*66}\n")

    lines.append(f"{'═'*70}\n")
    return "\n".join(lines)


def _wrap(text: str, width: int, indent: str = "") -> list[str]:
    words = text.split()
    lines = []
    current = indent
    for word in words:
        if len(current) + len(word) + 1 > width:
            lines.append(current)
            current = indent + word
        else:
            current = (current + " " + word).strip() if current == indent else current + " " + word
    if current.strip():
        lines.append(current)
    return lines




def json_report(
    report: DiagnosticReport,
    plans: list[RemediationPlan] | None = None,
) -> str:
    data = {
        "generated_at": datetime.now().isoformat(),
        "topology":     report.topology_name,
        "summary": {
            "checks_run":    report.checks_run,
            "checks_passed": report.checks_passed,
            "checks_failed": report.checks_failed,
            "fault_count":   len(report.faults),
            "critical":      report.critical_count,
            "healthy":       report.is_healthy,
        },
        "faults": [
            {
                "code":     f.code.name,
                "layer":    f.layer.name,
                "severity": f.severity.value,
                "device":   f.device,
                "context":  f.context,
                "detail":   f.detail,
            }
            for f in report.faults
        ],
    }

    if plans:
        data["remediation"] = [
            {
                "fault_code":       p.fault.code.name,
                "device":           p.fault.device,
                "root_cause":       p.root_cause,
                "steps":            p.steps,
                "verify_commands":  p.verify_commands,
                "escalate_if":      p.escalate_if,
            }
            for p in plans
        ]

    return json.dumps(data, indent=2)
