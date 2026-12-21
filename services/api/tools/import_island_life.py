#!/usr/bin/env python3
"""R12-01 人生书导入工具（独立可验证的初始化入口）。

用法（在 services/api 作为工作目录时）：
    python tools/import_island_life.py \
        --manifest /path/to/manifest.json \
        --src-dir /path/to/原稿 \
        --nodes /path/to/居民节点草案.json \
        --revision v1

    python tools/import_island_life.py --status     # 查看初始化状态
    python tools/import_island_life.py --reset      # 仅重建本组表（测试/重建用）

安全：只读附件原稿目录；不联网、不调用模型、不上传原稿；不写完整记忆到交付包。
导入前按 manifest 核验 16 个 SHA-256、姓名、稳定编号与汉字数，全部通过才在单一事务写入，
校验失败整体回滚。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# 保证从 services/api 目录运行时可 import app
API_ROOT = Path(__file__).resolve().parent.parent
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app import store  # noqa: E402
from app.island_life import facade, importer, schema  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="R12-01 人生书导入工具")
    ap.add_argument("--manifest", help="manifest.json 路径")
    ap.add_argument("--src-dir", help="原稿目录")
    ap.add_argument("--nodes", help="居民节点草案.json 路径")
    ap.add_argument("--revision", default="v1")
    ap.add_argument("--version", default="v2-万字本")
    ap.add_argument("--status", action="store_true", help="打印初始化状态")
    ap.add_argument("--reset", action="store_true", help="重建本组表（清空后从零导入）")
    ap.add_argument("--out", help="把导入报告写入 JSON 文件")
    args = ap.parse_args()

    store.init_db()
    schema.initialize()

    if args.reset:
        schema.reset_all()
        print("[reset] r12_life_* 表已重建（其他组表未受影响）")

    if args.status:
        print(json.dumps(facade.init_status(), ensure_ascii=False, indent=2))
        return 0

    if not (args.manifest and args.src_dir and args.nodes):
        ap.error("需要 --manifest、--src-dir、--nodes（或使用 --status/--reset）")

    # 先核验再导入
    ok, report = importer.verify_manifest(args.manifest, args.src_dir)
    if not ok:
        print("[verify] FAILED — 以下文件校验不通过：")
        for r in report:
            if not (r["exists"] and r["sha_ok"] and r["han"] == r["han_expected"]):
                print("  ", json.dumps(r, ensure_ascii=False))
        print("[verify] 整体回滚，未写入任何数据。")
        return 2

    print(f"[verify] OK — 16 份原稿 SHA-256/汉字数全部一致，共 {sum(r['han'] for r in report)} 汉字")
    result = importer.import_all(
        manifest_path=args.manifest, src_dir=args.src_dir,
        nodes_path=args.nodes, revision=args.revision, version=args.version,
    )
    print(json.dumps({k: v for k, v in result.items() if k != "verification"}, ensure_ascii=False, indent=2))
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[out] 报告写入 {args.out}")
    return 0 if result.get("ok") else 3


if __name__ == "__main__":
    raise SystemExit(main())
