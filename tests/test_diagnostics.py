
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.topology.small_office import build
from src.diagnostics import engine, fault_injector
from src.models import FaultCode, Severity, OSILayer


def _codes(report) -> set[FaultCode]:
    return {f.code for f in report.faults}


def test_clean_topology_is_healthy():
    report = engine.run(build())
    assert report.is_healthy, f"Expected 0 faults, got: {report.faults}"
    assert report.checks_passed == report.checks_run


def test_interface_down_physical():
    topo   = fault_injector.apply(build(), "trunk-down")
    report = engine.run(topo)
    assert FaultCode.INTERFACE_DOWN in _codes(report)
    fault  = next(f for f in report.faults if f.code == FaultCode.INTERFACE_DOWN)
    assert fault.severity == Severity.CRITICAL
    assert fault.layer    == OSILayer.L1_PHYSICAL
    assert fault.device   == "SW-CORE"


def test_vlan_not_in_database():
    topo   = fault_injector.apply(build(), "vlan-missing")
    report = engine.run(topo)
    assert FaultCode.VLAN_NOT_IN_DATABASE in _codes(report)
    fault  = next(f for f in report.faults if f.code == FaultCode.VLAN_NOT_IN_DATABASE)
    assert fault.layer  == OSILayer.L2_DATALINK
    assert fault.detail["vlan"] == 30


def test_trunk_vlan_pruned():
    topo   = fault_injector.apply(build(), "vlan-pruned")
    report = engine.run(topo)
    assert FaultCode.TRUNK_VLAN_PRUNED in _codes(report)
    fault  = next(f for f in report.faults if f.code == FaultCode.TRUNK_VLAN_PRUNED)
    assert fault.detail["vlan"] == 20


def test_native_vlan_mismatch():
    topo   = fault_injector.apply(build(), "native-vlan-mismatch")
    report = engine.run(topo)
    assert FaultCode.NATIVE_VLAN_MISMATCH in _codes(report)


def test_subnet_mismatch():
    topo   = fault_injector.apply(build(), "subnet-mismatch")
    report = engine.run(topo)
    assert FaultCode.IP_SUBNET_MISMATCH in _codes(report)
    fault  = next(f for f in report.faults if f.code == FaultCode.IP_SUBNET_MISMATCH)
    assert fault.device == "PC-STAFF1"
    assert fault.severity == Severity.CRITICAL


def test_ospf_neighbor_down():
    topo   = fault_injector.apply(build(), "ospf-down")
    report = engine.run(topo)
    assert FaultCode.OSPF_NEIGHBOR_DOWN in _codes(report)
    fault  = next(f for f in report.faults if f.code == FaultCode.OSPF_NEIGHBOR_DOWN)
    assert fault.severity == Severity.CRITICAL
    assert fault.detail["state"] == "DOWN"


def test_dhcp_pool_exhausted():
    topo   = fault_injector.apply(build(), "dhcp-exhausted")
    report = engine.run(topo)
    assert FaultCode.DHCP_POOL_EXHAUSTED in _codes(report)
    fault  = next(f for f in report.faults if f.code == FaultCode.DHCP_POOL_EXHAUSTED)
    assert fault.severity == Severity.CRITICAL


def test_nat_acl_missing():
    topo   = fault_injector.apply(build(), "nat-broken")
    report = engine.run(topo)
    assert FaultCode.NAT_MISCONFIGURED in _codes(report)


def test_acl_no_permit():
    topo   = fault_injector.apply(build(), "acl-blocks-all")
    report = engine.run(topo)
    assert FaultCode.ACL_BLOCKING_TRAFFIC in _codes(report)


def test_multi_fault_detects_all():
    topo   = fault_injector.apply(build(), "multi-fault")
    report = engine.run(topo)
    codes  = _codes(report)
    assert FaultCode.INTERFACE_DOWN   in codes
    assert FaultCode.OSPF_NEIGHBOR_DOWN in codes
    assert report.critical_count == 2


def test_faults_sorted_critical_first():
    topo   = fault_injector.apply(build(), "multi-fault")
    report = engine.run(topo)
    severities = [f.severity.value for f in report.faults]
    assert severities == sorted(
        severities,
        key=lambda s: {"critical": 0, "high": 1, "medium": 2, "low": 3}[s]
    )


def test_every_fault_has_remediation():
    from src.remediation import engine as rem
    for scenario_name in fault_injector.SCENARIOS:
        topo   = fault_injector.apply(build(), scenario_name)
        report = engine.run(topo)
        for fault in report.faults:
            plan = rem.remediate(fault)
            assert plan.steps,            f"No steps for {fault.code}"
            assert plan.verify_commands,  f"No verify commands for {fault.code}"
            assert plan.root_cause,       f"No root cause for {fault.code}"


if __name__ == "__main__":
    import traceback
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    passed = failed = 0
    for t in tests:
        try:
            t()
            print(f"  PASS {t.__name__}")
            passed += 1
        except Exception as e:
            print(f"  FAIL {t.__name__}: {e}")
            traceback.print_exc()
            failed += 1
    print(f"\n  {passed} passed, {failed} failed")
