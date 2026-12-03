import sys


def _ensure_utf8_console():
    """윈도우 콘솔(cp949)에서 한글/이모지가 깨지지 않도록 출력 인코딩을 UTF-8로 맞춘다."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_ensure_utf8_console()

try:
    from config import (
        DEFAULT_KEYWORD, DEFAULT_MAX_POSTS,
        COMMENT_POLL_INTERVAL_MINUTES, COMMENT_DRY_RUN,
        MAX_REPLIES_PER_RUN, COMMENT_BASELINE_ON_FIRST_RUN,
    )
    from bot import NaverBlogBot
    from comment_engine import CommentReplyEngine, collect_and_reply_once, watch_comments
    from gemini_helper import GeminiCommentGenerator
except ModuleNotFoundError:
    from naver_blog_bot.config import (
        DEFAULT_KEYWORD, DEFAULT_MAX_POSTS,
        COMMENT_POLL_INTERVAL_MINUTES, COMMENT_DRY_RUN,
        MAX_REPLIES_PER_RUN, COMMENT_BASELINE_ON_FIRST_RUN,
    )
    from naver_blog_bot.bot import NaverBlogBot
    from naver_blog_bot.comment_engine import CommentReplyEngine, collect_and_reply_once, watch_comments
    from naver_blog_bot.gemini_helper import GeminiCommentGenerator


def _run_comment_mode():
    """댓글 자동 답변 모드: 1회 확인 또는 주기적 감시."""
    print("="*65)
    print("  💬 네이버 블로그 댓글 자동 답변 모드")
    print("="*65)
    print("• 블로그 관리 화면의 댓글 목록에서 새 댓글만 골라 AI 답글을 답니다.")
    print("• 최초 실행 시 기존 댓글은 기준선으로 저장되어 답변하지 않습니다.")
    print("="*65 + "\n")

    mode_input = input("실행 모드를 선택하세요 (1: 1회 확인, 2: 자동 감시): ").strip()
    watch_mode = mode_input == "2"

    dry_run = COMMENT_DRY_RUN
    if not watch_mode:
        answer = input("미리보기 모드(실제 등록 안 함)로 실행할까요? (y/N): ").strip().lower()
        if answer in ("y", "yes"):
            dry_run = True

    max_replies = MAX_REPLIES_PER_RUN
    if watch_mode:
        try:
            value = input(f"1회 최대 답변 개수 (기본값: {max_replies}개): ").strip()
            if value:
                max_replies = max(1, int(value))
        except ValueError:
            pass

    print(f"\n[실행 준비] 모드: {'자동 감시' if watch_mode else '1회 확인'}"
          f" | 미리보기: {'예' if dry_run else '아니오'} | 최대 답변: {max_replies}개")
    print("브라우저가 열리면 작업을 시작합니다...\n")

    try:
        from playwright.sync_api import sync_playwright
        from config import BROWSER_PROFILE_DIR
    except ModuleNotFoundError:
        from naver_blog_bot.config import BROWSER_PROFILE_DIR
        from playwright.sync_api import sync_playwright

    def page_factory():
        return playwright.persistent_context(
            user_data_dir=str(BROWSER_PROFILE_DIR),
            headless=False,
            viewport={"width": 430, "height": 932},
            user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                       "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
            locale="ko-KR",
            args=["--disable-blink-features=AutomationControlled"],
        )

    with sync_playwright() as playwright:
        engine = CommentReplyEngine(
            GeminiCommentGenerator(),
            dry_run=dry_run,
            max_replies=max_replies,
            baseline_on_first_run=COMMENT_BASELINE_ON_FIRST_RUN,
        )
        if watch_mode:
            try:
                watch_comments(engine, page_factory, COMMENT_POLL_INTERVAL_MINUTES)
            except KeyboardInterrupt:
                print("\n[중단] 자동 감시를 종료했습니다.")
        else:
            page = page_factory()
            try:
                answered = collect_and_reply_once(engine, page)
                print(f"\n[완료] 새로 달린 댓글 {answered}개에 답변했습니다.")
            except Exception as e:
                print(f"\n[오류 발생] 댓글 확인 중 문제가 발생했습니다: {e}")
            finally:
                page.close()


def main():
    print("="*65)
    print("  🤖 네이버 블로그 AI 소통 자동화 봇 (Playwright + Google Gemini)")
    print("="*65)
    print("• 본 프로그램은 키워드로 최신 글을 찾아 본문을 읽고,")
    print("• Google Gemini AI가 글 내용에 맞는 자연스러운 댓글을 작성합니다.")
    print("• 사람처럼 랜덤한 대기 시간(7~15초)을 두어 안전하게 동작합니다.")
    print("="*65 + "\n")

    # 0. 실행 모드 선택
    mode_input = input("실행할 작업을 선택하세요 (1: 블로그 댓글 소통, 2: 내 블로그 댓글 자동 답변): ").strip()
    if mode_input == "2":
        _run_comment_mode()
        return

    # 1. 키워드 입력
    keyword_input = input(f"1. 검색할 키워드를 입력하세요 (기본값: '{DEFAULT_KEYWORD}'): ").strip()
    keyword = keyword_input if keyword_input else DEFAULT_KEYWORD

    # 2. 방문 글 개수 입력
    count_input = input(f"2. 방문할 글 개수를 입력하세요 (기본값: {DEFAULT_MAX_POSTS}개, 안전을 위해 5~10 권장): ").strip()
    try:
        max_posts = int(count_input) if count_input else DEFAULT_MAX_POSTS
        if max_posts <= 0:
            max_posts = DEFAULT_MAX_POSTS
    except ValueError:
        max_posts = DEFAULT_MAX_POSTS

    print(f"\n[실행 준비] 키워드: '{keyword}' | 방문 목표: {max_posts}개")
    print("브라우저가 열리면 작업을 시작합니다...\n")

    try:
        bot = NaverBlogBot(keyword=keyword, max_posts=max_posts)
        bot.run()
    except KeyboardInterrupt:
        print("\n[중단] 사용자에 의해 프로그램이 중단되었습니다.")
    except Exception as e:
        print(f"\n[오류 발생] 프로그램을 실행하는 중 문제가 발생했습니다: {e}")

if __name__ == "__main__":
    main()
