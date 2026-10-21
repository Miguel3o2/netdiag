

from __future__ import annotations
import ipaddress
from typing import Callable

from src.models import (
    Topology, Device, Interface, Fault, DiagnosticReport,
    FaultCode, OSILayer, Severity, InterfaceStatus,
)

CheckFn = Callable[[Topology], list[Fault]]


#  Check registry 

_CHECKS: list[CheckFn] = []

def _check(fn: CheckFn) -> CheckFn:
    _CHECKS.append(fn)
    return fn


@_check
def check_l1_interfaces(topo: Topology) -> list[Fault]:
    faults = []
    for hostname, device in topo.devices.items():
        for iface_name, iface in device.interfaces.items():
            if iface.status == InterfaceStatus.ADMIN:
                faults.append(Fault(
                    code=FaultCode.INTERFACE_DOWN,
                    layer=OSILayer.L1_PHYSICAL,
                    severity=Severity.HIGH,
                    device=hostname,
                    context=f"{iface_name} is administratively shut down",
                    detail={"interface": iface_name, "status": "admin-down",
                            "description": iface.description},
                ))
            elif iface.status == InterfaceStatus.DOWN:
                faults.append(Fault(
                    code=FaultCode.INTERFACE_DOWN,
                    layer=OSILayer.L1_PHYSICAL,
                    severity=Severity.CRITICAL,
                    device=hostname,
                    context=f"{iface_name} is down — check cable or remote end",
                    detail={"interface": iface_name, "status": "down",
                            "description": iface.description},
                ))
    return faults


@_check
def check_l2_vlan_database(topo: Topology) -> list[Fault]:
    faults = []
    for hostname, device in topo.devices.items():
        if not device.vlans:
            continue
        vlan_ids = set(device.vlans.keys())

        for iface_name, iface in device.interfaces.items():
            if iface.vlan and iface.vlan not in vlan_ids:
                faults.append(Fault(
                    code=FaultCode.VLAN_NOT_IN_DATABASE,
                    layer=OSILayer.L2_DATALINK,
                    severity=Severity.CRITICAL,
                    device=hostname,
                    context=(f"{iface_name} is in access VLAN {iface.vlan} "
                             f"but VLAN {iface.vlan} is not in the database"),
                    detail={"interface": iface_name, "vlan": iface.vlan,
                            "database_vlans": sorted(vlan_ids)},
                ))
            for vid in iface.allowed_vlans:
                if vid not in vlan_ids and vid != 99:
                    faults.append(Fault(
                        code=FaultCode.VLAN_NOT_IN_DATABASE,
                        layer=OSILayer.L2_DATALINK,
                        severity=Severity.MEDIUM,
                        device=hostname,
                        context=(f"Trunk {iface_name} allows VLAN {vid} "
                                 f"but VLAN {vid} is not in the database — "
                                 f"it will be pruned"),
                        detail={"interface": iface_name, "vlan": vid},
                    ))
    return faults


@_check
def check_l2_trunk_vlan_mismatch(topo: Topology) -> list[Fault]:
    faults = []
    for link in topo.links:
        dev_a = topo.get_device(link.device_a)
        dev_b = topo.get_device(link.device_b)
        if not (dev_a and dev_b):
            continue

        iface_a = dev_a.get_interface(link.interface_a)
        iface_b = dev_b.get_interface(link.interface_b)
        if not (iface_a and iface_b):
            continue
        if not (iface_a.trunk and iface_b.trunk):
            continue

        set_a = set(iface_a.allowed_vlans)
        set_b = set(iface_b.allowed_vlans)
        pruned_on_b = set_a - set_b
        pruned_on_a = set_b - set_a

        for vid in pruned_on_b:
            faults.append(Fault(
                code=FaultCode.TRUNK_VLAN_PRUNED,
                layer=OSILayer.L2_DATALINK,
                severity=Severity.HIGH,
                device=link.device_b,
                context=(f"VLAN {vid} allowed on {link.device_a}/{link.interface_a} "
                         f"but pruned on {link.device_b}/{link.interface_b}"),
                detail={"vlan": vid, "link": f"{link.device_a}↔{link.device_b}"},
            ))
        for vid in pruned_on_a:
            faults.append(Fault(
                code=FaultCode.TRUNK_VLAN_PRUNED,
                layer=OSILayer.L2_DATALINK,
                severity=Severity.HIGH,
                device=link.device_a,
                context=(f"VLAN {vid} allowed on {link.device_b}/{link.interface_b} "
                         f"but pruned on {link.device_a}/{link.interface_a}"),
                detail={"vlan": vid, "link": f"{link.device_a}↔{link.device_b}"},
            ))
    return faults


