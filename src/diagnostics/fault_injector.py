

from __future__ import annotations
import copy
from dataclasses import dataclass
from typing import Callable

from src.models import Topology, InterfaceStatus, OSPFNeighbor, VLANEntry


@dataclass
class Scenario:
    name:        str
    description: str
    inject:      Callable[[Topology], Topology]



def _inject_interface_down(topo: Topology) -> Topology:
    t = copy.deepcopy(topo)
    sw = t.devices["SW-CORE"]
    sw.interfaces["Gi0/2"].status = InterfaceStatus.DOWN
    return t


def _inject_vlan_missing_on_switch(topo: Topology) -> Topology:
    t = copy.deepcopy(topo)
    sw = t.devices["SW-ACCESS"]
    del sw.vlans[30]
    return t


def _inject_trunk_vlan_pruned(topo: Topology) -> Topology:
    t = copy.deepcopy(topo)
    sw = t.devices["SW-CORE"]
    iface = sw.interfaces["Gi0/1"]
    iface.allowed_vlans = [v for v in iface.allowed_vlans if v != 20]
    return t


def _inject_ospf_neighbor_down(topo: Topology) -> Topology:
    t = copy.deepcopy(topo)
    r1 = t.devices["R1"]
    r1.ospf_neighbors = [
        OSPFNeighbor(n.neighbor_id, n.interface, "DOWN")
        for n in r1.ospf_neighbors
    ]
    return t


def _inject_dhcp_exhausted(topo: Topology) -> Topology:
    t = copy.deepcopy(topo)
    r1 = t.devices["R1"]
    for pool in r1.dhcp_pools:
        if pool.name == "POOL-STAFF":
            pool.leases_used = pool.pool_size
    return t


def _inject_nat_acl_missing(topo: Topology) -> Topology:
    t = copy.deepcopy(topo)
    r1 = t.devices["R1"]
    del r1.acls["NAT-PAT"]
    return t


def _inject_native_vlan_mismatch(topo: Topology) -> Topology:
    t = copy.deepcopy(topo)
    sw = t.devices["SW-ACCESS"]
    iface = sw.interfaces["Gi0/1"]
    iface.allowed_vlans = [v for v in iface.allowed_vlans if v != 99]
    return t


def _inject_ip_subnet_wrong(topo: Topology) -> Topology:
    t = copy.deepcopy(topo)
    dev = t.devices["PC-STAFF1"]
    dev.interfaces["Fa0"].ip = "192.168.21.101/24"  # wrong subnet
    return t


def _inject_acl_no_permit(topo: Topology) -> Topology:
    t = copy.deepcopy(topo)
    r1 = t.devices["R1"]
    r1.acls["GUEST-RESTRICT"] = [
        e for e in r1.acls["GUEST-RESTRICT"] if e.action != "permit"
    ]
    return t


def _inject_multi_fault(topo: Topology) -> Topology:
    t = _inject_interface_down(topo)
    t = _inject_ospf_neighbor_down(t)
    return t


SCENARIOS: dict[str, Scenario] = {
    "trunk-down": Scenario(
        name="trunk-down",
        description="[L1] Trunk link between SW-CORE and SW-ACCESS is physically down",
        inject=_inject_interface_down,
    ),
    "vlan-missing": Scenario(
        name="vlan-missing",
        description="[L2] VLAN 30 (Guest) missing from SW-ACCESS database — guest devices unreachable",
        inject=_inject_vlan_missing_on_switch,
    ),
    "vlan-pruned": Scenario(
        name="vlan-pruned",
        description="[L2] VLAN 20 (Staff) pruned from trunk to R1 — staff VLAN cannot reach internet",
        inject=_inject_trunk_vlan_pruned,
    ),
    "native-vlan-mismatch": Scenario(
        name="native-vlan-mismatch",
        description="[L2] Native VLAN 99 mismatch on SW-ACCESS trunk — CDP/STP frames leaking",
        inject=_inject_native_vlan_mismatch,
    ),
    "ospf-down": Scenario(
        name="ospf-down",
        description="[L3] OSPF neighbor to ISP is DOWN — no internet routing",
        inject=_inject_ospf_neighbor_down,
    ),
    "dhcp-exhausted": Scenario(
        name="dhcp-exhausted",
        description="[L3] Staff DHCP pool exhausted — new devices get APIPA addresses",
        inject=_inject_dhcp_exhausted,
    ),
    "nat-broken": Scenario(
        name="nat-broken",
        description="[L3] NAT ACL deleted — all internal hosts lose internet access",
        inject=_inject_nat_acl_missing,
    ),
    "subnet-mismatch": Scenario(
        name="subnet-mismatch",
        description="[L3] PC-STAFF1 configured with wrong subnet — cannot reach gateway",
        inject=_inject_ip_subnet_wrong,
    ),
    "acl-blocks-all": Scenario(
        name="acl-blocks-all",
        description="[L3] GUEST-RESTRICT ACL missing permit-any — all guest traffic dropped",
        inject=_inject_acl_no_permit,
    ),
    "multi-fault": Scenario(
        name="multi-fault",
        description="[L1+L3] Trunk down AND OSPF down — triage exercise",
        inject=_inject_multi_fault,
    ),
}


def apply(topo: Topology, scenario_name: str) -> Topology:
    """Return a faulted copy of the topology for the given scenario."""
    scenario = SCENARIOS.get(scenario_name)
    if not scenario:
        available = ", ".join(SCENARIOS.keys())
        raise ValueError(f"Unknown scenario '{scenario_name}'. Available: {available}")
    return scenario.inject(topo)
