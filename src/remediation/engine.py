

from __future__ import annotations
from dataclasses import dataclass, field
from src.models import Fault, FaultCode, OSILayer


@dataclass
class RemediationPlan:
    fault:           Fault
    root_cause:      str
    steps:           list[str]
    verify_commands: list[str]
    escalate_if:     str = ""
    reference:       str = ""


def _plan_interface_down(fault: Fault) -> RemediationPlan:
    iface = fault.detail.get("interface", "?")
    status = fault.detail.get("status", "down")
    device = fault.device

    if status == "admin-down":
        return RemediationPlan(
            fault=fault,
            root_cause="Interface was administratively shut down with the 'shutdown' command.",
            steps=[
                f"1. Console/SSH into {device}",
                f"2. Enter privileged EXEC: enable",
                f"3. Enter config mode: configure terminal",
                f"4. Navigate to interface: interface {iface}",
                f"5. Re-enable: no shutdown",
                f"6. Save config: end → write memory",
            ],
            verify_commands=[
                f"show interface {iface}",
                f"show interface {iface} status",
            ],
            escalate_if="Interface returns to down state immediately after no shutdown — suspect hardware failure.",
        )
    else:
        return RemediationPlan(
            fault=fault,
            root_cause=(
                "Interface is in a line-protocol-down state. "
                "This is a physical layer issue: bad cable, unplugged cable, "
                "wrong cable type (straight-through vs crossover), "
                "SFP failure, or the remote device port is down."
            ),
            steps=[
                "1. Check physical cable — inspect for damage, verify it is seated",
                f"2. Verify the port on the remote device connected to {device}/{iface} is also up",
                "3. Try replacing the cable with a known-good cable",
                "4. If using SFP: reseat the module and check 'show interfaces transceiver'",
                f"5. If cable and remote end are fine: check speed/duplex mismatch with 'show interface {iface}'",
                "6. Try hard-coding speed and duplex on both ends if auto-negotiation is suspected",
            ],
            verify_commands=[
                f"show interface {iface}",
                f"show cdp neighbors {iface} detail",
            ],
            escalate_if=(
                "No change after cable replacement and remote-end check. "
                "Possible NIC/port hardware failure — replace hardware."
            ),
        )


def _plan_vlan_not_in_database(fault: Fault) -> RemediationPlan:
    device = fault.device
    vlan = fault.detail.get("vlan", "?")
    db_vlans = fault.detail.get("database_vlans", [])

    return RemediationPlan(
        fault=fault,
        root_cause=(
            f"VLAN {vlan} is referenced in port configuration but does not exist in the "
            f"VLAN database. This causes the port to go into an inactive state — "
            f"no frames for that VLAN will be forwarded."
        ),
        steps=[
            f"1. SSH into {device}",
            f"2. Verify current VLAN DB: show vlan brief",
            f"3. Confirm the VLAN should exist: if yes, add it:",
            f"   configure terminal",
            f"   vlan {vlan}",
            f"   name <VLAN-NAME>",
            f"   exit",
            f"4. If VTP is in use, verify the switch is not in transparent mode "
            f"   and is receiving VTP updates: show vtp status",
            f"5. If VTP client: confirm the VTP server has VLAN {vlan} configured",
        ],
        verify_commands=[
            f"show vlan brief",
            f"show vlan id {vlan}",
            f"show interfaces status",
        ],
        escalate_if=f"VLAN {vlan} disappears from database after being added — check VTP domain mismatch.",
        reference="Cisco: Understanding and Configuring VLANs",
    )


def _plan_trunk_vlan_pruned(fault: Fault) -> RemediationPlan:
    device = fault.device
    vlan = fault.detail.get("vlan", "?")
    link = fault.detail.get("link", "?")

    return RemediationPlan(
        fault=fault,
        root_cause=(
            f"VLAN {vlan} is not in the allowed VLAN list on one end of trunk {link}. "
            f"This is usually caused by a manual 'switchport trunk allowed vlan' command "
            f"that did not include all required VLANs, or a VTP pruning policy."
        ),
        steps=[
            f"1. On {device}: show interfaces trunk — identify the trunk port and its allowed VLANs",
            f"2. Add the missing VLAN to the trunk:",
            f"   configure terminal",
            f"   interface <trunk-interface>",
            f"   switchport trunk allowed vlan add {vlan}",
            f"   (Use 'add' — not 'switchport trunk allowed vlan {vlan}' which REPLACES the list)",
            f"3. Repeat on the remote end if needed",
            f"4. Verify VTP pruning is not the cause: show interfaces trunk | include {vlan}",
        ],
        verify_commands=[
            f"show interfaces trunk",
            f"show spanning-tree vlan {vlan}",
        ],
        escalate_if="VLAN still not passing after allowed-list update — check STP port state.",
    )


