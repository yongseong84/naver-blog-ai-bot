import os
import sys
import threading
import datetime
import customtkinter as ctk
from playwright.sync_api import sync_playwright

# 경로 설정
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

from config import (
    DEFAULT_KEYWORD,
    DEFAULT_MAX_POSTS,
    MIN_DELAY_SECONDS,
    MAX_DELAY_SECONDS,
    ENABLE_COMMENT,
    ENABLE_NEIGHBOR,
    BROWSER_PROFILE_DIR,
    COMMENT_POLL_INTERVAL_MINUTES,
    COMMENT_DRY_RUN,
    COMMENT_BASELINE_ON_FIRST_RUN,
)
from bot import NaverBlogBot
from gemini_helper import GeminiCommentGenerator
from comment_engine import CommentReplyEngine, collect_and_reply_once, watch_comments

# Google Material You 테마 팔레트
GOOGLE_BLUE = "#1A73E8"
GOOGLE_BLUE_HOVER = "#1557B0"
GOOGLE_GREEN = "#34A853"
GOOGLE_GREEN_BG = "#133E26"
GOOGLE_RED = "#EA4335"
GOOGLE_RED_HOVER = "#C5221F"
GOOGLE_GREY_BTN = "#3C4043"
GOOGLE_GREY_HOVER = "#4F5356"
CARD_BG = "#202124"
DARK_BG = "#131314"
BORDER_COLOR = "#3C4043"


