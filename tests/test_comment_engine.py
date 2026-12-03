"""comment_engine.py 의 순수 로직 테스트.

브라우저/AI 호출 없이 상태 파일 기반 중복 방지, 기준선 처리,
답변 개수 제한, 미리보기 모드, 길이 제한을 검증한다.
"""

from __future__ import annotations

import json

import pytest

from comment_engine import (
    COMMENT_LIST_SELECTORS,
    REPLY_INPUT_SELECTORS,
    SUBMIT_BUTTON_SELECTORS,
    BlogComment,
    CommentReplyEngine,
    collect_and_reply_once,
    reply_to_comment,
)


# --------------------------------------------------------------------- 픽스처
@pytest.fixture(autouse=True)
def _fake_comment_url(monkeypatch):
    """테스트에서는 COMMENT_LIST_URL을 직접 지정해 관리 화면 탐색을 건너뛴다."""
    monkeypatch.setattr("comment_engine.COMMENT_LIST_URL", "https://example.test/comments")


@pytest.fixture(autouse=True)
def _no_reply_delay(monkeypatch):
    """댓글 간 랜덤 대기(기본 10~25초)를 제거해 테스트를 빠르게 만든다."""
    monkeypatch.setattr("comment_engine.random.uniform", lambda _a, _b: 0.01)


class FakeGenerator:
    """테스트용 생성기 (Gemini 호출 없이 고정 답변 반환)"""

    mode = "fake"

    def __init__(self, reply: str = "네, 말씀 감사합니다!"):
        self.reply = reply
        self.calls: list[tuple[str, str]] = []

    def generate_reply(self, author: str, text: str) -> str:
        self.calls.append((author, text))
        return self.reply


class FakeLocator:
    def __init__(self, page, selector: str, index: int | None = None):
        self.page = page
        self.selector = selector
        self.index = index

    @property
    def first(self):
        # 실제 Playwright에서 .first 는 "해당 스코프의 첫 요소"를 뜻한다.
        return FakeLocator(self.page, self.selector, 0 if self.index is None else self.index)

    def count(self) -> int:
        return self.page._count_for(self.selector)

    def nth(self, index: int) -> "FakeLocator":
        return FakeLocator(self.page, self.selector, index)

    def locator(self, selector: str) -> "FakeLocator":
        """하위 요소 탐색 (Playwright Locator.locator 대응)"""
        return FakeLocator(self.page, selector, self.index)

    def is_visible(self) -> bool:
        return True

    def click(self, timeout: int | None = None):
        self.page.clicked_selectors.append(self.selector)
        if self.selector in REPLY_INPUT_SELECTORS:
            self.page.reply_opened = True
        elif self.selector in SUBMIT_BUTTON_SELECTORS:
            self.page.submitted = True
        elif self.selector in COMMENT_LIST_SELECTORS and self.index is not None:
            # 댓글 항목 자체를 클릭하면 답글 입력창이 열린다고 가정
            self.page.reply_opened = True

    def fill(self, text: str):
        self.page.filled_text = text

    def inner_text(self) -> str:
        return self.page._text_for(self.selector, self.index)

    def get_attribute(self, name: str):
        return self.page._attribute_for(self.selector, self.index, name)


class FakeItem:
    """댓글 한 건을 나타내는 가짜 DOM 요소"""

    def __init__(self, page, index: int):
        self.page = page
        self.index = index

    def inner_text(self) -> str:
        return self.page.comments[self.index]["raw"]

    def locator(self, selector: str) -> FakeLocator:
        return FakeLocator(self.page, selector, self.index)

    def get_attribute(self, name: str):
        return self.page.comments[self.index].get("id")


