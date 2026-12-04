import re
from unicodedata import normalize


AI_SCOPE = "accepting-ai-topic-v1"

# ASCII boundaries allow Korean particles (AI를, AI공모전) without matching
# unrelated English words such as chair or railway.
AI_TOPIC = re.compile(
    r"(?<![A-Za-z0-9.@])(?:AI|A\.I\.|ML|DL|LLM|GPT(?:[- ]?\d[\w.-]*)?|"
    r"GenAI|Generative\s+AI|ChatGPT|OpenAI|Gemini|Claude|Copilot|"
    r"DALL[-· ]?E(?:[- ]?\d+)?|Stable\s+Diffusion|Midjourney|Suno|Sora)(?![A-Za-z0-9])|"
    r"인공\s*지능|생성\s*형|머신\s*러닝|기계\s*학습|딥\s*러닝|심층\s*학습|"
    r"(?:거대|대규모)\s*언어\s*모델|인공\s*신경망|에이아이|"
    r"챗\s*(?:GPT|지피티)|제미나이|클로드|코파일럿|미드저니|스테이블\s*디퓨전|"
    r"프롬프트|프롬프톤|"
    r"\bartificial\s+intelligence\b|\bmachine\s+learning\b|"
    r"\bdeep\s+learning\b|\blarge\s+language\s+models?\b",
    re.IGNORECASE,
)
PROGRAM = re.compile(r"수강생|교육생|부트캠프|설명회|특강|채용\s*공고|서포터즈|포럼|세미나|컨설팅|컨퍼런스|박람회|베타\s*테스터|발표회|학습주간|작가\s*모집")
COMPETITION = re.compile(r"공모|경진|경연|챌린지|대회|해커톤|메이커톤|드래프톤|프롬프톤|데이터톤|솔버톤|영상제|가요제|문학상|어워즈|hackathon|competition|challenge|contest|awards?", re.I)
USAGE_NOTICE = re.compile(
    r"(?:사용|활용|이용)\s*(?:이|은|는|을|를)?\s*(?:가능|허용|금지|불가|불허|제한)|"
    r"(?:사용|활용|이용)\s*(?:여부|시|한\s*경우).{0,30}(?:표기|표시|명시|기재|제출)|"
    r"(?:사용|활용|이용)한.{0,30}(?:불가|금지|불허)|"
    r"(?:AI|인공지능).{0,20}(?:사용|활용|이용|제작|생성|참여).{0,30}(?:금지|불가|불허|무효|제외|않은)|"
    r"(?:출품|참여|제출|응모|생성|이용|활용|사용|제작).{0,45}(?:할\s*수\s*없|할\s*수\s*있|출품\s*가능|제작\s*가능|심사되지\s*않|접수를\s*받지)|"
    r"(?:AI\s*생성작|표절|도용|모방작).{0,60}(?:취소|회수)|"
    r"(?:조력|도움).{0,15}받지\s*않|"
    r"(?:AI|인공지능).{0,80}(?:문법|명확.{0,10}기재|원본\s*파일|분쟁|침해|만들어도|모두\s*가능|선택\s*사항|제작되었습니다)",
    re.IGNORECASE,
)
INCIDENTAL_AI = re.compile(
    r"인공지능팩토리|(?:주최|주관|운영|후원|문의|협찬)\s*[:：]|"
    r"원본\s*파일|수정\s*가능한|Adobe\s+Illustrator|일러스트|"
    r"이용권|크레딧|활용도\s*확인서|활용\s*여부|제작\s*증빙|"
    r"AI\s*(?:3줄\s*요약|해시태그)|Made\s+with|https?://|[\w.+-]+@[\w.-]+",
    re.IGNORECASE,
)
NOTICE_HEADING = re.compile(r"[\s■※*\-]*(?:생성\s*형\s*)?(?:AI|인공지능)\s*(?:활용|사용|이용)\s*(?:안내|규정)?\s*[:：]?", re.I)
TOPIC_HEADING = re.compile(r"^[\s■□※*\-]*(?:공모|응모|연구)?\s*(?:주제|과제|테마)\s*[:：]")


def text(value):
    return normalize("NFKC", value or "")


def ai_candidate(title, category=None):
    """Read contest details even when only their description mentions AI."""
    title = text(title)
    return not (PROGRAM.search(title) and not COMPETITION.search(title))


def ai_contest(title, category=None, description=""):
    if not ai_candidate(title, category):
        return False
    if AI_TOPIC.search(text(title)):
        return True
    if not COMPETITION.search(text(title) + "\n" + text(description)):
        return False
    # General contests often mention AI only in rules about permitted tools or
    # disclosure. Those notices do not make AI the contest's subject.
    for sentence in re.split(r"[\n;。]|(?<=[.!?])\s+", text(description)):
        if AI_TOPIC.search(sentence) and (TOPIC_HEADING.search(sentence) or (
                not USAGE_NOTICE.search(sentence) and not INCIDENTAL_AI.search(sentence)
                and not NOTICE_HEADING.fullmatch(sentence))):
            return True
    # A mixed site taxonomy such as IT/AI/데이터 is shared by non-AI contests.
    # Only accept a category on its own when each listed field relates to AI.
    fields = [part.strip() for part in re.split(r"[/,|·•]", text(category)) if part.strip()]
    return bool(fields) and all(AI_TOPIC.search(part) for part in fields)
