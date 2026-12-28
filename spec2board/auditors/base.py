"""审计器统一基类。"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import AuditContext, Finding


class BaseAuditor(ABC):
    """所有规则检查器都继承此基类，实现统一的可插拔接口。"""

    name: str = "base"
    description: str = ""

    def is_applicable(self, ctx: AuditContext) -> bool:
        """判断当前上下文是否具备运行该审计器的输入数据。"""
        return True

    @abstractmethod
    def run(self, ctx: AuditContext) -> list[Finding]:
        """执行检查并返回结构化 Finding 列表。"""