class FakePage:
    """댓글 관리 페이지를 흉내 내는 최소 DOM"""

    def __init__(self, comments: list[dict]):
        self.comments = comments
        self.clicked_selectors: list[str] = []
        self.filled_text = ""
        self.reply_opened = False
        self.submitted = False

    # -- locator ---------------------------------------------------------
    def locator(self, selector: str) -> FakeLocator:
        return FakeLocator(self, selector)

    def goto(self, url, wait_until=None):
        self.url = url

    def wait_for_timeout(self, ms):
        pass

    # -- 내부 헬퍼 -------------------------------------------------------
    def _count_for(self, selector: str) -> int:
        if selector in COMMENT_LIST_SELECTORS:
            return len(self.comments)
        if selector in REPLY_INPUT_SELECTORS:
            return 1 if self.reply_opened else 0
        if selector in SUBMIT_BUTTON_SELECTORS:
            return 1 if self.reply_opened else 0
        if selector in (".txt", ".comment_txt", ".se-comment-text", ".comment_content",
                        ".name", ".nickname", ".author", "span[class*='name']",
                        ".date", ".time", ".comment_date", "span[class*='date']"):
            return 1
        return 0

    def _text_for(self, selector: str, index: int | None) -> str:
        if selector in COMMENT_LIST_SELECTORS:
            return self.comments[index]["raw"]
        if index is None:
            return ""
        comment = self.comments[index]
        if selector in ("textarea", "textarea.u_cbox_text", "textarea[class*='cbox']"):
            return self.filled_text
        if selector in ("button.u_cbox_btn_upload", "button:has-text('등록')"):
            return "등록"
        if selector in (".txt", ".comment_txt", ".se-comment-text", ".comment_content"):
            return comment["content"]
        if selector in (".name", ".nickname", ".author", "span[class*='name']"):
            return comment["author"]
        if selector in (".date", ".time", ".comment_date", "span[class*='date']"):
            return comment["created_at"]
        return ""

    def _attribute_for(self, selector: str, index: int | None, name: str):
        if selector in COMMENT_LIST_SELECTORS and index is not None:
            return self.comments[index].get("id")
        return None


def make_comment(author: str, content: str, created_at: str = "2026-12-02 10:00", cid: str | None = None) -> dict:
    raw = f"{author}\n{content}\n{created_at}"
    return {"author": author, "content": content, "created_at": created_at, "raw": raw, "id": cid}


def make_engine(tmp_path, generator=None, **kwargs) -> CommentReplyEngine:
    params = dict(
        generator=generator or FakeGenerator(),
        log_callback=lambda _msg: None,
        state_file=tmp_path / "comment_state.json",
    )
    params.update(kwargs)
    return CommentReplyEngine(**params)


# --------------------------------------------------------------------- 테스트
def test_first_run_saves_baseline_without_replying(tmp_path):
    page = FakePage([make_comment("김독자", "글 잘 읽었습니다", cid="c1")])
    engine = make_engine(tmp_path, baseline_on_first_run=True)

    answered = collect_and_reply_once(engine, page)

    assert answered == 0
    assert engine.generator.calls == []
    state = json.loads((tmp_path / "comment_state.json").read_text(encoding="utf-8"))
    assert "id:c1" in state["processed"]
    assert state["processed"]["id:c1"]["baseline"] is True


def test_new_comment_gets_reply(tmp_path):
    page = FakePage([make_comment("김독자", "글 잘 읽었습니다", cid="c1")])
    engine = make_engine(tmp_path, baseline_on_first_run=True)
    collect_and_reply_once(engine, page)  # 기준선 생성

    page.comments.append(make_comment("이독자", "질문이 있는데요?", cid="c2"))
    answered = collect_and_reply_once(engine, page)

    assert answered == 1
    assert engine.generator.calls == [("이독자", "질문이 있는데요?")]
    state = json.loads((tmp_path / "comment_state.json").read_text(encoding="utf-8"))
    assert state["processed"]["id:c2"]["answered_at"] is not None


def test_duplicate_reply_is_suppressed(tmp_path):
    page = FakePage([make_comment("이독자", "질문이 있는데요?", cid="c2")])
    engine = make_engine(tmp_path, baseline_on_first_run=False)
    collect_and_reply_once(engine, page)

    # 같은 댓글을 다시 읽어도 추가 답변을 만들지 않는다
    answered = collect_and_reply_once(engine, page)

    assert answered == 0
    assert len(engine.generator.calls) == 1


def test_max_replies_cap(tmp_path):
    comments = [make_comment(f"user{i}", f"댓글 {i}", cid=f"c{i}") for i in range(5)]
    page = FakePage(comments)
    engine = make_engine(tmp_path, baseline_on_first_run=False, max_replies=2)

    answered = collect_and_reply_once(engine, page)

    assert answered == 2
    assert len(engine.generator.calls) == 2


