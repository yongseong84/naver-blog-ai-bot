import os
from pathlib import Path
from dotenv import load_dotenv

# .env 로드
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# 1. 인증 설정
# Google Antigravity 세션이 PC에 로그인되어 있으면 자동으로 사용됩니다. (API 키 불필요)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

# 2. 브라우저 세션 저장 경로 (네이버 로그인 정보 유지)
BROWSER_PROFILE_DIR = BASE_DIR / "naver_browser_profile"

# 3. 안전 자동화 기본 설정
DEFAULT_KEYWORD = "일상 소통"      # 기본 검색 키워드
DEFAULT_MAX_POSTS = 5            # 1회 실행당 최대 방문 글 수 (안전을 위해 5~10 권장)
MIN_DELAY_SECONDS = 7            # 글 간 최소 대기 시간 (초)
MAX_DELAY_SECONDS = 14           # 글 간 최대 대기 시간 (초)

# 4. 기능 활성화 여부
ENABLE_COMMENT = True            # 맞춤형 댓글 작성 활성화
ENABLE_NEIGHBOR = True           # 이웃 추가 활성화 (이미 이웃이면 스킵)

# 5. 서로이웃 신청 기본 메시지
DEFAULT_NEIGHBOR_MESSAGE = "안녕하세요! 블로그 글 정독하고 갑니다. 서로 소통하며 친하게 지내고 싶어 이웃 신청드려요 :)"

# 6. 댓글 자동 답변 설정
#    - 최초 실행 시 기존 댓글을 '기준선'으로 저장하고 그 이후 새로 달린 댓글만 답변합니다.
#    - 네이버 블로그는 댓글 API를 제공하지 않아 브라우저 자동화(Playwright)로 동작합니다.
COMMENT_LIST_URL = ""                      # 비워두면 블로그 관리 화면에서 '댓글' 메뉴를 자동 탐색
COMMENT_POLL_INTERVAL_MINUTES = 30         # 자동 감시 모드의 확인 주기(분)
MAX_REPLIES_PER_RUN = 3                   # 1회 실행당 최대 답변 수 (과도한 자동화는 스팸으로 보일 수 있음)
REPLY_MIN_DELAY_SECONDS = 10              # 댓글 간 최소 대기(초)
REPLY_MAX_DELAY_SECONDS = 25              # 댓글 간 최대 대기(초)
COMMENT_DRY_RUN = False                   # True면 실제 등록 없이 생성될 답변만 미리 보여줌
COMMENT_STATE_FILE = BASE_DIR / "comment_state.json"   # 처리 이력(중복 방지) 저장 파일
COMMENT_MAX_LENGTH = 500                  # 답변 최대 길이(네이버 댓글 입력 제한 고려)
COMMENT_BASELINE_ON_FIRST_RUN = True      # 최초 실행 시 기존 댓글을 기준선으로 저장