class GoogleStyleBlogBotApp(ctk.CTk):
    """Google Material You / Material Design 3 스타일의 네이버 블로그 AI 자동화 GUI"""

    def __init__(self):
        super().__init__()

        # 윈도우 기본 설정
        self.title("Google Antigravity - Naver Blog AI Assistant")
        self.geometry("820x780")
        self.minsize(760, 700)

        ctk.set_appearance_mode("Dark")
        ctk.set_default_color_theme("blue")
        self.configure(fg_color=DARK_BG)

        # 실행 제어 플래그
        self.is_running = False
        self.stop_requested = False
        self.bot_thread = None

        # UI 생성
        self._create_header()
        self._create_main_content()

        # 안내 로그 출력
        self.append_log("Google Antigravity AI 블로그 어시스턴트가 준비되었습니다.")
        self.append_log("Google 계정 로그인 세션으로 자동 인증되었습니다 (API 키 불필요).")

    def _create_header(self):
        """구글 스타일 상단 헤더 및 상태 배지"""
        header_frame = ctk.CTkFrame(self, fg_color="transparent")
        header_frame.pack(fill="x", padx=25, pady=(20, 10))

        # 로고 타이틀 영역
        title_box = ctk.CTkFrame(header_frame, fg_color="transparent")
        title_box.pack(side="left")

        logo_label = ctk.CTkLabel(
            title_box,
            text="Google Antigravity",
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"),
            text_color=GOOGLE_BLUE
        )
        logo_label.pack(side="left")

        sub_label = ctk.CTkLabel(
            title_box,
            text=" Blog AI Bot",
            font=ctk.CTkFont(family="Segoe UI", size=22),
            text_color="#E8EAED"
        )
        sub_label.pack(side="left")

        # Antigravity 인증 상태 배지 (Pill Badge)
        status_badge = ctk.CTkFrame(
            header_frame,
            fg_color=GOOGLE_GREEN_BG,
            corner_radius=20,
            border_width=1,
            border_color=GOOGLE_GREEN
        )
        status_badge.pack(side="right", pady=2)

        badge_text = ctk.CTkLabel(
            status_badge,
            text="● Antigravity 세션 연결됨",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=GOOGLE_GREEN,
            padx=14,
            pady=4
        )
        badge_text.pack()

    def _create_main_content(self):
        """메인 카드 레이아웃 구성"""
        # 1. 설정 카드 (Settings Card)
        settings_card = ctk.CTkFrame(
            self,
            fg_color=CARD_BG,
            corner_radius=16,
            border_width=1,
            border_color=BORDER_COLOR
        )
        settings_card.pack(fill="x", padx=25, pady=8)

        # 카드 타이틀
        card_title = ctk.CTkLabel(
            settings_card,
            text="작업 설정 (Task Settings)",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color="#E8EAED"
        )
        card_title.pack(anchor="w", padx=20, pady=(15, 10))

        # 키워드 입력 행
        kw_frame = ctk.CTkFrame(settings_card, fg_color="transparent")
        kw_frame.pack(fill="x", padx=20, pady=5)

        kw_label = ctk.CTkLabel(
            kw_frame,
            text="검색 키워드",
            font=ctk.CTkFont(size=13, weight="bold"),
            width=90,
            anchor="w",
            text_color="#9AA0A6"
        )
        kw_label.pack(side="left")

        self.keyword_entry = ctk.CTkEntry(
            kw_frame,
            placeholder_text="예: 일상 소통, 맛집 탐방, 재테크, IT 트렌드 등",
            font=ctk.CTkFont(size=13),
            height=38,
            corner_radius=10,
            border_color=BORDER_COLOR
        )
        self.keyword_entry.insert(0, DEFAULT_KEYWORD)
        self.keyword_entry.pack(side="left", fill="x", expand=True, padx=(10, 0))

        # 방문 글 수 슬라이더 행
        count_frame = ctk.CTkFrame(settings_card, fg_color="transparent")
        count_frame.pack(fill="x", padx=20, pady=(10, 5))

        count_label = ctk.CTkLabel(
            count_frame,
            text="방문 글 수",
            font=ctk.CTkFont(size=13, weight="bold"),
            width=90,
            anchor="w",
            text_color="#9AA0A6"
        )
        count_label.pack(side="left")

        self.count_slider = ctk.CTkSlider(
            count_frame,
            from_=1,
            to=20,
            number_of_steps=19,
            command=self._on_slider_change,
            button_color=GOOGLE_BLUE,
            button_hover_color=GOOGLE_BLUE_HOVER,
            progress_color=GOOGLE_BLUE
        )
        self.count_slider.set(DEFAULT_MAX_POSTS)
        self.count_slider.pack(side="left", fill="x", expand=True, padx=10)

        self.count_val_label = ctk.CTkLabel(
            count_frame,
            text=f"{DEFAULT_MAX_POSTS}개 (권장)",
            font=ctk.CTkFont(size=13, weight="bold"),
            width=80,
            text_color="#8AB4F8"
        )
        self.count_val_label.pack(side="left")

        # 체크박스 옵션 행
        opt_frame = ctk.CTkFrame(settings_card, fg_color="transparent")
        opt_frame.pack(fill="x", padx=20, pady=(10, 15))

        self.comment_chk = ctk.CTkCheckBox(
            opt_frame,
            text="AI 맞춤형 댓글 작성",
            font=ctk.CTkFont(size=13),
            checkmark_color="#FFFFFF",
            fg_color=GOOGLE_BLUE,
            hover_color=GOOGLE_BLUE_HOVER
        )
        self.comment_chk.select()
        self.comment_chk.pack(side="left", padx=(95, 20))

        self.neighbor_chk = ctk.CTkCheckBox(
            opt_frame,
            text="이웃/서로이웃 신청",
            font=ctk.CTkFont(size=13),
            checkmark_color="#FFFFFF",
            fg_color=GOOGLE_BLUE,
            hover_color=GOOGLE_BLUE_HOVER
        )
        self.neighbor_chk.select()
        self.neighbor_chk.pack(side="left")

        # 1-1. 댓글 자동 답변 카드
        self._create_comment_card()

        # 2. 제어 버튼 영역 (Controls)
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(fill="x", padx=25, pady=8)

        self.start_btn = ctk.CTkButton(
            btn_frame,
            text="▶  작업 시작하기",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=GOOGLE_BLUE,
            hover_color=GOOGLE_BLUE_HOVER,
            height=44,
            corner_radius=22,
            command=self.start_bot
        )
        self.start_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.stop_btn = ctk.CTkButton(
            btn_frame,
            text="⏹  중지",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=GOOGLE_RED,
            hover_color=GOOGLE_RED_HOVER,
            height=44,
            corner_radius=22,
            state="disabled",
            command=self.stop_bot
        )
        self.stop_btn.pack(side="left", padx=6)

        self.login_btn = ctk.CTkButton(
            btn_frame,
            text="🔑 네이버 로그인 관리",
            font=ctk.CTkFont(size=13),
            fg_color=GOOGLE_GREY_BTN,
            hover_color=GOOGLE_GREY_HOVER,
            height=44,
            corner_radius=22,
            command=self.open_login_browser
        )
        self.login_btn.pack(side="left", padx=(6, 0))

        # 3. 실시간 모니터링 카드 (Monitoring & Logs Card)
        log_card = ctk.CTkFrame(
            self,
            fg_color=CARD_BG,
            corner_radius=16,
            border_width=1,
            border_color=BORDER_COLOR
        )
        log_card.pack(fill="both", expand=True, padx=25, pady=(8, 20))

        # 카드 상단 상태 바
        log_header = ctk.CTkFrame(log_card, fg_color="transparent")
        log_header.pack(fill="x", padx=20, pady=(15, 8))

        self.status_label = ctk.CTkLabel(
            log_header,
            text="상태: 대기 중",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color="#8AB4F8"
        )
        self.status_label.pack(side="left")

        clear_btn = ctk.CTkButton(
            log_header,
            text="로그 비우기",
            width=75,
            height=26,
            font=ctk.CTkFont(size=11),
            fg_color="transparent",
            border_width=1,
            border_color=BORDER_COLOR,
            hover_color=GOOGLE_GREY_BTN,
            command=self.clear_logs
        )
        clear_btn.pack(side="right")

        # 프로그레스 바
        self.prog_bar = ctk.CTkProgressBar(
            log_card,
            height=6,
            corner_radius=3,
            progress_color=GOOGLE_BLUE
        )
        self.prog_bar.set(0)
        self.prog_bar.pack(fill="x", padx=20, pady=(0, 10))

        # 스크롤 가능한 실시간 로그 창
        self.log_textbox = ctk.CTkTextbox(
            log_card,
            font=ctk.CTkFont(family="Consolas", size=12),
            fg_color="#18191B",
            text_color="#E8EAED",
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR
        )
        self.log_textbox.pack(fill="both", expand=True, padx=20, pady=(0, 15))

    def _create_comment_card(self):
        """댓글 자동 답변 카드 (설정 + 실행 버튼)"""
        card = ctk.CTkFrame(
            self,
            fg_color=CARD_BG,
            corner_radius=16,
            border_width=1,
            border_color=BORDER_COLOR
        )
        card.pack(fill="x", padx=25, pady=(8, 0))

        ctk.CTkLabel(
            card,
            text="댓글 자동 답변 (Comment Auto-Reply)",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color="#E8EAED"
        ).pack(anchor="w", padx=20, pady=(15, 4))

        ctk.CTkLabel(
            card,
            text="블로그에 새로 달린 댓글만 골라 AI가 답글을 작성합니다. 최초 실행 시 기존 댓글은 기준선으로 저장됩니다.",
            font=ctk.CTkFont(size=11),
            text_color="#9AA0A6",
            wraplength=720,
            justify="left"
        ).pack(anchor="w", padx=20, pady=(0, 12))

        # 미리보기 / 기준선 옵션
        opt_frame = ctk.CTkFrame(card, fg_color="transparent")
        opt_frame.pack(fill="x", padx=20, pady=6)

        self.dry_run_chk = ctk.CTkCheckBox(
            opt_frame,
            text="미리보기 모드 (실제 등록 안 함)",
            font=ctk.CTkFont(size=12),
            checkmark_color="#FFFFFF",
            fg_color=GOOGLE_BLUE,
            hover_color=GOOGLE_BLUE_HOVER
        )
        self.dry_run_chk.select(COMMENT_DRY_RUN)
        self.dry_run_chk.pack(side="left", padx=(95, 20))

        self.baseline_chk = ctk.CTkCheckBox(
            opt_frame,
            text="최초 실행 시 기존 댓글 기준선 저장",
            font=ctk.CTkFont(size=12),
            checkmark_color="#FFFFFF",
            fg_color=GOOGLE_BLUE,
            hover_color=GOOGLE_BLUE_HOVER
        )
        self.baseline_chk.select(COMMENT_BASELINE_ON_FIRST_RUN)
        self.baseline_chk.pack(side="left")

        # 답변 개수 슬라이더
        count_frame = ctk.CTkFrame(card, fg_color="transparent")
        count_frame.pack(fill="x", padx=20, pady=(10, 6))

        ctk.CTkLabel(
            count_frame,
            text="1회 최대 답변",
            font=ctk.CTkFont(size=12, weight="bold"),
            width=90,
            anchor="w",
            text_color="#9AA0A6"
        ).pack(side="left")

        self.reply_count_slider = ctk.CTkSlider(
            count_frame,
            from_=1,
            to=10,
            number_of_steps=9,
            command=self._on_reply_count_change,
            button_color=GOOGLE_BLUE,
            button_hover_color=GOOGLE_BLUE_HOVER,
            progress_color=GOOGLE_BLUE
        )
        self.reply_count_slider.set(3)
        self.reply_count_slider.pack(side="left", fill="x", expand=True, padx=10)

        self.reply_count_label = ctk.CTkLabel(
            count_frame,
            text="3개",
            font=ctk.CTkFont(size=12, weight="bold"),
            width=60,
            text_color="#8AB4F8"
        )
        self.reply_count_label.pack(side="left")

        # 확인 주기 슬라이더
        interval_frame = ctk.CTkFrame(card, fg_color="transparent")
        interval_frame.pack(fill="x", padx=20, pady=(6, 14))

        ctk.CTkLabel(
            interval_frame,
            text="감시 주기",
            font=ctk.CTkFont(size=12, weight="bold"),
            width=90,
            anchor="w",
            text_color="#9AA0A6"
        ).pack(side="left")

        self.interval_slider = ctk.CTkSlider(
            interval_frame,
            from_=5,
            to=120,
            number_of_steps=23,
            command=self._on_interval_change,
            button_color=GOOGLE_BLUE,
            button_hover_color=GOOGLE_BLUE_HOVER,
            progress_color=GOOGLE_BLUE
        )
        self.interval_slider.set(COMMENT_POLL_INTERVAL_MINUTES)
        self.interval_slider.pack(side="left", fill="x", expand=True, padx=10)

        self.interval_label = ctk.CTkLabel(
            interval_frame,
            text=f"{COMMENT_POLL_INTERVAL_MINUTES}분",
            font=ctk.CTkFont(size=12, weight="bold"),
            width=60,
            text_color="#8AB4F8"
        )
        self.interval_label.pack(side="left")

        # 실행 버튼
        action_frame = ctk.CTkFrame(card, fg_color="transparent")
        action_frame.pack(fill="x", padx=20, pady=(0, 16))

        self.check_btn = ctk.CTkButton(
            action_frame,
            text="🔍  지금 댓글 확인",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=GOOGLE_GREEN,
            hover_color="#2E7D32",
            height=40,
            corner_radius=20,
            command=self.start_comment_check
        )
        self.check_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.watch_btn = ctk.CTkButton(
            action_frame,
            text="🔁  자동 감시 시작",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=GOOGLE_GREY_BTN,
            hover_color=GOOGLE_GREY_HOVER,
            height=40,
            corner_radius=20,
            command=self.toggle_watch
        )
        self.watch_btn.pack(side="left", padx=6)

    def _on_reply_count_change(self, value):
        self.reply_count_label.configure(text=f"{int(value)}개")

    def _on_interval_change(self, value):
        minutes = int(value)
        self.interval_label.configure(text=f"{minutes}분")

    def start_comment_check(self):
        """댓글을 한 번 확인하는 작업을 시작한다."""
        if self.is_running:
            self.append_log("[경고] 이미 다른 작업이 진행 중입니다.")
            return

        self.is_running = True
        self.stop_requested = False
        self.check_btn.configure(state="disabled")
        self.watch_btn.configure(state="disabled")
        self.prog_bar.set(0)
        self.status_label.configure(text="상태: 댓글 확인 중...")

        dry_run = bool(self.dry_run_chk.get())
        max_replies = int(self.reply_count_slider.get())
        baseline = bool(self.baseline_chk.get())

        self.append_log("=== 댓글 자동 답변 시작 ===")
        if dry_run:
            self.append_log("[미리보기 모드] 실제 답글은 등록되지 않습니다.")

        self.comment_thread = threading.Thread(
            target=self._run_comment_worker,
            args=(dry_run, max_replies, baseline),
            daemon=True
        )
        self.comment_thread.start()

    def toggle_watch(self):
        """자동 감시 모드 시작/중지 토글"""
        if self.is_running:
            self.stop_requested = True
            self.append_log("[요청] 댓글 감시를 중지합니다...")
            self.watch_btn.configure(state="disabled")
            return

        self.is_running = True
        self.stop_requested = False
        self.check_btn.configure(state="disabled")
        self.watch_btn.configure(state="normal", text="⏹  감시 중지")
        self.prog_bar.set(0)
        self.status_label.configure(text="상태: 댓글 감시 중...")

        dry_run = bool(self.dry_run_chk.get())
        max_replies = int(self.reply_count_slider.get())
        baseline = bool(self.baseline_chk.get())
        interval = int(self.interval_slider.get())

        self.append_log(f"=== 댓글 자동 감시 시작 (주기 {interval}분) ===")

        self.comment_thread = threading.Thread(
            target=self._run_watch_worker,
            args=(dry_run, max_replies, baseline, interval),
            daemon=True
        )
        self.comment_thread.start()

    def _run_comment_worker(self, dry_run, max_replies, baseline):
        try:
            with sync_playwright() as p:
                context = p.chromium.launch_persistent_context(
                    user_data_dir=str(BROWSER_PROFILE_DIR),
                    headless=False,
                    viewport={"width": 430, "height": 932},
                    user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15",
                    locale="ko-KR",
                    args=["--disable-blink-features=AutomationControlled"]
                )
                page = context.pages[0] if context.pages else context.new_page()
                self._run_comment_session(page, dry_run, max_replies, baseline)
                context.close()
        except Exception as e:
            self.append_log(f"[치명적 오류] 댓글 작업 중 에러 발생: {e}")
        finally:
            self.after(0, self._on_comment_finished)

    def _run_watch_worker(self, dry_run, max_replies, baseline, interval):
        try:
            with sync_playwright() as p:
                context = p.chromium.launch_persistent_context(
                    user_data_dir=str(BROWSER_PROFILE_DIR),
                    headless=False,
                    viewport={"width": 430, "height": 932},
                    user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15",
                    locale="ko-KR",
                    args=["--disable-blink-features=AutomationControlled"]
                )
                page = context.pages[0] if context.pages else context.new_page()

                def page_factory():
                    return page

                engine = self._build_engine(dry_run, max_replies, baseline)
                watch_comments(engine, page_factory, interval_minutes=interval)
                context.close()
        except Exception as e:
            self.append_log(f"[치명적 오류] 감시 모드 에러 발생: {e}")
        finally:
            self.after(0, self._on_comment_finished)

    def _run_comment_session(self, page, dry_run, max_replies, baseline):
        engine = self._build_engine(dry_run, max_replies, baseline)
        collect_and_reply_once(engine, page)

    def _build_engine(self, dry_run, max_replies, baseline):
        generator = GeminiCommentGenerator()
        self.append_log(f"AI 엔진: {generator.mode}")
        return CommentReplyEngine(
            generator=generator,
            log_callback=self.append_log,
            progress_callback=self.update_progress,
            stop_check=lambda: self.stop_requested,
            dry_run=dry_run,
            max_replies=max_replies,
            baseline_on_first_run=baseline,
        )

    def _on_comment_finished(self):
        self.is_running = False
        self.check_btn.configure(state="normal")
        self.watch_btn.configure(state="normal", text="🔁  자동 감시 시작")
        self.status_label.configure(text="상태: 댓글 작업 완료됨")

    def _on_slider_change(self, value):
        cnt = int(value)
        self.count_val_label.configure(text=f"{cnt}개" + (" (권장)" if cnt <= 10 else " (주의)"))

    def append_log(self, text: str):
        """스레드 안전한 실시간 로그 추가"""
        def _append():
            now = datetime.datetime.now().strftime("%H:%M:%S")
            self.log_textbox.insert("end", f"[{now}] {text}\n")
            self.log_textbox.see("end")

        self.after(0, _append)

    def update_progress(self, current: int, total: int, status_text: str):
        def _update():
            if total > 0:
                self.prog_bar.set(current / total)
            self.status_label.configure(text=f"상태: {status_text}")
        self.after(0, _update)

    def clear_logs(self):
        self.log_textbox.delete("1.0", "end")

    def start_bot(self):
        """작업 시작"""
        if self.is_running:
            return

        keyword = self.keyword_entry.get().strip()
        if not keyword:
            self.append_log("[경고] 검색할 키워드를 입력해 주세요.")
            return

        max_posts = int(self.count_slider.get())
        do_comment = bool(self.comment_chk.get())
        do_neighbor = bool(self.neighbor_chk.get())

        self.is_running = True
        self.stop_requested = False
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.prog_bar.set(0)

        self.append_log(f"=== 봇 작업 시작 (키워드: '{keyword}', 목표: {max_posts}개) ===")

        # 백그라운드 스레드에서 Playwright 실행 (GUI 멈춤 방지)
        self.bot_thread = threading.Thread(
            target=self._run_bot_worker,
            args=(keyword, max_posts, do_comment, do_neighbor),
            daemon=True
        )
        self.bot_thread.start()

    def _run_bot_worker(self, keyword, max_posts, do_comment, do_neighbor):
        try:
            bot = NaverBlogBot(
                keyword=keyword,
                max_posts=max_posts,
                log_callback=self.append_log,
                progress_callback=self.update_progress,
                stop_check=lambda: self.stop_requested,
                enable_comment=do_comment,
                enable_neighbor=do_neighbor
            )
            bot.run()
        except Exception as e:
            self.append_log(f"[치명적 오류] 작업 중 에러 발생: {e}")
        finally:
            self.after(0, self._on_bot_finished)

    def _on_bot_finished(self):
        self.is_running = False
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.status_label.configure(text="상태: 작업 완료됨")

    def stop_bot(self):
        """작업 중지 요청"""
        if not self.is_running:
            return
        self.stop_requested = True
        self.append_log("[요청] 사용자가 중지 버튼을 눌렀습니다. 현재 작업이 완료되는 대로 안전하게 종료합니다...")
        self.stop_btn.configure(state="disabled")

    def open_login_browser(self):
        """네이버 로그인 브라우저를 별도로 열어 미리 로그인할 수 있도록 지원"""
        def _login_worker():
            from playwright.sync_api import sync_playwright
            self.append_log("[네이버 로그인 관리] 로그인 전용 브라우저 창을 엽니다...")
            try:
                with sync_playwright() as p:
                    ctx = p.chromium.launch_persistent_context(
                        user_data_dir=str(BROWSER_PROFILE_DIR),
                        headless=False,
                        viewport={"width": 430, "height": 932},
                        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15",
                        locale="ko-KR",
                        args=["--disable-blink-features=AutomationControlled"]
                    )
                    page = ctx.new_page()
                    page.goto("https://nid.naver.com/nidlogin.login")
                    self.append_log("브라우저에서 로그인을 완료하신 후 브라우저 창을 닫아주세요.")

                    # 창이 닫힐 때까지 대기
                    while ctx.pages:
                        page.wait_for_timeout(1000)
                    ctx.close()
                self.append_log("[네이버 로그인 관리] 세션 저장이 완료되었습니다.")
            except Exception as e:
                self.append_log(f"[로그인 창 종료] {e}")

        threading.Thread(target=_login_worker, daemon=True).start()


def main():
    app = GoogleStyleBlogBotApp()
    app.mainloop()


if __name__ == "__main__":
    main()
