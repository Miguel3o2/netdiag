

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional




class DeviceRole(Enum):
    ROUTER  = "router"
    SWITCH  = "switch"
    SERVER  = "server"
    HOST    = "host"


class InterfaceStatus(Enum):
    UP      = "up"
    DOWN    = "down"
    ADMIN   = "admin-down"


class OSILayer(Enum):
    L1_PHYSICAL   = 1
    L2_DATALINK   = 2
    L3_NETWORK    = 3
    L4_TRANSPORT  = 4
    L7_APPLICATION= 7


class Severity(Enum):
    CRITICAL = "critical"
    HIGH     = "high"
    MEDIUM   = "medium"
    LOW      = "low"


class FaultCode(Enum):
    INTERFACE_DOWN          = auto()
    VLAN_NOT_IN_DATABASE    = auto()
    TRUNK_VLAN_PRUNED       = auto()
    STP_BLOCKING            = auto()
    NATIVE_VLAN_MISMATCH    = auto()
    IP_SUBNET_MISMATCH      = auto()
    MISSING_DEFAULT_ROUTE   = auto()
    OSPF_NEIGHBOR_DOWN      = auto()
    DHCP_POOL_EXHAUSTED     = auto()
    ACL_BLOCKING_TRAFFIC    = auto()
    NAT_MISCONFIGURED       = auto()
    DNS_UNREACHABLE         = auto()




@dataclass
class Interface:
    name:      str
    status:    InterfaceStatus  = InterfaceStatus.UP
    ip:        Optional[str]    = None
    vlan:      Optional[int]    = None
    trunk:     bool             = False
    allowed_vlans: list[int]    = field(default_factory=list)
    description: str            = ""

    @property
    def is_routed(self) -> bool:
        return self.ip is not None

    @property
    def subnet(self) -> Optional[str]:
        if not self.ip:
            return None
        import ipaddress
        return str(ipaddress.ip_interface(self.ip).network)


@dataclass
class VLANEntry:
    vlan_id:   int
    name:      str
    active:    bool = True


@dataclass
class OSPFNeighbor:
    neighbor_id:  str
    interface:    str
    state:        str


@dataclass
class DHCPPool:
    name:        str
    network:     str
    gateway:     str
    dns:         str
    excluded:    list[str] = field(default_factory=list)
    leases_used: int = 0
    pool_size:   int = 0

    @property
    def utilisation(self) -> float:
        if self.pool_size == 0:
            return 0.0
        return self.leases_used / self.pool_size


@dataclass
class ACLEntry:
    sequence:  int
    action:    str
    protocol:  str
    src:       str
    dst:       str
    remark:    str = ""


@dataclass
class NATEntry:
    inside_interface:  str
    outside_interface: str
    acl_name:          str
    overload:          bool = True


@dataclass
class Device:
    hostname:    str
    role:        DeviceRole
    interfaces:  dict[str, Interface] = field(default_factory=dict)
    vlans:       dict[int, VLANEntry] = field(default_factory=dict)
    ospf_neighbors: list[OSPFNeighbor] = field(default_factory=list)
    dhcp_pools:  list[DHCPPool]       = field(default_factory=list)
    acls:        dict[str, list[ACLEntry]] = field(default_factory=dict)
    nat:         Optional[NATEntry]   = None
    default_route: Optional[str]      = None

    def get_interface(self, name: str) -> Optional[Interface]:
        for key, iface in self.interfaces.items():
            if key == name or _normalise_iface(key) == _normalise_iface(name):
                return iface
        return None


def _normalise_iface(name: str) -> str:
    replacements = [
        ("GigabitEthernet", "Gi"),
        ("FastEthernet",    "Fa"),
        ("Serial",          "Se"),
        ("Loopback",        "Lo"),
        ("Vlan",            "Vl"),
    ]
    n = name
    for full, short in replacements:
        n = n.replace(full, short)
    return n.lower().replace(" ", "")




@dataclass
class Link:
    device_a:    str
    interface_a: str
    device_b:    str
    interface_b: str


@dataclass
class Topology:
    name:    str
    devices: dict[str, Device] = field(default_factory=dict)
    links:   list[Link]        = field(default_factory=list)

    def get_device(self, hostname: str) -> Optional[Device]:
        return self.devices.get(hostname)

    def links_for(self, hostname: str) -> list[Link]:
        return [l for l in self.links
                if l.device_a == hostname or l.device_b == hostname]

    def neighbor_of(self, hostname: str, via_interface: str) -> Optional[tuple[str, str]]:
        norm = _normalise_iface(via_interface)
        for link in self.links:
            if link.device_a == hostname and _normalise_iface(link.interface_a) == norm:
                return link.device_b, link.interface_b
            if link.device_b == hostname and _normalise_iface(link.interface_b) == norm:
                return link.device_a, link.interface_a
        return None




@dataclass
class Fault:
    code:        FaultCode
    layer:       OSILayer
    severity:    Severity
    device:      str
    context:     str
    detail:      dict         = field(default_factory=dict)


@dataclass
class DiagnosticReport:
    topology_name: str
    faults:        list[Fault]    = field(default_factory=list)
    checks_run:    int            = 0
    checks_passed: int            = 0

    @property
    def checks_failed(self) -> int:
        return self.checks_run - self.checks_passed

    @property
    def critical_count(self) -> int:
        return sum(1 for f in self.faults if f.severity == Severity.CRITICAL)

    @property
    def is_healthy(self) -> bool:
        return len(self.faults) == 0
