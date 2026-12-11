from app import generation
from app.models import BookGenerateRequest, BookStartRequest, ProviderConfig


def seed():
    return BookStartRequest(role="physical", name="回归搭子", age=22, max_age=24, keywords=["运动"])


def test_start_preserves_existing_progress(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "BOOK_DIR", tmp_path)
    book = generation.start_book(seed())
    progress = generation.generate_book_chapters(BookGenerateRequest(book_id=book.book_id, max_chapters=1))
    repeated = generation.start_book(seed())
    assert repeated.book_id == book.book_id
    assert repeated.next_age == progress.next_age == 2
    assert repeated.total_chars > 0


def test_live_branch_generates_full_chapter_with_character_age(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "BOOK_DIR", tmp_path)
    book = generation.start_book(seed())

    class OfflineProvider:
        is_mock = False

        def generate(self, task, config):
            return {"text": "虚" * 900}

    monkeypatch.setattr(generation, "select_provider", lambda config: OfflineProvider())
    state = generation.generate_book_chapters(BookGenerateRequest(
        book_id=book.book_id, max_chapters=1,
        provider_config=ProviderConfig(provider_id="deepseek", model="local-test"),
    ))
    assert state.next_age == 2
    assert state.chapters[0].chars == -(-book.target_chars // len(book.chapters))
