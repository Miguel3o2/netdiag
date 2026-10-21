import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from src.topology.small_office import build as build_topology
from src.diagnostics import engine as diag_engine
from src.diagnostics import fault_injector
from src.remediation import engine as rem_engine
from src.reporting import report as reporting


def cmd_check(args) -> int:
    topo   = build_topology()
    report = diag_engine.run(topo)
    plans  = (
        [rem_engine.remediate(f) for f in report.faults]
        if getattr(args, "remediate", False) else None
    )

    if args.json:
        output = reporting.json_report(report, plans)
    else:
        output = reporting.terminal(report, plans, verbose=args.verbose)

    if args.out:
        with open(args.out, "w") as fh:
            fh.write(output)
        print(f"Report written to {args.out}")
    else:
        print(output)

    return 0 if report.is_healthy else 1


def cmd_fault(args) -> int:
    base   = build_topology()
    try:
        topo = fault_injector.apply(base, args.scenario)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2

    report = diag_engine.run(topo)
    plans  = (
        [rem_engine.remediate(f) for f in report.faults]
        if args.remediate else None
    )

    if args.json:
        output = reporting.json_report(report, plans)
    else:

        scenario = fault_injector.SCENARIOS[args.scenario]
        header   = (
            f"\n  Scenario: {scenario.name}"
            f"\n  Fault:    {scenario.description}\n"
        )
        output = header + reporting.terminal(report, plans, verbose=args.verbose)

    if args.out:
        with open(args.out, "w") as fh:
            fh.write(output)
        print(f"Report written to {args.out}")
    else:
        print(output)

    return 0 if report.is_healthy else 1


def cmd_scenarios(_args) -> int:
    print("\n  Available fault scenarios:\n")
    for name, scenario in fault_injector.SCENARIOS.items():
        print(f"  {name:<26}  {scenario.description}")
    print()
    return 0


def cmd_topology(_args) -> int:
    topo = build_topology()
    print(f"\n  Topology: {topo.name}\n")
    print(f"  {'Device':<16} {'Role':<10} {'Interfaces':<6}  Description")
    print(f"  {'─'*60}")
    for hostname, device in topo.devices.items():
        iface_count = len(device.interfaces)
        role        = device.role.value
        desc        = ""
        if device.vlans:
            vlans = sorted(device.vlans.keys())
            desc  = f"VLANs: {vlans}"
        elif device.role.value == "host":
            iface = next(iter(device.interfaces.values()), None)
            desc  = iface.ip if iface else ""
        print(f"  {hostname:<16} {role:<10} {iface_count:<6}   {desc}")

    print(f"\n  Physical links: {len(topo.links)}")
    for link in topo.links:
        print(f"    {link.device_a}/{link.interface_a:<8} ↔  "
              f"{link.device_b}/{link.interface_b}")
    print()
    return 0




def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="netdiag",
        description="Network Troubleshooting Automation Tool — Small Office Network",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command")


    p_check = sub.add_parser("check", help="Run all diagnostics on the baseline topology")
    p_check.add_argument("--verbose",   action="store_true", help="Show fault detail fields")
    p_check.add_argument("--remediate", action="store_true", help="Include remediation steps")
    p_check.add_argument("--json",      action="store_true", help="Output as JSON")
    p_check.add_argument("--out",       metavar="FILE",      help="Write output to file")


    p_fault = sub.add_parser("fault", help="Inject a fault scenario and diagnose it")
    p_fault.add_argument("scenario",                         help="Scenario name (see: scenarios)")
    p_fault.add_argument("--remediate", action="store_true", help="Include remediation steps")
    p_fault.add_argument("--verbose",   action="store_true", help="Show fault detail fields")
    p_fault.add_argument("--json",      action="store_true", help="Output as JSON")
    p_fault.add_argument("--out",       metavar="FILE",      help="Write output to file")


    sub.add_parser("scenarios", help="List all available fault scenarios")


    sub.add_parser("topology", help="Print topology summary")

    return parser


def main() -> int:
    parser  = build_parser()
    args    = parser.parse_args()

    dispatch = {
        "check":     cmd_check,
        "fault":     cmd_fault,
        "scenarios": cmd_scenarios,
        "topology":  cmd_topology,
    }

    if args.command not in dispatch:
        parser.print_help()
        return 0

    return dispatch[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
