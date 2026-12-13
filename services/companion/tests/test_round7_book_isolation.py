"""第 07 轮：人生书按账号+角色隔离、归属校验、断点续写。

基线缺陷：_book_id 只由人设算出，两账号采用同一角色设定会撞 ID、共用字数。
本测试用离线替身（无真实凭据），全部为合成数据。
"""
import pytest

from app import generation
from app.models import BookGenerateRequest, BookStartRequest
from app.providers import ProviderError


def start(owner, role="physical", name="同一人设", age=18, max_age=20, target=4000):
    return BookStartRequest(
        role=role, name=name, age=age, max_age=max_age,
        target_chars=target, keywords=["运动"], owner_user_id=owner,
    )


def test_two_accounts_same_persona_get_distinct_books(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "BOOK_DIR", tmp_path)
    a = generation.start_book(start("acct-A"))
    b = generation.start_book(start("acct-B"))
    assert a.book_id != b.book_id, "同一人设的两个账号不得共用书 ID"
    assert a.owner_user_id == "acct-A"
    assert b.owner_user_id == "acct-B"
    # 各自续写，字数互不影响
    ga = generation.generate_book_chapters(BookGenerateRequest(
        book_id=a.book_id, owner_user_id="acct-A", max_chapters=2))
    assert generation.load_book(a.book_id, "acct-A").total_chars > 0
    assert generation.load_book(b.book_id, "acct-B").total_chars == 0
    assert ga.owner_user_id == "acct-A"


def test_two_roles_same_account_get_distinct_books(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "BOOK_DIR", tmp_path)
    p = generation.start_book(start("acct-A", role="physical"))
    s = generation.start_book(start("acct-A", role="psychological"))
    assert p.book_id != s.book_id
    assert p.role == "physical" and s.role == "psychological"


def test_repeated_start_is_idempotent_per_owner(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "BOOK_DIR", tmp_path)
    first = generation.start_book(start("acct-A"))
    progress = generation.generate_book_chapters(BookGenerateRequest(
        book_id=first.book_id, owner_user_id="acct-A", max_chapters=1))
    again = generation.start_book(start("acct-A"))
    assert again.book_id == first.book_id
    assert again.next_age == progress.next_age == 2
    assert again.total_chars == progress.total_chars


@pytest.mark.parametrize("action", ["continue", "read"])
def test_owner_mismatch_is_rejected(tmp_path, monkeypatch, action):
    """带 owner 的续写/读取必须校验归属；跨账号访问同一 book_id 被拒。"""
    monkeypatch.setattr(generation, "BOOK_DIR", tmp_path)
    book = generation.start_book(start("acct-A"))
    generation.generate_book_chapters(BookGenerateRequest(
        book_id=book.book_id, owner_user_id="acct-A", max_chapters=1))
    if action == "continue":
        with pytest.raises(ProviderError) as e:
            generation.generate_book_chapters(BookGenerateRequest(
                book_id=book.book_id, owner_user_id="acct-B", max_chapters=1))
        assert e.value.code == "book_owner_mismatch"
    else:
        with pytest.raises(ProviderError) as e:
            generation.load_book(book.book_id, "acct-B")
        assert e.value.code == "book_owner_mismatch"


def test_legacy_ownerless_book_cannot_be_taken_over(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "BOOK_DIR", tmp_path)
    # 旧数据：无 owner（老版本直接调用）
    legacy = generation.start_book(BookStartRequest(
        role="physical", name="旧人设", age=18, max_age=20,
        target_chars=4000, keywords=[], owner_user_id=None))
    assert legacy.owner_user_id is None
    with pytest.raises(ProviderError) as e:
        generation.load_book(legacy.book_id, "acct-B")
    assert e.value.code == "book_owner_unconfirmed"
    with pytest.raises(ProviderError) as e:
        generation.generate_book_chapters(BookGenerateRequest(
            book_id=legacy.book_id, owner_user_id="acct-B", max_chapters=1))
    assert e.value.code == "book_owner_unconfirmed"


def test_breakpoint_resume_and_age_summaries(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "BOOK_DIR", tmp_path)
    book = generation.start_book(start("acct-A", age=18, max_age=18, target=2400))
    assert book.next_age == 1
    assert len(book.chapters) == 18
    assert [c.age for c in book.chapters[:3]] == [1, 2, 3]
    assert all(c.summary for c in book.chapters)  # 1..max_age 逐龄摘要齐全
    s1 = generation.generate_book_chapters(BookGenerateRequest(
        book_id=book.book_id, owner_user_id="acct-A", max_chapters=2))
    assert s1.next_age == 3
    s2 = generation.generate_book_chapters(BookGenerateRequest(
        book_id=book.book_id, owner_user_id="acct-A", max_chapters=50))
    assert s2.status == "ready"
    assert s2.next_age == 19
    assert s2.total_chars >= 2400
    assert all(c.status == "done" for c in s2.chapters)



def test_cannot_continue_live_owned_book_as_mock(tmp_path, monkeypatch):
    from app.models import ProviderConfig

    monkeypatch.setattr(generation, "BOOK_DIR", tmp_path)
    request = start("acct-A").model_copy(update={
        "provider_config": ProviderConfig(provider_id="deepseek", model="deepseek-chat", api_key="fixture")
    })
    book = generation.start_book(request)
    assert book.mode_used == "live"
    with pytest.raises(ProviderError) as no_owner:
        generation.load_book(book.book_id)
    assert no_owner.value.code == "book_owner_mismatch"
    with pytest.raises(ProviderError) as lost_provider:
        generation.generate_book_chapters(BookGenerateRequest(
            book_id=book.book_id, owner_user_id="acct-A", max_chapters=1))
    assert lost_provider.value.code == "book_provider_mismatch"
    assert generation.load_book(book.book_id, "acct-A").total_chars == 0
