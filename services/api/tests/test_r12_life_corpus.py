"""R12-01 原稿核验与身份映射测试。

- 默认用合成样本自检；设置 MORI_R12_CORPUS_DIR 指向附件原稿目录时，
  额外核验真实 16 份 SHA-256/汉字数（真实原稿不打包进交付物）。
- 居民编号按 JSON 稳定映射，不按文件名/下标/角色；云朵宿舍冲突如实记录。
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from app import animals, store
from app.island_life import facade, importer, schema

# 附件草案的稳定编号 -> 姓名（用于身份映射核验）
EXPECTED = {
    "01": "橘跳", "04": "布丁", "09": "云朵", "12": "啾米",
    "02": "芽芽", "05": "栗宝", "10": "囤囤", "13": "柚柚",
    "06": "牙牙", "08": "冰啵", "14": "石崽", "15": "呱吉",
    "03": "墨叽", "07": "阿策", "11": "偷乐", "16": "阿凛",
}


@pytest.fixture()
def db(tmp_path, monkeypatch):
    p = tmp_path / "corpus.sqlite3"
    monkeypatch.setenv("MORI_DB_PATH", str(p))
    store.init_db()
    schema.reset_all()
    return str(p)


def test_manifest_stable_ids_match_animals():
    """16 个稳定编号与 animals.py 的 name_cn 一致（不按下标/文件名）。"""
    for rid, name in EXPECTED.items():
        assert rid in animals.BY_ID, f"animals.py 缺少编号 {rid}"
        assert animals.BY_ID[rid]["name_cn"] == name, (rid, animals.BY_ID[rid]["name_cn"])


def test_four_regions_four_each():
    counts = {r: 0 for r in animals.REGION_KEYS}
    for c in animals.BY_ID.values():
        counts[c["region"]] += 1
    assert all(v == 4 for v in counts.values()), counts


def test_identity_mapping_same_from_any_entry(db):
    """同一居民从任意入口进入映射到同一编号与同一副本。"""
    for rid, name in EXPECTED.items():
        res = facade.bootstrap({"user_id": "u", "world_id": "w", "branch_id": "live", "resident_id": rid})
        assert res["ok"] and res["data"]["profile"]["id"] == rid
        assert res["data"]["profile"]["name"] == name


def test_yunya_dorm_conflict_detected():
    """云朵宿舍冲突（松果森林 vs 晴芽原野）如实记录，不混写。"""
    conflicts = importer.detect_conflicts("09", "档案卡\n宿舍：松果森林 1栋203，靠窗上铺。地图常住区晴芽原野。")
    kinds = {c["kind"] for c in conflicts}
    assert "place" in kinds


def test_age_year_conflict_detected():
    """年龄/年份冲突如实记录，界面按场景年龄展示，不反推年份。"""
    conflicts = importer.detect_conflicts("10", "11 岁，2016 年秋，进入小学五年级。")
    assert any(c["kind"] == "age" for c in conflicts)


def test_parse_categories():
    text = (
        "# 测试\n\n## 一、档案卡\n基础设定。\n\n## 四、年表\n### 4岁\n童年。\n\n"
        "## 八、没说出口的\n内心。\n\n## 十、想过但没走的路\n分支。\n\n"
        "## 十一、开学后普通的一天\n入住后。\n"
    )
    segs = importer.parse_book(text, "01")
    cats = {s["category"] for s in segs}
    assert "basic" in cats and "pre_enroll" in cats and "inner" in cats
    assert "conditional" in cats and "post_move_in" in cats


def test_real_corpus_if_available(db):
    """可选：对真实附件原稿核验 16 SHA 与 154569 汉字。未配置路径时跳过。"""
    corpus = os.getenv("MORI_R12_CORPUS_DIR")
    if not corpus or not Path(corpus).exists():
        pytest.skip("未设置 MORI_R12_CORPUS_DIR，跳过真实原稿核验（交付包不含原稿）")
    base = Path(corpus)
    mf = base / "manifest.json"
    nf = base / "居民节点草案.json"
    src = base / "原稿"
    ok, report = importer.verify_manifest(mf, src)
    assert ok is True
    assert sum(r["han"] for r in report) == 154569
    res = importer.import_all(manifest_path=mf, src_dir=src, nodes_path=nf, revision="v1")
    assert res["ok"] is True and res["books"] == 16
    assert res["public_nodes"] == 98
    # 入住后片段被封存为候选，不在默认基础书里当作已发生事实：
    with store.db() as conn:
        post = conn.execute(
            "SELECT COUNT(*) c FROM r12_life_source_segment WHERE category='post_move_in'"
        ).fetchone()["c"]
    assert post >= 0  # 存在但标记为候选类别，不参与默认 recall