def _plan_native_vlan_mismatch(fault: Fault) -> RemediationPlan:
    return RemediationPlan(
        fault=fault,
        root_cause=(
            "Native VLAN mismatch on a 802.1Q trunk. Untagged frames sent on "
            "one side are interpreted as belonging to a different VLAN on the other side. "
            "This causes CDP/STP topology issues and is a security vulnerability "
            "(VLAN hopping attacks are possible when native VLAN is misconfigured)."
        ),
        steps=[
            "1. Identify native VLAN on both sides: show interfaces trunk",
            "2. Decide on a consistent native VLAN (best practice: use a dedicated unused VLAN, e.g. 99)",
            "3. Set native VLAN on both ends:",
            "   configure terminal",
            "   interface <trunk-interface>",
            "   switchport trunk native vlan 99",
            "4. Ensure VLAN 99 exists in the database on both switches",
            "5. Consider enabling 'vlan dot1q tag native' globally to tag all frames (eliminates native VLAN risk)",
        ],
        verify_commands=[
            "show interfaces trunk",
            "show cdp neighbors detail",
        ],
        escalate_if="Mismatch persists after configuration — verify the interface is actually a trunk (not access).",
    )


def _plan_subnet_mismatch(fault: Fault) -> RemediationPlan:
    device = fault.device
    expected = fault.detail.get("expected", "?")
    found = fault.detail.get("found", "?")
    vlan = fault.detail.get("vlan", "?")

    return RemediationPlan(
        fault=fault,
        root_cause=(
            f"{device} has an IP address in {found} but other devices on "
            f"VLAN {vlan} are in {expected}. The device cannot reach its default gateway "
            f"because it is in a different broadcast domain."
        ),
        steps=[
            f"1. Confirm the correct subnet for VLAN {vlan}: should be {expected}",
            f"2. On {device}, correct the IP address:",
            f"   If DHCP: release and renew — ipconfig /release && ipconfig /renew (Windows)",
            f"            or: dhclient -r && dhclient (Linux)",
            f"   If static: change the IP to an address in {expected}",
            f"              and set gateway to the .1 address in that subnet",
            f"3. Verify connectivity to gateway: ping <gateway-ip>",
        ],
        verify_commands=[
            "ipconfig /all   (Windows)",
            "ip addr show    (Linux)",
            f"ping <gateway of {expected}>",
        ],
        escalate_if="Correct IP assigned but still cannot reach gateway — check VLAN assignment on the switch port.",
    )


def _plan_default_route_missing(fault: Fault) -> RemediationPlan:
    device = fault.device
    return RemediationPlan(
        fault=fault,
        root_cause=(
            f"{device} has no default route. Traffic to unknown destinations "
            f"(i.e. the internet) will be dropped."
        ),
        steps=[
            f"1. Determine the upstream gateway IP (ISP-provided or OSPF-learned)",
            f"2. Configure static default route:",
            f"   configure terminal",
            f"   ip route 0.0.0.0 0.0.0.0 <next-hop-ip>",
            f"   (Or redistribute into OSPF: default-information originate always)",
            f"3. If using OSPF, verify ISP is advertising a default route:",
            f"   show ip ospf database external",
        ],
        verify_commands=[
            "show ip route 0.0.0.0",
            "show ip route summary",
            "ping 8.8.8.8",
        ],
        escalate_if="Default route configured but pings to internet fail — check NAT and WAN interface status.",
    )


def _plan_ospf_down(fault: Fault) -> RemediationPlan:
    device = fault.device
    neighbor = fault.detail.get("neighbor_id", "?")
    iface = fault.detail.get("interface", "?")
    state = fault.detail.get("state", "DOWN")

    return RemediationPlan(
        fault=fault,
        root_cause=(
            f"OSPF neighbor {neighbor} is in {state} state. "
            f"Common causes: Hello/dead timer mismatch, area mismatch, "
            f"authentication mismatch, MTU mismatch, or the interface is down."
        ),
        steps=[
            f"1. Verify interface {iface} is up: show interface {iface}",
            f"2. Check OSPF configuration: show run | section router ospf",
            f"3. Check Hello/dead timers match on both sides:",
            f"   show ip ospf interface {iface}",
            f"   (Default: Hello 10s, Dead 40s — must match exactly)",
            f"4. Verify same OSPF area on both ends",
            f"5. Check for authentication: show ip ospf interface | include auth",
            f"6. Check MTU: mismatched MTU keeps OSPF in EXSTART/EXCHANGE",
            f"   show interface {iface} | include MTU",
            f"   Fix: ip ospf mtu-ignore on the interface (or correct the MTU)",
            f"7. If still failing: debug ip ospf adj — check for specific rejection reason",
        ],
        verify_commands=[
            "show ip ospf neighbor",
            f"show ip ospf interface {iface}",
            "show ip route ospf",
        ],
        escalate_if="Neighbor reaches EXSTART but stays there — almost always an MTU mismatch.",
    )


