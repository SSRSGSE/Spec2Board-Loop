"""可插拔规则审计器集合。"""

from .base import BaseAuditor
from .bom_audit import BomAuditor
from .connectivity import ConnectivityAuditor
from .firmware_audit import FirmwareAuditor
from .pcb_stub import PcbAuditorStub
from .project_audit import ProjectAuditor
from .supply_chain import SupplyChainAuditor


def default_auditors() -> list[BaseAuditor]:
    """返回默认执行顺序的审计器流水线。"""
    return [
        ConnectivityAuditor(),
        BomAuditor(),
        ProjectAuditor(),
        FirmwareAuditor(),
        PcbAuditorStub(),
        SupplyChainAuditor(),
    ]


__all__ = [
    "BaseAuditor",
    "ConnectivityAuditor",
    "BomAuditor",
    "ProjectAuditor",
    "FirmwareAuditor",
    "PcbAuditorStub",
    "SupplyChainAuditor",
    "default_auditors",
]
