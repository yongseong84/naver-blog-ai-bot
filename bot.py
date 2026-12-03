import time
import random
import re
from urllib.parse import quote, urlparse
from playwright.sync_api import sync_playwright, BrowserContext, Page

try:
    from config import (
        BROWSER_PROFILE_DIR,
        DEFAULT_KEYWORD,
        DEFAULT_MAX_POSTS,
        MIN_DELAY_SECONDS,
        MAX_DELAY_SECONDS,
        ENABLE_COMMENT,
        ENABLE_NEIGHBOR,
        DEFAULT_NEIGHBOR_MESSAGE
    )
    from gemini_helper import GeminiCommentGenerator
except ModuleNotFoundError:
    from naver_blog_bot.config import (
        BROWSER_PROFILE_DIR,
        DEFAULT_KEYWORD,
        DEFAULT_MAX_POSTS,
        MIN_DELAY_SECONDS,
        MAX_DELAY_SECONDS,
        ENABLE_COMMENT,
        ENABLE_NEIGHBOR,
        DEFAULT_NEIGHBOR_MESSAGE
    )
    from naver_blog_bot.gemini_helper import GeminiCommentGenerator


class NaverBlogBot:
    """네이버 블로그 검색, 본문 분석, 맞춤 댓글 및 이웃 신청 자동화 봇"""

    def __init__(
        self,
        keyword: str = DEFAULT_KEYWORD,
        max_posts: int = DEFAULT_MAX_POSTS,
        log_callback=None,
        progress_callback=None,
        stop_check=None,
        enable_comment: bool = ENABLE_COMMENT,
        enable_neighbor: bool = ENABLE_NEIGHBOR,
        min_delay: int = MIN_DELAY_SECONDS,
        max_delay: int = MAX_DELAY_SECONDS
    ):
        self.keyword = keyword
        self.max_posts = max_posts
        self.log_callback = log_callback
        self.progress_callback = progress_callback
        self.stop_check = stop_check
        self.enable_comment = enable_comment
        self.enable_neighbor = enable_neighbor
        self.min_delay = min_delay
        self.max_delay = max_delay

        self.gemini = GeminiCommentGenerator()
        self.log(f"[초기화 완료] AI 엔진: {self.gemini.mode} | 키워드: '{self.keyword}' | 목표: {self.max_posts}개")

    def log(self, msg: str):
        """콘솔 출력 및 GUI 콜백에 로그 전달"""
        print(msg)
        if self.log_callback:
            try:
                self.log_callback(msg)
            except Exception:
                pass

    def update_progress(self, current: int, total: int, status: str):
        """진행 상태 업데이트"""
        if self.progress_callback:
            try:
                self.progress_callback(current, total, status)
            except Exception:
                pass

    def run(self):
        """봇 전체 라이프사이클 실행"""
        with sync_playwright() as p:
            self.log("[브라우저 구동] 모바일 에뮬레이션 및 로컬 세션 프로필 로딩 중...")
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(BROWSER_PROFILE_DIR),
                headless=False,
                viewport={"width": 430, "height": 932},
                user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
                locale="ko-KR",
                args=["--disable-blink-features=AutomationControlled"]
            )

            page = context.new_page()

            try:
                # 1. 로그인 상태 확인 (자동 감지)
                if not self._ensure_login(page):
                    return

                if self._is_stopped():
                    return

                # 2. 키워드 검색
                self.update_progress(0, self.max_posts, "블로그 검색 중...")
                post_urls = self._search_blog_posts(page, self.keyword, self.max_posts)
                if not post_urls:
                    self.log("[알림] 수집된 블로그 글이 없습니다.")
                    self.update_progress(0, self.max_posts, "검색 결과 없음")
                    return

                self.log(f"\n총 {len(post_urls)}개의 블로그 글 순회를 시작합니다.\n" + "="*50)

                # 3. 각 글 순회
                success_count = 0
                for idx, url in enumerate(post_urls, 1):
                    if self._is_stopped():
                        self.log("[중지] 사용자에 의해 작업이 중단되었습니다.")
                        break

                    self.update_progress(idx, len(post_urls), f"[{idx}/{len(post_urls)}] 블로그 방문 및 AI 분석 중...")
                    self.log(f"\n[{idx}/{len(post_urls)}] 작업 대상: {url}")

                    try:
                        self._process_single_post(page, url)
                        success_count += 1
                    except Exception as e:
                        self.log(f"  [작업 오류] 글 처리 중 오류 발생 (건너뜀): {e}")

                    # 랜덤 딜레이
                    if idx < len(post_urls) and not self._is_stopped():
                        rest_time = random.uniform(self.min_delay, self.max_delay)
                        self.update_progress(idx, len(post_urls), f"안전 대기 중 ({rest_time:.1f}초)...")
                        self.log(f"  [안전 딜레이] 보안 감지 방지를 위해 {rest_time:.1f}초 대기합니다...")
                        self._sleep_with_stop_check(rest_time)

                self.update_progress(len(post_urls), len(post_urls), "모든 작업 완료!")
                self.log("\n" + "="*50 + f"\n[완료] 총 {len(post_urls)}개 중 {success_count}개 처리 완료!")

            finally:
                context.close()
                self.log("[브라우저 종료] 세션 저장 완료.")

    def _is_stopped(self) -> bool:
        return bool(self.stop_check and self.stop_check())

    def _sleep_with_stop_check(self, seconds: float):
        """중지 요청을 감지할 수 있는 분할 sleep"""
        end_time = time.time() + seconds
        while time.time() < end_time:
            if self._is_stopped():
                break
            time.sleep(0.5)

    def _ensure_login(self, page: Page) -> bool:
        """네이버 로그인 여부를 확인하고 미로그인 시 자동 감지 대기"""
        self.log("[로그인 확인] 네이버 로그인 세션을 검사 중입니다...")
        page.goto("https://m.naver.com", wait_until="domcontentloaded")
        page.wait_for_timeout(2000)

        # 쿠키 기반 로그인 여부 확인
        cookies = page.context.cookies()
        is_logged_in = any(c['name'] in ['NID_AUT', 'NID_SES'] for c in cookies)

        if not is_logged_in:
            self.log("\n" + "!"*60)
            self.log("【네이버 로그인 안내】")
            self.log("현재 네이버에 로그인되어 있지 않습니다.")
            self.log("열린 브라우저 창에서 [네이버 로그인]을 직접 진행해 주세요.")
            self.log("로그인이 완료되면 자동으로 감지하여 바로 다음 단계로 진행합니다.")
            self.log("!"*60 + "\n")

            page.goto("https://nid.naver.com/nidlogin.login")

            # 로그인 완료될 때까지 최대 3분 대기 (자동 감지)
            for _ in range(120):
                if self._is_stopped():
                    self.log("[중지] 로그인 대기 중 작업이 취소되었습니다.")
                    return False
                time.sleep(1.5)
                cookies = page.context.cookies()
                if any(c['name'] in ['NID_AUT', 'NID_SES'] for c in cookies):
                    is_logged_in = True
                    break

            if is_logged_in:
                self.log("[확인 완료] 네이버 로그인이 감지되었습니다! 세션이 영구 저장되었습니다.\n")
                time.sleep(1.5)
                return True
            else:
                self.log("[시간 초과] 3분 동안 로그인이 완료되지 않아 작업을 중단합니다.")
                return False
        else:
            self.log("[로그인 완료] 기존 저장된 네이버 세션으로 자동 시작합니다.")
            return True

    def _search_blog_posts(self, page: Page, keyword: str, limit: int) -> list:
        """모바일 네이버에서 키워드 검색 후 최신 블로그 글 링크 수집"""
        self.log(f"[검색 진행] 네이버 블로그에서 '{keyword}' 검색 중...")
        encoded_kw = quote(keyword)
        search_url = f"https://m.search.naver.com/search.naver?where=m_blog&query={encoded_kw}&sm=mtb_opt&nso=so:dd"
        page.goto(search_url, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)

        post_urls = []
        links = page.locator("a[href*='blog.naver.com']").all()

        for link in links:
            href = link.get_attribute("href")
            if not href:
                continue

            match = re.search(r"blog\.naver\.com/([a-zA-Z0-9_-]+)/(\d+)", href)
            if match:
                blog_id, log_no = match.group(1), match.group(2)
                clean_url = f"https://m.blog.naver.com/{blog_id}/{log_no}"
                if clean_url not in post_urls:
                    post_urls.append(clean_url)
                    if len(post_urls) >= limit:
                        break

        self.log(f"  총 {len(post_urls)}개의 유효한 블로그 글을 찾았습니다.")
        return post_urls

    def _process_single_post(self, page: Page, url: str):
        """단일 블로그 방문 -> 본문 추출 -> Gemini 댓글 생성 및 등록 -> 이웃 신청"""
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(2500)

        self._human_scroll(page)

        title, content = self._extract_post_content(page)
        if not content:
            self.log("  -> 본문 내용을 읽을 수 없어 건너뜁니다.")
            return

        self.log(f"  - 글 제목: {title[:40]}...")
        self.log(f"  - 본문 길이: 약 {len(content)}자 추출 완료")

        if self.enable_comment and not self._is_stopped():
            self._leave_comment(page, title, content)

        if self.enable_neighbor and not self._is_stopped():
            self._request_neighbor(page)

    def _extract_post_content(self, page: Page) -> tuple:
        title = ""
        for selector in [".se-title-text", ".se_title", ".tit_h3", "h3", ".post_title"]:
            if page.locator(selector).count() > 0:
                title = page.locator(selector).first.inner_text().strip()
                break

        if not title:
            title = page.title()

        content = ""
        for selector in [".se-main-container", ".post_ct", "#postViewArea", "div[id*='post-view']"]:
            if page.locator(selector).count() > 0:
                content = page.locator(selector).first.inner_text().strip()
                break

        return title, content

    def _leave_comment(self, page: Page, title: str, content: str):
        self.log("  - [AI 분석] Antigravity 맞춤형 댓글 작성 요청 중...")
        ai_comment = self.gemini.generate_comment(title, content)
        self.log(f"    생성된 댓글: \"{ai_comment}\"")

        try:
            comment_btn = page.locator("a:has-text('댓글'), button:has-text('댓글'), .btn_comment").first
            if comment_btn.count() == 0 or not comment_btn.is_visible():
                self.log("    [스킵] 이 글은 댓글창이 닫혀 있거나 버튼을 찾을 수 없습니다.")
                return

            comment_btn.click()
            page.wait_for_timeout(1500)

            input_box = page.locator("textarea.u_cbox_text, .u_cbox_write_box textarea, div[class*='u_cbox_inbox'] textarea").first
            if input_box.count() == 0:
                self.log("    [스킵] 댓글 작성 권한이 없거나 댓글이 차단되어 있습니다.")
                return

            input_box.click()
            page.wait_for_timeout(500)
            input_box.fill(ai_comment)
            page.wait_for_timeout(800)

            submit_btn = page.locator("button.u_cbox_btn_upload, button:has-text('등록')").first
            if submit_btn.count() > 0 and submit_btn.is_enabled():
                submit_btn.click()
                self.log("    ✓ [성공] 댓글이 정상 등록되었습니다.")
                page.wait_for_timeout(2000)
            else:
                self.log("    [실패] 등록 버튼을 누를 수 없습니다.")

        except Exception as e:
            self.log(f"    [댓글 작성 오류] {e}")

    def _request_neighbor(self, page: Page):
        try:
            buddy_btn = page.locator("button:has-text('이웃추가'), a:has-text('이웃추가'), .btn_buddy").first
            if buddy_btn.count() == 0 or not buddy_btn.is_visible():
                return

            btn_text = buddy_btn.inner_text().strip()
            if "이웃추가" in btn_text:
                buddy_btn.click()
                page.wait_for_timeout(1500)

                both_neighbor_radio = page.locator("input[type='radio'][value*='both'], label:has-text('서로이웃')").first
                if both_neighbor_radio.count() > 0 and both_neighbor_radio.is_enabled():
                    both_neighbor_radio.click()
                    page.wait_for_timeout(500)

                next_btn = page.locator("button:has-text('다음'), a:has-text('다음')").first
                if next_btn.count() > 0:
                    next_btn.click()
                    page.wait_for_timeout(1000)

                    msg_box = page.locator("textarea").first
                    if msg_box.count() > 0 and msg_box.is_visible():
                        msg_box.fill(DEFAULT_NEIGHBOR_MESSAGE)

                    confirm_btn = page.locator("button:has-text('확인'), button:has-text('신청')").first
                    if confirm_btn.count() > 0:
                        confirm_btn.click()
                        self.log("    ✓ [성공] 서로이웃 신청을 보냈습니다.")
                        page.wait_for_timeout(1500)
                else:
                    self.log("    ✓ [성공] 이웃 추가가 완료되었습니다.")

        except Exception:
            pass

    def _human_scroll(self, page: Page):
        for _ in range(random.randint(2, 4)):
            scroll_step = random.randint(300, 600)
            page.mouse.wheel(0, scroll_step)
            time.sleep(random.uniform(0.6, 1.2))
