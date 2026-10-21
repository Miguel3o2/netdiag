# NetDiag — Network Troubleshooting Automation Tool

A Python-based diagnostic engine for a small office network, paired with a Cisco Packet Tracer topology. Detects faults across OSI Layers 1–3, generates structured remediation plans with real IOS commands, and supports 10 fault injection scenarios for training and demo use.

---

## Network Topology

```
Internet
    │
  ISP (203.0.113.1/30)
    │ OSPF area 0
  R1 (203.0.113.2/30)          ISR 4321
    │ Gi0/1 — 802.1Q trunk
  SW-CORE                       Catalyst 2960 (VTP server, STP root)
    │ Gi0/2 — 802.1Q trunk    │ Fa0/1
  SW-ACCESS                   SRV-DHCP (VLAN 10 · 192.168.10.10)
    │
    ├── Fa0/1 → PC-STAFF1  (VLAN 20 · 192.168.20.101)
    ├── Fa0/2 → PC-STAFF2  (VLAN 20 · 192.168.20.102)
    ├── Fa0/3 → PC-GUEST1  (VLAN 30 · 192.168.30.101)
    └── Fa0/4 → PC-MGMT    (VLAN 10 · 192.168.10.50)

VLANs:   10=Management  20=Staff  30=Guest  99=Native
Routing: OSPF area 0 (R1↔ISP), inter-VLAN on R1 sub-interfaces (router-on-a-stick)
DHCP:    R1 serves POOL-STAFF (VLAN 20) and POOL-GUEST (VLAN 30)
NAT:     PAT overload on Gi0/0 (WAN), ACL NAT-PAT
ACL:     GUEST-RESTRICT — blocks VLAN 30 → VLAN 20, permits all else
```

---

## Diagnostic Checks

The engine runs 10 checks bottom-up through the OSI stack:

| Check | Layer | What it detects |
|---|---|---|
| `check_l1_interfaces` | L1 | Admin-down or line-down interfaces |
| `check_l2_vlan_database` | L2 | VLAN referenced but not in database — port goes inactive |
| `check_l2_trunk_vlan_mismatch` | L2 | VLAN allowed on one trunk end but pruned on the other |
| `check_l2_native_vlan` | L2 | Native VLAN mismatch — VLAN hopping risk |
| `check_l3_subnet_consistency` | L3 | Devices on same VLAN with IPs in different subnets |
| `check_l3_default_route` | L3 | Router missing a default route |
| `check_l3_ospf_neighbors` | L3 | OSPF neighbor not in FULL state |
| `check_l3_dhcp_pools` | L3 | Pool above 90% utilisation or exhausted |
| `check_l3_nat` | L3 | NAT misconfigured — missing ACL, inside/outside not set |
| `check_l3_acl_deny_all` | L3 | ACL with no permit — implicit deny drops all traffic |

---

## Usage

```bash
# Verify baseline topology is healthy
python cli.py check

# Check with verbose fault details
python cli.py check --verbose

# Inject a fault and show what breaks
python cli.py fault ospf-down

# Inject a fault and show full remediation steps
python cli.py fault nat-broken --remediate

# Export to JSON for ticketing/automation integration
python cli.py fault dhcp-exhausted --remediate --json --out ticket.json

# List all fault scenarios
python cli.py scenarios

# Print topology summary
python cli.py topology
```

---

## Fault Scenarios

| Scenario | Layer | Description |
|---|---|---|
| `trunk-down` | L1 | Physical trunk between SW-CORE and SW-ACCESS goes down |
| `vlan-missing` | L2 | VLAN 30 deleted from SW-ACCESS — guest devices unreachable |
| `vlan-pruned` | L2 | VLAN 20 removed from trunk allowed list — staff lose internet |
| `native-vlan-mismatch` | L2 | Native VLAN 99 missing from one trunk end |
| `ospf-down` | L3 | OSPF neighbor to ISP goes DOWN — no internet routing |
| `dhcp-exhausted` | L3 | Staff DHCP pool full — new devices get APIPA |
| `nat-broken` | L3 | NAT ACL deleted — all internet access fails |
| `subnet-mismatch` | L3 | PC-STAFF1 IP in wrong subnet — can't reach gateway |
| `acl-blocks-all` | L3 | GUEST-RESTRICT missing permit-any — all guest traffic dropped |
| `multi-fault` | L1+L3 | Trunk down + OSPF down — triage exercise |

---

## Project Structure

```
netdiag/
├── cli.py                          # Operator entry point
├── configs/
│   ├── R1.ios                      # IOS config — paste into Packet Tracer
│   ├── SW-CORE.ios
│   └── SW-ACCESS.ios
├── src/
│   ├── models.py                   # All dataclasses: Device, Interface, Fault, etc.
│   ├── topology/
│   │   └── small_office.py         # Topology definition (mirrors PT file)
│   ├── diagnostics/
│   │   ├── engine.py               # 10 diagnostic check functions
│   │   └── fault_injector.py       # 10 fault scenarios for demo/testing
│   ├── remediation/
│   │   └── engine.py               # FaultCode → remediation plan + IOS commands
│   └── reporting/
│       └── report.py               # Terminal (colour) + JSON output
└── tests/
    └── test_diagnostics.py         # 13 tests, all passing, no dependencies
```

---

## Design Principles

**Pure functions.** Every diagnostic check is `Topology → list[Fault]`. No side effects, no global state. New checks are registered with a single `@_check` decorator.

**Topology is data.** The network is defined as plain Python dataclasses — not strings, not YAML, not a database. This means it is type-checked, refactorable, and testable without mocking anything.

**Faults carry their own remediation context.** Each `Fault` includes a `detail` dict with the specific values that caused it (wrong subnet, missing VLAN ID, etc.). The remediation engine uses this to generate commands that reference the actual device and interface names from the fault.

**No external dependencies.** Runs on Python 3.10+ stdlib. The only optional dependency is pytest.

---

## Packet Tracer Setup

1. Open Cisco Packet Tracer
2. Place: 1× ISR 4321 (R1), 2× Catalyst 2960 (SW-CORE, SW-ACCESS), 1× Server, 4× PC
3. Cable as shown in the topology diagram above
4. On each device: click → CLI → paste the corresponding `.ios` config from `configs/`
5. The Python tool models this exact topology — faults injected in the tool correspond to the config changes described in each scenario

---

## Interview Points

**"What makes this different from just writing ping scripts?"**
> It reasons about *why* something is broken, not just *that* it is broken. A ping script tells you a host is unreachable. This tool tells you that VLAN 20 is pruned off the trunk between SW-CORE and R1, gives you the exact `switchport trunk allowed vlan add 20` command, and tells you to verify with `show interfaces trunk`. Those are different things.

**"How would you extend this to a real network?"**
> Replace the topology dataclass with a Netmiko/NAPALM collector that SSHs into real devices and runs `show` commands — `show interface`, `show vlan brief`, `show ip ospf neighbor`, `show ip dhcp pool`. Parse the output into the same dataclass structure. The diagnostic engine runs unchanged. The topology definition is the only layer that changes.

**"What does this have to do with ICT infrastructure?"**
> Every device in this topology is standard small office ICT — managed switches, a gateway router, DHCP and DNS services, internet uplink. The same faults (trunk misconfiguration, DHCP exhaustion, OSPF failure) happen in real deployments daily. Automating the diagnostic layer means a Level 1 engineer gets a structured remediation plan instead of starting from scratch.
