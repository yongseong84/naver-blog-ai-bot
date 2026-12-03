"""네이버 블로그 댓글 자동 답변 엔진.

네이버 블로그는 댓글 작성/조회용 공개 API를 제공하지 않기 때문에
Playwright로 블로그 관리 화면의 '댓글 관리'에 접속해 댓글을 읽고,
새로 달린 댓글에만 AI 답변을 작성한다.

동작 방식
---------
1. 최초 실행(또는 상태 파일이 없을 때)에는 현재 댓글을 '기준선'으로 저장한다.
   → 이미 달려 있던 댓글에 뒤늦게 답변을 다는 일을 방지한다.
2. 이후 실행부터는 기준선에 없는 댓글만 골라 답변한다.
3. 처리한 댓글은 ``comment_state.json``에 기록해 중복 답변을 막는다.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

try:
    from config import (
        COMMENT_LIST_URL,
        COMMENT_POLL_INTERVAL_MINUTES,
        MAX_REPLIES_PER_RUN,
        REPLY_MIN_DELAY_SECONDS,
        REPLY_MAX_DELAY_SECONDS,
        COMMENT_DRY_RUN,
        COMMENT_STATE_FILE,
        COMMENT_BASELINE_ON_FIRST_RUN,
        COMMENT_MAX_LENGTH,
    )
except ModuleNotFoundError:  # 패키지로 실행될 때
    from naver_blog_bot.config import (
        COMMENT_LIST_URL,
        COMMENT_POLL_INTERVAL_MINUTES,
        MAX_REPLIES_PER_RUN,
        REPLY_MIN_DELAY_SECONDS,
        REPLY_MAX_DELAY_SECONDS,
        COMMENT_DRY_RUN,
        COMMENT_STATE_FILE,
        COMMENT_BASELINE_ON_FIRST_RUN,
        COMMENT_MAX_LENGTH,
    )


# 댓글 목록/개별 댓글을 찾기 위한 후보 선택자 (네이버 개편에 대비해 여러 개를 시도)
COMMENT_LIST_SELECTORS = (
    "ul.list_comment > li",
    "div.comment_list > ul > li",
    "div.list_comment > li",
    "li.comment",
    "div[class*='commentList'] li",
    "div[class*='comment_list'] li",
)

COMMENT_TEXT_SELECTORS = (
    ".txt",
    ".comment_txt",
    ".se-comment-text",
    ".comment_content",
    "div[class*='comment'] .txt",
)

COMMENT_AUTHOR_SELECTORS = (
    ".name",
    ".nickname",
    ".author",
    "a[href*='blog.naver.com']",
    "span[class*='name']",
)

COMMENT_DATE_SELECTORS = (
    ".date",
    ".time",
    ".comment_date",
    "span[class*='date']",
)

REPLY_BUTTON_SELECTORS = (
    "button:has-text('답글')",
    "a:has-text('답글')",
    "button[class*='reply']",
    "a[class*='reply']",
    "button:has-text('답변')",
)

REPLY_INPUT_SELECTORS = (
    "textarea.u_cbox_text",
    "textarea[class*='cbox']",
    "textarea[class*='reply']",
    "div[class*='cbox'] textarea",
    "textarea",
)

SUBMIT_BUTTON_SELECTORS = (
    "button.u_cbox_btn_upload",
    "button:has-text('등록')",
    "button:has-text('확인')",
    "button[class*='upload']",
)


@dataclass
class BlogComment:
    """댓글 한 건을 나타내는 값 객체"""

    key: str
    author: str
    content: str
    created_at: str = ""
    post_url: str = ""
    item_index: int = -1
    raw_text: str = ""

    @property
    def preview(self) -> str:
        text = re.sub(r"\s+", " ", self.content).strip()
        return text[:60] + ("..." if len(text) > 60 else "")


class CommentReplyEngine:
    """댓글 수집 → 신규 댓글 판별 → AI 답변 작성/등록"""

    def __init__(
        self,
        generator,
        log_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        stop_check: Optional[Callable[[], bool]] = None,
        dry_run: bool = COMMENT_DRY_RUN,
        max_replies: int = MAX_REPLIES_PER_RUN,
        min_delay: int = REPLY_MIN_DELAY_SECONDS,
        max_delay: int = REPLY_MAX_DELAY_SECONDS,
        state_file: Path = COMMENT_STATE_FILE,
        baseline_on_first_run: bool = COMMENT_BASELINE_ON_FIRST_RUN,
        max_length: int = COMMENT_MAX_LENGTH,
    ):
        self.generator = generator
        self.log_callback = log_callback
        self.progress_callback = progress_callback
        self.stop_check = stop_check
        self.dry_run = dry_run
        self.max_replies = max_replies
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.state_file = Path(state_file)
        self.baseline_on_first_run = baseline_on_first_run
        self.max_length = max_length

        self.processed: dict[str, dict] = {}
        self._load_state()

    # ------------------------------------------------------------------ 로그
    def log(self, msg: str) -> None:
        print(msg)
        if self.log_callback:
            try:
                self.log_callback(msg)
            except Exception:
                pass

    def update_progress(self, current: int, total: int, status: str) -> None:
        if self.progress_callback:
            try:
                self.progress_callback(current, total, status)
            except Exception:
                pass

    def _is_stopped(self) -> bool:
        return bool(self.stop_check and self.stop_check())

    def _sleep(self, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end:
            if self._is_stopped():
                return
            time.sleep(0.5)

    # ------------------------------------------------------------- 상태 저장
    def _load_state(self) -> None:
        if self.state_file.exists():
            try:
                data = json.loads(self.state_file.read_text(encoding="utf-8"))
                self.processed = data.get("processed", {}) or {}
                self.log(f"[상태 파일] 기존 처리 이력 {len(self.processed)}건을 불러왔습니다.")
            except Exception as exc:
                self.log(f"[경고] 상태 파일을 읽지 못했습니다: {exc}")
                self.processed = {}
        else:
            self.log("[상태 파일] 최초 실행입니다. 기존 댓글은 기준선으로 저장됩니다.")

    def _save_state(self) -> None:
        payload = {
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "processed": self.processed,
        }
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception as e:
            self.log(f"[경고] 상태 파일 저장 실패: {e}")

    # ------------------------------------------------------------- 댓글 수집
    def _open_comment_manager(self, page) -> bool:
        """블로그 관리 화면의 댓글 관리 페이지로 이동한다."""
        if COMMENT_LIST_URL:
            candidates = [COMMENT_LIST_URL]
        else:
            candidates = []

        self.log("[댓글 관리] 댓글 관리 화면을 여는 중입니다...")
        for url in candidates:
            try:
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_timeout(2500)
                if self._count_comment_items(page) > 0:
                    self.log(f"  - 접속: {url}")
                    return True
            except Exception as exc:
                self.log(f"  - 접속 실패({url}): {exc}")

        # 관리 화면의 '댓글' 메뉴를 직접 클릭하는 방식
        try:
            page.goto("https://blog.naver.com/manage", wait_until="domcontentloaded")
            page.wait_for_timeout(2500)
            menu = page.locator("a:has-text('댓글'), button:has-text('댓글'), .menu_comment").first
            if menu.count() > 0 and menu.is_visible():
                menu.click()
                page.wait_for_timeout(2500)
                self.log("  - 블로그 관리 > 댓글 메뉴로 이동했습니다.")
                return True
        except Exception as exc:
            self.log(f"  - 관리 화면 메뉴 탐색 실패: {exc}")

        self.log("[알림] 댓글 관리 화면을 찾지 못했습니다. COMMENT_LIST_URL을 직접 지정해 주세요.")
        return False

    def _count_comment_items(self, page) -> int:
        for selector in COMMENT_LIST_SELECTORS:
            try:
                count = page.locator(selector).count()
            except Exception:
                continue
            if count:
                return count
        return 0

    def _collect_comments(self, page) -> list[BlogComment]:
        """현재 댓글 목록 페이지를 읽어 댓글 객체 목록으로 변환한다."""
        comments: list[BlogComment] = []

        for selector in COMMENT_LIST_SELECTORS:
            items = page.locator(selector)
            try:
                count = items.count()
            except Exception:
                continue
            if count == 0:
                continue

            for idx in range(count):
                item = items.nth(idx)
                try:
                    raw_text = item.inner_text()
                except Exception:
                    raw_text = ""
                if not raw_text.strip():
                    continue

                content = self._first_text(item, COMMENT_TEXT_SELECTORS)
                author = self._first_text(item, COMMENT_AUTHOR_SELECTORS)
                created_at = self._first_text(item, COMMENT_DATE_SELECTORS)

                if not content:
                    # 본문 선택자를 못 찾았을 때: 답글 버튼을 제외한 나머지 텍스트를 사용
                    content = raw_text
                if not author:
                    author = "알 수 없음"

                key = self._make_key(item, author, content, created_at)
                comments.append(
                    BlogComment(
                        key=key,
                        author=author.strip(),
                        content=content.strip(),
                        created_at=created_at.strip(),
                        item_index=idx,
                        raw_text=raw_text.strip(),
                    )
                )

            if comments:
                self.log(f"  - 댓글 {len(comments)}건을 읽었습니다. (선택자: {selector})")
                return comments

        return comments

    @staticmethod
    def _first_text(item, selectors: Iterable[str]) -> str:
        for selector in selectors:
            try:
                loc = item.locator(selector).first
                if loc.count() > 0:
                    text = loc.inner_text().strip()
                    if text:
                        return text
            except Exception:
                continue
        return ""

    @staticmethod
    def _make_key(item, author: str, content: str, created_at: str) -> str:
        """댓글 고유 키 생성 (가능하면 네이버가 부여한 id를 사용)"""
        for attr in ("data-comment-id", "data-id", "comment-id"):
            try:
                value = item.get_attribute(attr)
            except Exception:
                value = None
            if value:
                return f"id:{value}"
        try:
            element_id = item.get_attribute("id")
        except Exception:
            element_id = None
        if element_id and element_id.startswith("comment"):
            return f"id:{element_id}"
        digest = hashlib.sha1(
            f"{author}|{content}|{created_at}".encode("utf-8", "ignore")
        ).hexdigest()[:16]
        return f"hash:{digest}"

    # ------------------------------------------------------------- 신규 댓글 판별
    def _select_new_comments(self, comments: list[BlogComment]) -> list[BlogComment]:
        """아직 답변하지 않은 댓글만 골라낸다."""
        new_comments = []
        for comment in comments:
            if comment.key in self.processed:
                continue
            new_comments.append(comment)

        if not new_comments and self.processed:
            self.log("  - 새로 달린 댓글이 없습니다.")
        return new_comments

    def _mark_baseline(self, comments: list[BlogComment]) -> None:
        """최초 실행 시 기존 댓글을 기준선으로 기록한다."""
        for comment in comments:
            self.processed[comment.key] = {
                "author": comment.author,
                "content": comment.content[:200],
                "created_at": comment.created_at,
                "baseline": True,
                "answered_at": None,
            }
        self._save_state()
        self.log(
            f"  - 기존 댓글 {len(comments)}건을 기준선으로 저장했습니다. "
            "이후 새로 달린 댓글만 답변합니다."
        )

    # ------------------------------------------------------------- 답변 생성
    def _build_reply_prompt(self, comment: BlogComment) -> str:
        return f"""당신은 네이버 블로그 운영자입니다. 아래 댓글에 답글을 답니다.