def _plan_dhcp_exhausted(fault: Fault) -> RemediationPlan:
    device = fault.device
    pool = fault.detail.get("pool", "?")
    util = fault.detail.get("utilisation", 1.0)

    return RemediationPlan(
        fault=fault,
        root_cause=(
            f"DHCP pool '{pool}' is {util*100:.0f}% full. "
            f"New clients will receive APIPA addresses (169.254.x.x) "
            f"and will not be able to communicate on the network."
        ),
        steps=[
            f"1. Check for lease leaks: show ip dhcp binding — look for expired leases",
            f"2. Clear stale bindings: clear ip dhcp binding *  (caution: disconnects all DHCP clients)",
            f"3. Expand the pool if legitimate growth:",
            f"   configure terminal",
            f"   ip dhcp pool {pool}",
            f"   network <network> <mask>  ← can extend to a larger /23 etc.",
            f"   Alternatively: reduce excluded addresses with no ip dhcp excluded-address",
            f"4. If rogues are suspected: show ip dhcp binding | count — compare to expected device count",
            f"5. Long-term: implement DHCP snooping to prevent rogue DHCP servers from exhausting the pool",
        ],
        verify_commands=[
            "show ip dhcp pool",
            "show ip dhcp binding",
            "show ip dhcp conflict",
        ],
        escalate_if="Pool exhausted immediately after clearing — likely a DHCP snooping / rogue device issue.",
    )


def _plan_nat_misconfigured(fault: Fault) -> RemediationPlan:
    device = fault.device
    return RemediationPlan(
        fault=fault,
        root_cause=(
            "NAT (PAT/overload) is misconfigured on the router. "
            "Internal hosts can reach the local network but not the internet — "
            "their private IPs are not being translated to the WAN IP."
        ),
        steps=[
            f"1. Check current NAT config: show run | include ip nat",
            f"2. Verify the ACL referenced by NAT exists: show access-lists",
            f"3. Verify ip nat inside is set on LAN-facing interfaces",
            f"4. Verify ip nat outside is set on WAN interface (Gi0/0)",
            f"5. Full working config example:",
            f"   ip access-list standard NAT-PAT",
            f"   permit 192.168.0.0 0.0.255.255",
            f"   !",
            f"   interface Gi0/1",
            f"   ip nat inside",
            f"   !",
            f"   interface Gi0/0",
            f"   ip nat outside",
            f"   !",
            f"   ip nat inside source list NAT-PAT interface Gi0/0 overload",
            f"6. Test: debug ip nat — send a ping from an internal host",
        ],
        verify_commands=[
            "show ip nat translations",
            "show ip nat statistics",
            "debug ip nat  (then ping from internal host, then undebug all)",
        ],
        escalate_if="Translations not created despite correct config — check WAN interface has a public IP.",
    )


def _plan_acl_blocks_all(fault: Fault) -> RemediationPlan:
    device = fault.device
    acl = fault.detail.get("acl", "?")
    return RemediationPlan(
        fault=fault,
        root_cause=(
            f"ACL '{acl}' has no explicit permit statement. "
            f"Cisco IOS has an implicit 'deny any any' at the end of every ACL — "
            f"without a permit, all traffic matched by this ACL is silently dropped."
        ),
        steps=[
            f"1. Review the ACL: show access-lists {acl}",
            f"2. Determine what traffic should be permitted",
            f"3. Add an explicit permit at the end:",
            f"   ip access-list extended {acl}",
            f"   permit ip any any",
            f"4. Verify ACL is applied in the correct direction (in/out):",
            f"   show ip interface | include {acl}",
            f"5. Add a remark explaining each deny rule:",
            f"   remark Block guest to staff",
            f"   deny ip 192.168.30.0 0.0.0.255 192.168.20.0 0.0.0.255",
            f"   remark Permit everything else",
            f"   permit ip any any",
        ],
        verify_commands=[
            f"show access-lists {acl}",
            f"show ip interface | include access list",
        ],
        escalate_if="Traffic still blocked after adding permit — check if ACL is applied in wrong direction.",
    )


_HANDLERS = {
    FaultCode.INTERFACE_DOWN:        _plan_interface_down,
    FaultCode.VLAN_NOT_IN_DATABASE:  _plan_vlan_not_in_database,
    FaultCode.TRUNK_VLAN_PRUNED:     _plan_trunk_vlan_pruned,
    FaultCode.NATIVE_VLAN_MISMATCH:  _plan_native_vlan_mismatch,
    FaultCode.IP_SUBNET_MISMATCH:    _plan_subnet_mismatch,
    FaultCode.MISSING_DEFAULT_ROUTE: _plan_default_route_missing,
    FaultCode.OSPF_NEIGHBOR_DOWN:    _plan_ospf_down,
    FaultCode.DHCP_POOL_EXHAUSTED:   _plan_dhcp_exhausted,
    FaultCode.NAT_MISCONFIGURED:     _plan_nat_misconfigured,
    FaultCode.ACL_BLOCKING_TRAFFIC:  _plan_acl_blocks_all,
}


def remediate(fault: Fault) -> RemediationPlan:
    handler = _HANDLERS.get(fault.code)
    if handler:
        return handler(fault)
    return RemediationPlan(
        fault=fault,
        root_cause=f"No specific remediation available for {fault.code.name}",
        steps=["Consult network documentation and Cisco TAC"],
        verify_commands=[],
    )