@_check
def check_l2_native_vlan(topo: Topology) -> list[Fault]:
    faults = []
    for link in topo.links:
        dev_a = topo.get_device(link.device_a)
        dev_b = topo.get_device(link.device_b)
        if not (dev_a and dev_b):
            continue
        iface_a = dev_a.get_interface(link.interface_a)
        iface_b = dev_b.get_interface(link.interface_b)
        if not (iface_a and iface_b and iface_a.trunk and iface_b.trunk):
            continue
        a_has_99 = 99 in iface_a.allowed_vlans
        b_has_99 = 99 in iface_b.allowed_vlans
        if a_has_99 != b_has_99:
            faults.append(Fault(
                code=FaultCode.NATIVE_VLAN_MISMATCH,
                layer=OSILayer.L2_DATALINK,
                severity=Severity.MEDIUM,
                device=link.device_a,
                context=(f"Native VLAN mismatch on trunk "
                         f"{link.device_a}/{link.interface_a} ↔ "
                         f"{link.device_b}/{link.interface_b}: "
                         f"VLAN 99 present on one side only"),
                detail={"a_has_99": a_has_99, "b_has_99": b_has_99},
            ))
    return faults


@_check
def check_l3_subnet_consistency(topo: Topology) -> list[Fault]:
    faults = []
    from collections import defaultdict
    vlan_map: dict[int, list[tuple[str, str, str]]] = defaultdict(list)

    for hostname, device in topo.devices.items():
        for iface_name, iface in device.interfaces.items():
            if iface.ip and iface.vlan:
                vlan_map[iface.vlan].append((hostname, iface_name, iface.ip))

    for vlan_id, entries in vlan_map.items():
        if len(entries) < 2:
            continue
        networks = []
        for (hostname, iface_name, ip) in entries:
            try:
                net = ipaddress.ip_interface(ip).network
                networks.append((hostname, iface_name, net))
            except ValueError:
                pass

        ref_net = networks[0][2]
        for (hostname, iface_name, net) in networks[1:]:
            if net != ref_net:
                faults.append(Fault(
                    code=FaultCode.IP_SUBNET_MISMATCH,
                    layer=OSILayer.L3_NETWORK,
                    severity=Severity.CRITICAL,
                    device=hostname,
                    context=(f"{iface_name} is in {net} but other VLAN {vlan_id} "
                             f"devices are in {ref_net}"),
                    detail={"vlan": vlan_id, "expected": str(ref_net),
                            "found": str(net)},
                ))
    return faults


@_check
def check_l3_default_route(topo: Topology) -> list[Fault]:
    faults = []
    for hostname, device in topo.devices.items():
        if device.role.value != "router":
            continue
        if not device.default_route:
            faults.append(Fault(
                code=FaultCode.MISSING_DEFAULT_ROUTE,
                layer=OSILayer.L3_NETWORK,
                severity=Severity.CRITICAL,
                device=hostname,
                context=f"{hostname} has no default route — internet traffic will be dropped",
                detail={},
            ))
    return faults


@_check
def check_l3_ospf_neighbors(topo: Topology) -> list[Fault]:
    faults = []
    for hostname, device in topo.devices.items():
        for neighbor in device.ospf_neighbors:
            if neighbor.state != "FULL":
                severity = (Severity.CRITICAL if neighbor.state == "DOWN"
                            else Severity.HIGH)
                faults.append(Fault(
                    code=FaultCode.OSPF_NEIGHBOR_DOWN,
                    layer=OSILayer.L3_NETWORK,
                    severity=severity,
                    device=hostname,
                    context=(f"OSPF neighbor {neighbor.neighbor_id} on "
                             f"{neighbor.interface} is {neighbor.state} "
                             f"(expected FULL)"),
                    detail={"neighbor_id": neighbor.neighbor_id,
                            "interface": neighbor.interface,
                            "state": neighbor.state},
                ))
    return faults


