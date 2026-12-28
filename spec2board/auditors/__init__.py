"""可插拔规则审计器集合。"""

from .base import BaseAuditor
from .bom_audit import BomAuditor
from .connectivity import ConnectivityAuditor
from .firmware_audit import FirmwareAuditor
from .pcb_stub import PcbAuditorStub
from .project_audit import ProjectAuditor
from .spec_lint import SpecLintAuditor
from .supply_chain import SupplyChainAuditor


def default_auditors() -> list[BaseAuditor]:
    """返回默认执行顺序的审计器流水线（先审任务书自身，再审电路/BOM/固件/供应链）。"""
    return [
        SpecLintAuditor(),
        ConnectivityAuditor(),
        BomAuditor(),
        ProjectAuditor(),
        FirmwareAuditor(),
        PcbAuditorStub(),
        SupplyChainAuditor(),
    ]


__all__ = [
    "BaseAuditor",
    "SpecLintAuditor",
    "ConnectivityAuditor",
    "BomAuditor",
    "ProjectAuditor",
    "FirmwareAuditor",
    "PcbAuditorStub",
    "SupplyChainAuditor",
    "default_auditors",
]
