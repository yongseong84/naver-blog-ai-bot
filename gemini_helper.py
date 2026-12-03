import os
import re
import subprocess
from pathlib import Path
from shutil import which
try:
    from config import GEMINI_API_KEY
except ModuleNotFoundError:
    from naver_blog_bot.config import GEMINI_API_KEY


class GeminiCommentGenerator:
    """Google Antigravity 로그인 세션(기본) 또는 Gemini API를 활용해 블로그 본문을 분석하고 댓글을 생성하는 클래스"""

    def __init__(self):
        # 1. Google Antigravity 엔진(로그인 세션 기반) 우선 탐색
        self.agy_path = self._find_agy_executable()

        if self.agy_path:
            self.mode = "Google Antigravity (계정 로그인 세션 - API 키 불필요)"
            self.engine = "antigravity"
        elif GEMINI_API_KEY:
            try:
                from google import genai
                self.client = genai.Client(api_key=GEMINI_API_KEY)
                self.mode = "Google AI Studio (API 키 모드)"
                self.engine = "genai_api"
            except ImportError:
                raise RuntimeError("google-genai 패키지가 설치되어 있지 않습니다. pip install google-genai 를 실행하세요.")
        else:
            raise RuntimeError(
                "Google Antigravity 실행 엔진(agy) 또는 API 키를 찾을 수 없습니다.\n"
                "VS Code에서 Google Antigravity가 정상적으로 활성화되어 있는지 확인해 주세요."
            )

    @staticmethod
    def _find_agy_executable() -> str | None:
        """현재 시스템에서 Google Antigravity 실행 파일(agy.exe) 자동 탐색"""
        # 1) PATH 환경 변수 탐색
        path = which("agy")
        if path:
            return path

        # 2) 기본 사용자 디렉터리 경로 탐색
        user_home = Path.home()
        candidates = [
            user_home / ".gemini" / "bin" / "agy.exe",
            user_home / ".gemini" / "bin" / "agy",
            Path(os.environ.get("USERPROFILE", "")) / ".gemini" / "bin" / "agy.exe",
            Path(r"C:\Users\30003593\.gemini\bin\agy.exe"),
        ]
        for c in candidates:
            if c.exists():
                return str(c)
        return None

    def generate_comment(self, post_title: str, post_content: str) -> str:
        """블로그 제목과 본문을 읽고 진정성 있는 2~3문장 댓글 생성"""
        # 본문 핵심 1200자 추출
        trimmed_content = post_content[:1200].strip()

        prompt = f"""당신은 네이버 블로그를 방문해 이웃과 진정성 있게 소통하는 20~30대 한국인 블로거입니다.
아래 블로그 글의 [제목]과 [본문 내용]을 읽고, 글쓴이에게 친근하고 다정한 맞춤형 감상 댓글을 작성해주세요.

[블로그 정보]
- 제목: {post_title}
- 본문 발췌:
{trimmed_content}

[댓글 작성 필수 규칙]
1. 반드시 글 본문에서 다룬 구체적인 내용(장소, 음식, 경험, 감정, 사진 등)을 1가지 이상 직접 언급하세요.
2. 길이는 부담스럽지 않게 딱 2~3문장으로 끝내세요.
3. 기계적이거나 상투적인 홍보 문구(예: "좋은 글 잘 보고 갑니다", "이웃 신청하고 가요", "답방 와주세요", "포스팅 잘 봤습니다")는 절대로 쓰지 마세요.
4. 말투는 부드럽고 정중한 경어체(~네요!, ~하셨군요 :), ~인 것 같아요)를 사용하세요.
5. 이모지는 1~2개 정도만 자연스럽게 섞어 쓰세요.
6. 다른 설명 없이 오직 '댓글 내용'만 출력하세요."""

        if self.engine == "antigravity":
            return self._generate_with_antigravity(prompt)
        else:
            return self._generate_with_genai(prompt)

    def generate_reply(self, comment_author: str, comment_text: str) -> str:
        """블로그 글에 달린 댓글에 답글을 작성한다. (댓글 전용 프롬프트)"""
        prompt = f"""당신은 네이버 블로그를 운영하는 블로거입니다.
아래에 달린 댓글에 답글을 답니다.

[댓글 작성자] {comment_author}
[댓글 내용]
{comment_text[:800]}

[답글 작성 규칙]
1. 댓글에서 언급한 구체적인 내용(질문, 경험, 장소, 감정)을 최소 1가지 직접 짚어 답하세요.
2. 2~3문장, 150자 이내로 짧고 자연스럽게 작성하세요.
3. 질문이 있으면 반드시 그 질문에 답하세요.
4. "좋은 글 잘 보고 갑니다", "이웃 신청합니다" 같은 상투적인 인사만 단독으로 쓰지 마세요.
5. 이모지는 0~1개만, 과한 홍보·링크·연락처 언급은 피하세요.
6. 설명 없이 답글 내용만 출력하세요."""

        if self.engine == "antigravity":
            return self._generate_with_antigravity(prompt)
        else:
            return self._generate_with_genai(prompt)

    def _generate_with_antigravity(self, prompt: str) -> str:
        """Google Antigravity CLI(-p)를 호출하여 로그인된 계정 세션으로 댓글 생성"""
        try:
            cmd = [self.agy_path, "-p", prompt]
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=40,
                errors="replace"
            )
            if result.returncode == 0 and result.stdout.strip():
                comment = result.stdout.strip()
                # 불필요한 따옴표 제거
                comment = comment.strip('"').strip("'").strip()
                return comment
            else:
                print(f"    [Antigravity 응답 오류] {result.stderr.strip()}")
                return "포스팅 글 정독하고 갑니다! 유익한 정보 감사드려요 :)"
        except Exception as e:
            print(f"    [Antigravity 엔진 호출 오류] {e}")
            return "올려주신 내용 잘 읽고 갑니다. 오늘 하루도 좋은 일만 가득하세요!"

    def _generate_with_genai(self, prompt: str) -> str:
        """Gemini API 키를 통한 백업 생성"""
        try:
            response = self.client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt
            )
            comment = response.text.strip().strip('"').strip("'").strip()
            return comment
        except Exception as e:
            print(f"    [Gemini API 호출 예외] {e}")
            return "포스팅 글 정독하고 갑니다! 유익한 정보 감사드려요 :)"