@_check
def check_l3_dhcp_pools(topo: Topology) -> list[Fault]:
    faults = []
    for hostname, device in topo.devices.items():
        for pool in device.dhcp_pools:
            util = pool.utilisation
            if util >= 1.0:
                faults.append(Fault(
                    code=FaultCode.DHCP_POOL_EXHAUSTED,
                    layer=OSILayer.L3_NETWORK,
                    severity=Severity.CRITICAL,
                    device=hostname,
                    context=(f"DHCP pool '{pool.name}' ({pool.network}) is exhausted "
                             f"— {pool.leases_used}/{pool.pool_size} leases used"),
                    detail={"pool": pool.name, "network": pool.network,
                            "leases_used": pool.leases_used,
                            "pool_size": pool.pool_size},
                ))
            elif util >= 0.9:
                faults.append(Fault(
                    code=FaultCode.DHCP_POOL_EXHAUSTED,
                    layer=OSILayer.L3_NETWORK,
                    severity=Severity.HIGH,
                    device=hostname,
                    context=(f"DHCP pool '{pool.name}' is {util*100:.0f}% full "
                             f"({pool.leases_used}/{pool.pool_size} leases)"),
                    detail={"pool": pool.name, "utilisation": round(util, 3)},
                ))
    return faults


@_check
def check_l3_nat(topo: Topology) -> list[Fault]:
    faults = []
    for hostname, device in topo.devices.items():
        if device.role.value != "router":
            continue
        if not device.nat:
            has_wan = any("wan" in iface.description.lower() or
                          iface.ip and iface.ip.startswith("203.")
                          for iface in device.interfaces.values())
            if has_wan:
                faults.append(Fault(
                    code=FaultCode.NAT_MISCONFIGURED,
                    layer=OSILayer.L3_NETWORK,
                    severity=Severity.HIGH,
                    device=hostname,
                    context=f"{hostname} has a WAN interface but no NAT configured",
                    detail={},
                ))
            continue

        nat = device.nat
        inside = device.get_interface(nat.inside_interface)
        if not inside:
            faults.append(Fault(
                code=FaultCode.NAT_MISCONFIGURED,
                layer=OSILayer.L3_NETWORK,
                severity=Severity.CRITICAL,
                device=hostname,
                context=f"NAT inside interface {nat.inside_interface} does not exist",
                detail={"nat": str(nat)},
            ))
        elif inside.status != InterfaceStatus.UP:
            faults.append(Fault(
                code=FaultCode.NAT_MISCONFIGURED,
                layer=OSILayer.L3_NETWORK,
                severity=Severity.CRITICAL,
                device=hostname,
                context=f"NAT inside interface {nat.inside_interface} is not up",
                detail={"status": inside.status.value},
            ))

        if nat.acl_name not in device.acls:
            faults.append(Fault(
                code=FaultCode.NAT_MISCONFIGURED,
                layer=OSILayer.L3_NETWORK,
                severity=Severity.CRITICAL,
                device=hostname,
                context=f"NAT references ACL '{nat.acl_name}' which is not configured",
                detail={"acl": nat.acl_name},
            ))

    return faults


@_check
def check_l3_acl_deny_all(topo: Topology) -> list[Fault]:
    faults = []
    for hostname, device in topo.devices.items():
        for acl_name, entries in device.acls.items():
            has_permit = any(e.action == "permit" for e in entries)
            if not has_permit:
                faults.append(Fault(
                    code=FaultCode.ACL_BLOCKING_TRAFFIC,
                    layer=OSILayer.L3_NETWORK,
                    severity=Severity.HIGH,
                    device=hostname,
                    context=(f"ACL '{acl_name}' has no permit statement — "
                             f"implicit deny will block all matched traffic"),
                    detail={"acl": acl_name,
                            "entries": [str(e) for e in entries]},
                ))
    return faults


def run(topo: Topology) -> DiagnosticReport:
    report = DiagnosticReport(topology_name=topo.name)

    for check_fn in _CHECKS:
        faults = check_fn(topo)
        report.checks_run += 1
        if faults:
            report.faults.extend(faults)
        else:
            report.checks_passed += 1

    report.faults.sort(key=lambda f: (
        0 if f.severity == Severity.CRITICAL else
        1 if f.severity == Severity.HIGH else
        2 if f.severity == Severity.MEDIUM else 3,
        f.layer.value,
    ))

    return report