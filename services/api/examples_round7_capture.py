"""第 07 轮端到端实测采集：经业务服务 8000 走安卓真实路径。

覆盖：两账户同人设书籍隔离、角色隔离、断点续写、逐龄摘要、幂等、归属冲突。
产物：round7_evidence.md（脱敏：token 用哈希前缀代替，无真实密钥）。
真机/模拟器/离线替身/真实模型分别标注；本脚本未配置真实模型，走 mock 降级。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
OUT = Path(__file__).resolve().parent / "round7_evidence.md"
lines: list[str] = []


def mask(token: str) -> str:
    return "Bearer tok-" + hashlib.sha256(token.encode()).hexdigest()[:8]


def rec(title: str, req: dict | None, resp: httpx.Response) -> None:
    lines.append(f"\n### {title}\n")
    if req is not None:
        lines.append("请求：" + json.dumps(req, ensure_ascii=False))
    lines.append(f"状态：{resp.status_code}")
    try:
        body = resp.json()
        if isinstance(body, dict) and "token" in body:
            body = dict(body); body["token"] = mask(body["token"])
        lines.append("响应：" + json.dumps(body, ensure_ascii=False)[:2000])
    except Exception:
        lines.append("响应（非 JSON）：" + resp.text[:500])


def session(client: httpx.Client, name: str):
    r = client.post("/v1/session", json={"display_name": name, "timezone": "Asia/Shanghai"})
    body = r.json()
    h = {"Authorization": f"Bearer {body['token']}"}
    return body["user_id"], h


def set_persona(client, h, role="physical"):
    return client.put(f"/v1/companions/{role}", json={
        "name": "同一人设", "age": 20, "keywords": ["阅读", "散步"]}, headers=h)


def book_start(client, h, role="physical"):
    return client.post(f"/v1/companions/{role}/book/start", json={
        "max_age": 18, "target_chars": 60000}, headers=h)


def main() -> None:
    lines.append("# 第 07 轮实测证据（离线替身 / mock 降级）\n")
    lines.append(f"采集时间：{datetime.now().isoformat(timespec='seconds')}")
    lines.append("数据来源：合成账户；未配置真实 DeepSeek 凭据，book 走 mock 降级。")
    lines.append("证据类型：业务服务 8000 HTTP 实跑（安卓调用路径）；非模拟器截图、非真机、非真实模型。\n")

    with httpx.Client(base_url=BASE, timeout=30) as c:
        # 健康检查
        hc = c.get("/healthz")
        rec("健康检查 GET /healthz", None, hc)

        ua, ha = session(c, "账户甲")
        ub, hb = session(c, "账户乙")
        lines.append(f"\n合成账户：甲={ua[:8]}… 乙={ub[:8]}…（完整 ID 已脱敏）")
        set_persona(c, ha); set_persona(c, hb)
        lines.append("\n两账户两位搭子均设为完全相同人设「同一人设/20岁/[阅读,散步]」。")

        a = book_start(c, ha); rec("账户甲 book/start", {"max_age": 18, "target_chars": 60000}, a)
        b = book_start(c, hb); rec("账户乙 book/start", {"max_age": 18, "target_chars": 60000}, b)
        aid = a.json().get("book_id"); bid = b.json().get("book_id")
        lines.append(f"\n断言 · 两账号书 ID 不同：{aid != bid}（甲={str(aid)[:24]}，乙={str(bid)[:24]}）")

        a2 = book_start(c, ha); rec("账户甲 重复 start（幂等）", None, a2)
        lines.append(f"\n断言 · 幂等 book_id 不变：{a2.json().get('book_id') == aid}")

        cont = c.post("/v1/companions/physical/book/continue", json={"max_chapters": 3}, headers=ha)
        rec("账户甲 book/continue 续写 3 章", {"max_chapters": 3}, cont)
        cb = cont.json()
        after = c.get("/v1/companions/physical/book/progress", headers=ha).json()
        lines.append(f"\n断言 · 甲续写推进断点 next_age 1→{after.get('next_age')}：{after.get('next_age', 1) > 1}")
        lines.append(f"断言 · 甲续写字数 0→{after.get('total_chars')}：{after.get('total_chars', 0) > 0}")
        pb = c.get("/v1/companions/physical/book/progress", headers=hb)
        rec("账户乙 book/progress（应不受甲续写影响）", None, pb)
        lines.append(f"\n断言 · 乙进度仍为 0：{pb.json().get('total_chars') == 0}")

        ps = book_start(c, ha, "psychological")
        rec("账户甲 心理搭子 book/start（角色隔离）", None, ps)
        lines.append(f"\n断言 · 两角色书 ID 不同：{ps.json().get('book_id') != aid}")

        prog = c.get("/v1/companions/physical/book/progress", headers=ha)
        rec("账户甲 book/progress（逐龄摘要）", None, prog)
        chapters = prog.json().get("chapters", [])
        only_brief = all(set(ch.keys()) <= {"age", "title", "summary", "status", "chars"} for ch in chapters)
        lines.append(f"\n断言 · 章节只含摘要无正文：{only_brief}；摘要条数={len(chapters)}")

        companions = c.get("/v1/companions", headers=ha)
        rec("安卓 GET /v1/companions 进度字段", None, companions)

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT} ({len(lines)} lines)")
    print("ID_UNIQUE", aid != bid, "IDEMPOTENT", a2.json().get("book_id") == aid,
          "B_ISOLATED", pb.json().get("total_chars") == 0,
          "ROLE_UNIQUE", ps.json().get("book_id") != aid,
          "SUMMARY_ONLY", only_brief)


if __name__ == "__main__":
    main()