[댓글 작성자] {comment.author}
[댓글 내용]
{comment.content[:800]}

[답글 작성 규칙]
1. 댓글에서 언급한 구체적인 내용(질문, 경험, 장소, 감정)을 최소 1가지 직접 짚어 답하세요.
2. 2~3문장, 150자 이내로 짧고 자연스럽게 작성하세요.
3. 질문이 있으면 반드시 그 질문에 답하세요.
4. "좋은 글 잘 보고 갑니다", "이웃 신청합니다" 같은 상투적인 인사만 단독으로 쓰지 마세요.
5. 이모지는 0~1개만, 과한 홍보·링크·연락처 언급은 피하세요.
6. 설명 없이 답글 내용만 출력하세요."""

    def _generate_reply(self, comment: BlogComment) -> str:
        try:
            if hasattr(self.generator, "generate_reply"):
                reply = self.generator.generate_reply(comment.author, comment.content)
            else:
                # 구버전 생성기 호환: 댓글 전용 메서드가 없으면 본문 분석용 메서드 사용
                reply = self.generator.generate_comment(
                    post_title=f"[댓글 답변] {comment.author}님의 댓글",
                    post_content=comment_text_for_prompt(comment),
                )
        except Exception as exc:
            self.log(f"  - 답변 생성 실패: {exc}")
            return ""
        reply = (reply or "").strip().strip('"').strip("'").strip()
        reply = re.sub(r"\s+", " ", reply)
        if len(reply) > self.max_length:
            reply = reply[: self.max_length - 1].rstrip() + "…"
        return reply


def comment_text_for_prompt(comment: BlogComment) -> str:
    """댓글 내용을 프롬프트용 텍스트로 정리한다."""
    return f"[댓글] {comment.author}: {comment.content}"


# --------------------------------------------------------------------- 답변 등록
def _click_first(page, selectors: Iterable[str], timeout_ms: int = 3000):
    for selector in selectors:
        try:
            loc = page.locator(selector).first
            if loc.count() > 0 and loc.is_visible():
                loc.click(timeout=timeout_ms)
                return True
        except Exception:
            continue
    return False


def _fill_first(page, selector_list, text: str) -> bool:
    for selector in selector_list:
        try:
            loc = page.locator(selector).first
            if loc.count() > 0 and loc.is_visible():
                loc.click()
                page.wait_for_timeout(300)
                loc.fill(text)
                return True
        except Exception:
            continue
    return False


def reply_to_comment(page, comment: BlogComment, reply_text: str) -> bool:
    """댓글 항목의 '답글' 버튼으로 답변을 작성하고 등록한다."""
    items = None
    for selector in COMMENT_LIST_SELECTORS:
        loc = page.locator(selector)
        if loc.count() > comment.item_index:
            items = loc
            break
    if items is None:
        return False

    item = items.nth(comment.item_index)

    # 답글 버튼 클릭
    clicked = False
    for selector in REPLY_BUTTON_SELECTORS:
        try:
            btn = item.locator(selector).first
            if btn.count() > 0 and btn.is_visible():
                btn.click()
                clicked = True
                break
        except Exception:
            continue
    if not clicked:
        # 항목 전체를 클릭해 답글 입력창을 여는 구현도 대비
        try:
            item.click()
            clicked = True
        except Exception:
            clicked = False
    if not clicked:
        return False

    page.wait_for_timeout(1200)

    if not _fill_first(page, REPLY_INPUT_SELECTORS, reply_text):
        return False

    page.wait_for_timeout(500)
    if not _click_first(page, SUBMIT_BUTTON_SELECTORS):
        return False

    page.wait_for_timeout(2500)
    return True


def collect_and_reply_once(engine: CommentReplyEngine, page) -> int:
    """한 번의 실행으로 신규 댓글에 답변하고, 처리 건수를 반환한다."""
    if not engine._open_comment_manager(page):
        return 0

    comments = engine._collect_comments(page)
    if not comments:
        engine.log("[알림] 댓글 목록이 비어 있습니다.")
        return 0

    if engine.baseline_on_first_run and not engine.processed:
        engine._mark_baseline(comments)
        return 0

    new_comments = engine._select_new_comments(comments)
    if not new_comments:
        engine.log("  - 새로 달린 댓글이 없습니다.")
        return 0

    engine.log(f"  - 신규 댓글 {len(new_comments)}건 발견 (최대 {engine.max_replies}건 처리)")
    answered = 0
    for idx, comment in enumerate(new_comments[: engine.max_replies], 1):
        if engine._is_stopped():
            engine.log("[중지] 사용자 요청으로 답변 작업을 중단합니다.")
            break

        engine.update_progress(idx, min(len(new_comments), engine.max_replies), "답변 작성 중...")
        engine.log(f"\n[{idx}] {comment.author}님의 댓글: \"{comment.preview}\"")

        reply = engine._generate_reply(comment)
        if not reply:
            engine.log("  - 답변을 생성하지 못해 건너뜁니다.")
            continue

        engine.log(f"  - 생성 답변: \"{reply}\"")

        if engine.dry_run:
            engine.log("  - [미리보기 모드] 실제 등록은 하지 않았습니다.")
            engine.processed[comment.key] = {
                "author": comment.author,
                "content": comment.content[:200],
                "created_at": comment.created_at,
                "answered_at": None,
                "dry_run": True,
            }
            answered += 1
            continue

        try:
            ok = reply_to_comment(page, comment, reply)
        except Exception as exc:
            engine.log(f"  - 답변 등록 오류: {exc}")
            ok = False

        if ok:
            engine.log("  - ✓ 답글이 등록되었습니다.")
            engine.processed[comment.key] = {
                "author": comment.author,
                "content": comment.content[:200],
                "created_at": comment.created_at,
                "answered_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            answered += 1
        else:
            engine.log("  - ✗ 답글 등록에 실패했습니다. (다음 실행에서 다시 시도합니다)")

        if idx < min(len(new_comments), engine.max_replies) and not engine._is_stopped():
            wait = random.uniform(engine.min_delay, engine.max_delay)
            engine.log(f"  - 안전 대기 {wait:.1f}초...")
            engine._sleep(wait)

    engine._save_state()
    return answered


def watch_comments(engine: CommentReplyEngine, page_factory, interval_minutes: float = COMMENT_POLL_INTERVAL_MINUTES):
    """주기적으로 댓글을 확인하는 감시 모드."""
    engine.log(f"[감시 모드] {interval_minutes}분 간격으로 댓글을 확인합니다. (중지: Ctrl+C)")
    try:
        while True:
            if engine._is_stopped():
                engine.log("[중지] 감시 모드를 종료합니다.")
                return
            try:
                page = page_factory()
                try:
                    collect_and_reply_once(engine, page)
                finally:
                    try:
                        page.close()
                    except Exception:
                        pass
            except Exception as exc:
                engine.log(f"[감시 오류] {exc}")
            engine.log(f"  - {interval_minutes}분 후 다음 확인을 시작합니다.")
            engine._sleep(interval_minutes * 60)
    except KeyboardInterrupt:
        engine.log("[중지] 감시 모드를 종료합니다.")
