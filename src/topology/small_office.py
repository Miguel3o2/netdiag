

from src.models import (
    Device, DeviceRole, Interface, InterfaceStatus,
    VLANEntry, OSPFNeighbor, DHCPPool, ACLEntry, NATEntry,
    Link, Topology,
)


def build() -> Topology:
    topo = Topology(name="small-office")

    r1 = Device(
        hostname="R1",
        role=DeviceRole.ROUTER,
        default_route="0.0.0.0/0 via 203.0.113.1",
    )

    r1.interfaces = {
        "Gi0/0": Interface(
            name="Gi0/0", status=InterfaceStatus.UP,
            ip="203.0.113.2/30",
            description="WAN — uplink to ISP",
        ),
        "Gi0/0.10": Interface(
            name="Gi0/0.10", status=InterfaceStatus.UP,
            ip="192.168.10.1/24", vlan=10,
            description="Sub-if VLAN 10 Management",
        ),
        "Gi0/0.20": Interface(
            name="Gi0/0.20", status=InterfaceStatus.UP,
            ip="192.168.20.1/24", vlan=20,
            description="Sub-if VLAN 20 Staff",
        ),
        "Gi0/0.30": Interface(
            name="Gi0/0.30", status=InterfaceStatus.UP,
            ip="192.168.30.1/24", vlan=30,
            description="Sub-if VLAN 30 Guest",
        ),
        "Gi0/1": Interface(
            name="Gi0/1", status=InterfaceStatus.UP,
            ip=None, trunk=True,
            allowed_vlans=[10, 20, 30, 99],
            description="Trunk to SW-CORE",
        ),
    }

    r1.ospf_neighbors = [
        OSPFNeighbor(neighbor_id="203.0.113.1", interface="Gi0/0", state="FULL"),
    ]

    r1.acls = {
        "GUEST-RESTRICT": [
            ACLEntry(10,  "deny",   "ip", "192.168.30.0 0.0.0.255", "192.168.20.0 0.0.0.255",
                     remark="Block guest → staff"),
            ACLEntry(20,  "permit", "ip", "any", "any"),
        ],
        "NAT-PAT": [
            ACLEntry(10, "permit", "ip", "192.168.0.0 0.0.255.255", "any"),
        ],
    }

    r1.nat = NATEntry(
        inside_interface="Gi0/1",
        outside_interface="Gi0/0",
        acl_name="NAT-PAT",
        overload=True,
    )

    topo.devices["R1"] = r1

    sw_core = Device(
        hostname="SW-CORE",
        role=DeviceRole.SWITCH,
    )

    sw_core.vlans = {
        10: VLANEntry(10, "MGMT",  active=True),
        20: VLANEntry(20, "STAFF", active=True),
        30: VLANEntry(30, "GUEST", active=True),
        99: VLANEntry(99, "NATIVE", active=True),
    }

    sw_core.interfaces = {
        "Gi0/1": Interface(
            name="Gi0/1", status=InterfaceStatus.UP,
            trunk=True, allowed_vlans=[10, 20, 30, 99],
            description="Trunk to R1",
        ),
        "Gi0/2": Interface(
            name="Gi0/2", status=InterfaceStatus.UP,
            trunk=True, allowed_vlans=[10, 20, 30, 99],
            description="Trunk to SW-ACCESS",
        ),
        "Fa0/1": Interface(
            name="Fa0/1", status=InterfaceStatus.UP,
            vlan=10, description="SRV-DHCP",
        ),
        "Vlan10": Interface(
            name="Vlan10", status=InterfaceStatus.UP,
            ip="192.168.10.2/24", description="Management SVI",
        ),
    }

    topo.devices["SW-CORE"] = sw_core

    sw_access = Device(
        hostname="SW-ACCESS",
        role=DeviceRole.SWITCH,
    )

    sw_access.vlans = {
        10: VLANEntry(10, "MGMT",  active=True),
        20: VLANEntry(20, "STAFF", active=True),
        30: VLANEntry(30, "GUEST", active=True),
        99: VLANEntry(99, "NATIVE", active=True),
    }

    sw_access.interfaces = {
        "Gi0/1": Interface(
            name="Gi0/1", status=InterfaceStatus.UP,
            trunk=True, allowed_vlans=[10, 20, 30, 99],
            description="Trunk to SW-CORE",
        ),
        "Fa0/1": Interface(
            name="Fa0/1", status=InterfaceStatus.UP,
            vlan=20, description="PC-STAFF1",
        ),
        "Fa0/2": Interface(
            name="Fa0/2", status=InterfaceStatus.UP,
            vlan=20, description="PC-STAFF2",
        ),
        "Fa0/3": Interface(
            name="Fa0/3", status=InterfaceStatus.UP,
            vlan=30, description="PC-GUEST1",
        ),
        "Fa0/4": Interface(
            name="Fa0/4", status=InterfaceStatus.UP,
            vlan=10, description="PC-MGMT",
        ),
    }

    topo.devices["SW-ACCESS"] = sw_access

    for hostname, ip, vlan, desc in [
        ("SRV-DHCP",  "192.168.10.10/24", 10, "DHCP+DNS server"),
        ("PC-STAFF1", "192.168.20.101/24", 20, "Staff workstation 1"),
        ("PC-STAFF2", "192.168.20.102/24", 20, "Staff workstation 2"),
        ("PC-GUEST1", "192.168.30.101/24", 30, "Guest laptop"),
        ("PC-MGMT",   "192.168.10.50/24",  10, "Management workstation"),
    ]:
        dev = Device(hostname=hostname, role=DeviceRole.HOST)
        dev.interfaces["Fa0"] = Interface(
            name="Fa0", status=InterfaceStatus.UP,
            ip=ip, vlan=vlan, description=desc,
        )
        topo.devices[hostname] = dev

    r1.dhcp_pools = [
        DHCPPool(
            name="POOL-STAFF",
            network="192.168.20.0/24",
            gateway="192.168.20.1",
            dns="192.168.10.10",
            excluded=["192.168.20.1", "192.168.20.100"],
            leases_used=35,
            pool_size=152,
        ),
        DHCPPool(
            name="POOL-GUEST",
            network="192.168.30.0/24",
            gateway="192.168.30.1",
            dns="8.8.8.8",
            excluded=["192.168.30.1"],
            leases_used=48,
            pool_size=253,
        ),
    ]

    topo.links = [
        Link("R1",        "Gi0/1",  "SW-CORE",   "Gi0/1"),
        Link("SW-CORE",   "Gi0/2",  "SW-ACCESS", "Gi0/1"),
        Link("SW-CORE",   "Fa0/1",  "SRV-DHCP",  "Fa0"),
        Link("SW-ACCESS", "Fa0/1",  "PC-STAFF1", "Fa0"),
        Link("SW-ACCESS", "Fa0/2",  "PC-STAFF2", "Fa0"),
        Link("SW-ACCESS", "Fa0/3",  "PC-GUEST1", "Fa0"),
        Link("SW-ACCESS", "Fa0/4",  "PC-MGMT",   "Fa0"),
    ]

    return topo
