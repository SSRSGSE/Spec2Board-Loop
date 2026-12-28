"""可选联网供应链审计器：查询 LCSC 实时库存与 1+ 单价。"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from ..models import AuditContext, Finding, Severity
from .base import BaseAuditor


class SupplyChainAuditor(BaseAuditor):
    name = "supply_chain"
    description = "联网查询立创商城实时库存与参考单价（仅在 --online 模式启用）"

    def is_applicable(self, ctx: AuditContext) -> bool:
        return ctx.online and ctx.bom is not None

    def run(self, ctx: AuditContext) -> list[Finding]:
        assert ctx.bom is not None
        findings: list[Finding] = []
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
        }

        out_of_stock: list[str] = []
        fetch_errors: list[str] = []
        estimated_bom_usd = 0.0
        priced_rows = 0

        for row in ctx.bom.rows:
            code = row.supplier_part
            if not code:
                continue
            url = f"https://wmsc.lcsc.com/ftps/wm/product/detail?productCode={code}"
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=8) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                result = payload.get("result") or {}
                stock = result.get("stockNumber")
                price_list = result.get("productPriceList") or []
                p1 = next(
                    (p.get("productPrice") for p in price_list if p.get("ladder") == 1),
                    price_list[0].get("productPrice") if price_list else None,
                )
                if p1 is not None:
                    estimated_bom_usd += float(p1) * row.quantity
                    priced_rows += 1
                if stock is None or int(stock) <= 0:
                    out_of_stock.append(f"{code}({row.manufacturer_part})")
                    findings.append(
                        Finding(
                            rule_id="SUPPLY_OUT_OF_STOCK",
                            auditor=self.name,
                            severity=Severity.WARNING,
                            title=f"立创实时无现货或查无库存：{code} ({row.manufacturer_part})",
                            detail=f"受影响位号: {', '.join(row.designators)}，当前查询库存为 {stock}。",
                            targets=[code, *row.designators],
                            suggestion="下单前在立创/嘉立创库中替换为同参数现货料号，或改为自备料。",
                        )
                    )
            except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
                fetch_errors.append(f"{code}: {exc}")
            time.sleep(0.05)

        if fetch_errors:
            findings.append(
                Finding(
                    rule_id="SUPPLY_FETCH_INCOMPLETE",
                    auditor=self.name,
                    severity=Severity.INFO,
                    title=f"部分料号实时查询失败（{len(fetch_errors)} 条）",
                    detail="; ".join(fetch_errors[:5]),
                    targets=[],
                    suggestion="可稍后重试 --online 或在嘉立创下单页直接核对实时库存。",
                )
            )

        ctx.metrics["supply_chain"] = {
            "online_checked": True,
            "priced_rows": priced_rows,
            "total_rows": len(ctx.bom.rows),
            "out_of_stock_count": len(out_of_stock),
            "est_unit_bom_usd_1x": round(estimated_bom_usd, 2),
        }
        return findings