def test_dry_run_does_not_post(tmp_path, monkeypatch):
    page = FakePage([make_comment("이독자", "질문이 있는데요?", cid="c2")])
    engine = make_engine(tmp_path, baseline_on_first_run=False, dry_run=True)

    def _fail(*_args, **_kwargs):
        raise AssertionError("미리보기 모드에서는 실제 등록을 시도하면 안 됩니다.")

    monkeypatch.setattr("comment_engine.reply_to_comment", _fail)
    answered = collect_and_reply_once(engine, page)

    assert answered == 1
    assert page.filled_text == ""
    state = json.loads((tmp_path / "comment_state.json").read_text(encoding="utf-8"))
    assert state["processed"]["id:c2"]["dry_run"] is True


def test_real_post_fills_and_submits(tmp_path):
    page = FakePage([make_comment("이독자", "질문이 있는데요?", cid="c2")])
    engine = make_engine(tmp_path, baseline_on_first_run=False, dry_run=False)

    answered = collect_and_reply_once(engine, page)

    assert answered == 1
    assert page.filled_text == "네, 말씀 감사합니다!"
    assert page.submitted is True


def test_reply_length_is_truncated(tmp_path):
    page = FakePage([make_comment("이독자", "질문이 있는데요?", cid="c2")])
    generator = FakeGenerator(reply="가" * 1000)
    engine = make_engine(tmp_path, generator=generator, baseline_on_first_run=False, max_length=50)

    collect_and_reply_once(engine, page)

    assert len(page.filled_text) == 50
    assert page.filled_text.endswith("…")


def test_reply_failure_keeps_comment_for_retry(tmp_path, monkeypatch):
    page = FakePage([make_comment("이독자", "질문이 있는데요?", cid="c2")])
    engine = make_engine(tmp_path, baseline_on_first_run=False, dry_run=False)

    # 답글 버튼이 없는 상황 → 등록 실패로 간주
    monkeypatch.setattr("comment_engine.reply_to_comment", lambda *_a, **_k: False)

    answered = collect_and_reply_once(engine, page)

    assert answered == 0
    state = json.loads((tmp_path / "comment_state.json").read_text(encoding="utf-8"))
    assert "id:c2" not in state["processed"]


def test_comment_key_is_stable(tmp_path):
    page = FakePage([make_comment("김독자", "같은 내용", cid="c1")])
    engine = make_engine(tmp_path, baseline_on_first_run=False)

    first = engine._collect_comments(page)
    second = engine._collect_comments(page)

    assert first[0].key == second[0].key == "id:c1"


def test_hash_key_when_no_id(tmp_path):
    page = FakePage([make_comment("김독자", "같은 내용", cid=None)])
    engine = make_engine(tmp_path, baseline_on_first_run=False)

    comments = engine._collect_comments(page)

    assert comments[0].key.startswith("hash:")
    assert comments[0].key == engine._make_key(
        FakeItem(page, 0), "김독자", "같은 내용", "2026-12-02 10:00"
    )


def test_baseline_disabled_replies_to_existing_comments(tmp_path):
    page = FakePage([make_comment("김독자", "글 잘 읽었습니다", cid="c1")])
    engine = make_engine(tmp_path, baseline_on_first_run=False)

    answered = collect_and_reply_once(engine, page)

    assert answered == 1
    assert len(engine.generator.calls) == 1


def test_empty_comment_list_is_safe(tmp_path):
    page = FakePage([])
    engine = make_engine(tmp_path)

    assert collect_and_reply_once(engine, page) == 0


def test_reply_prompt_mentions_comment_content(tmp_path):
    page = FakePage([make_comment("이독자", "사진 보정은 어떻게 하셨나요?", cid="c2")])
    engine = make_engine(tmp_path, baseline_on_first_run=False)

    collect_and_reply_once(engine, page)

    assert engine.generator.calls[0][1] == "사진 보정은 어떻게 하셨나요?"


def test_reply_to_comment_uses_item_index(tmp_path):
    page = FakePage([
        make_comment("first", "첫 번째", cid="c1"),
        make_comment("second", "두 번째", cid="c2"),
    ])
    comment = BlogComment(key="id:c2", author="second", content="두 번째", item_index=1)

    assert reply_to_comment(page, comment, "답글입니다") is True
    assert page.filled_text == "답글입니다"
    assert page.submitted is True


def test_reply_to_comment_without_item_returns_false(tmp_path):
    page = FakePage([make_comment("first", "첫 번째", cid="c1")])
    comment = BlogComment(key="id:c1", author="first", content="첫 번째", item_index=99)

    assert reply_to_comment(page, comment, "답글입니다") is False
