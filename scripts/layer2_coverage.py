"""2층 판정이 어느 줄을 봤는지 — 판정기(`judge_layer2.py`)와 발행 게이트가 함께 쓴다.

**왜 따로 두나.** 판정기는 호출마다 그 묶음의 한글 줄 해시를 판정 기록에 남기고,
게이트는 push 직전에 「이번 가지에서 새로 생긴 줄을 판정기가 다 봤나」를 그 기록으로
가른다. 두 곳이 줄을 다르게 자르거나 다르게 해시하면 판정한 줄도 안 본 줄로 나온다.
그래서 글 뽑기 · 줄 해시 · 기록 읽기를 이 파일 한 곳에 둔다.

**한글이 든 줄만 센다.** 구분선 · 빈 줄 · 코드 줄은 2층이 판정할 글이 아니다.

**기록은 14일까지만 믿는다** — 통과 기록(`check_record.py`)과 같은 기한이다.

**사람 확인** (2026-10-06 사용자 — 「규칙으로 잡고 llm 판단으로 잡고, 그래도 애매하면
사람한테 애스컬레이션」) — 판정기가 `decide: ask` 로 낸 지적은 판정 기록의 `asks` 에
줄 해시와 함께 남는다. 사용자가 답하면 답 기록(`ANSWERS`)에 그 줄 해시가 남는다.
**답은 문서가 아니라 줄에 묶는다** — 다른 줄을 고쳐도 받은 답이 살아 있어야 한 번
물은 것을 또 묻지 않는다. 짚은 표현을 고치면 그 지적은 사라진다(고친 것이다).
사람 확인과 답에는 14일 기한을 걸지 않는다 — 걸면 기다리기만 해도 막힘이 풀린다.

**고칠 지적도 처리 기록이 있어야 닫힌다** (2026-10-12) — 판정기가 `fix` 로 낸 지적은 판정
기록의 `fixes` 에 남고, 짚은 표현이 그 줄에 남아 있는 동안 열려 있다. 닫는 길은 셋이다 —
고침(표현이 사라짐 · 고친 줄은 게이트의 「판정기가 안 본 줄」이 다시 판정을 요구) · 세션이
지적마다 사유 코드와 근거를 적어 받지 않음(`DISMISSALS`) · 사람 확인으로 올림. 전에는 고칠
지적이 남아도 발행이 됐고, 그 틈으로 사실 확인이 필요한 지적이 사용자에게 안 갔다(고리 재현
시험 — 갈래별 자동 전환 5건과 「확인 필요」를 적은 고칠 지적 10건).
"""

from __future__ import annotations

import hashlib
import html.parser
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

LOG = Path(os.environ.get("KOREAN_QA_JUDGE_LOG")
           or Path.home() / ".claude" / "state" / "korean-layer2-judge.jsonl")


def fallback_log(log: Path) -> Path:
    """판정 기록(`log`)을 못 쓸 때 같은 줄을 대신 적는 곳 — 임시 폴더 아래 · 기록 경로마다 다른 이름.

    Codex 샌드박스(workspace-write)는 `~/.claude/state` 쓰기를 막고 임시 폴더는 연다. 기록 쓰기가 예외를 안
    받아 그 안의 실패 판정이 한 줄도 안 남았다(2026-10-14~20 · 2026-10-21 확인). 이름에 기록 경로의 해시를 넣어
    시험이 돌린 기록과 실사용 기록이 서로의 대신 적은 줄을 합치지 않게 한다.
    """
    tag = hashlib.sha256(str(log).encode("utf-8")).hexdigest()[:8]
    return Path(tempfile.gettempdir()) / f"korean-layer2-judge-fallback-{tag}.jsonl"

#: 사람 확인 지적에 사용자가 답한 기록 — 비용 장부(`LOG`)와 따로 둔다(장부 합계에 안 섞이게)
ANSWERS = Path(os.environ.get("KOREAN_QA_ANSWER_LOG")
               or Path.home() / ".claude" / "state" / "korean-layer2-answers.jsonl")
#: 사람 확인 표에 사용자가 적은 답 전부(고침까지) — 판정기가 다음 판정에서 따른다.
#: `ANSWERS` 는 「그대로」만 받아 지적을 닫는 곳이고, 이것은 지적을 닫지 않고 배우는 곳이다.
DECISIONS = Path(os.environ.get("KOREAN_QA_DECISION_LOG")
                 or Path.home() / ".claude" / "state" / "korean-layer2-decisions.jsonl")
#: 고칠 지적을 세션이 받지 않기로 했거나 사람 확인으로 올린 기록 — 지적마다 사유 코드와 근거.
#: 사람 확인 답(`ANSWERS`)과 따로 둔다 — 세션이 적는 곳이라 사람 확인을 닫지 못해야 한다.
DISMISSALS = Path(os.environ.get("KOREAN_QA_DISMISS_LOG")
                  or Path.home() / ".claude" / "state" / "korean-layer2-dismissals.jsonl")
#: 사용자 지시로 뜻을 일부러 바꾼 줄과 그 지시 원문 — 재판정이 지시 안의 뜻 변경은 짚지 않게 한다.
#: 세션이 적되 사용자가 한 말만 옮긴다(사람 확인 답과 같은 규칙).
INSTRUCTIONS = Path(os.environ.get("KOREAN_QA_INSTRUCTION_LOG")
                    or Path.home() / ".claude" / "state" / "korean-layer2-instructions.jsonl")
#: 세션이 자료로 확인하고 고친 사실 주장과 그 근거 — 재판정이 근거가 받치는 사실을 「확인 필요」로 다시 짚지 않게 한다.
#: 근거는 `evidence_problems` 가 파일과 인용을 대조한 것만 받는다.
EVIDENCE = Path(os.environ.get("KOREAN_QA_EVIDENCE_LOG")
                or Path.home() / ".claude" / "state" / "korean-layer2-evidence.jsonl")
FRESH_DAYS = 14
HANGUL = re.compile(r"[가-힣]")
#: 근거에 이 말이 있으면 문서 밖 자료로 확인할 사실이 걸린 지적으로 본다 — 판정기가 `check`
#: 칸을 비웠을 때의 보조 장치다(외부 검토 「문자열 검사는 보조로만」 · 2026-10-12).
NEEDS_CHECK = re.compile(r"확인(?:이)?\s?필요|확인해야|확인할 수 없|원문에서 확인|사람이 정해야"
                         r"|확인되지 않|검증(?:이)?\s?필요|알 수 없어 사람")
#: 고친 줄을 예전 줄의 자손으로 보는 글자 유사도 — 표현이 그 자손에 남아 있으면 안 고친 것이다
SUCCESSOR = 0.5
#: 판정 때와 지금의 줄 순서를 맞대어 찾은 「바뀐 자리」 안에서 자손으로 보는 글자 유사도 —
#: 자리가 이미 좁혀졌으므로 낮게 둔다(git 이력의 1:1 고친 줄 178쌍 중 97% 가 0.3 이상 · 2026-10-13)
IN_PLACE = 0.3


class _Text(html.parser.HTMLParser):
    """HTML 에서 사람이 읽는 글만 줄 단위로 뽑는다 — script·style 은 뺀다."""

    # button — 단추 글자가 앞 문장에 붙어 「실제로 걸린 문장 넷멈춤」으로 읽혀 판정기가
    # 「작업 흔적」이라고 사람에게 넘겼다(2026-10-07 사례집의 슬라이드 멈춤 단추).
    BLOCK = {"p", "li", "dd", "dt", "td", "th", "tr", "h1", "h2", "h3", "h4",
             "h5", "h6", "div", "section", "article", "br", "pre", "blockquote", "button"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in HEADINGS:           # 제목 줄 표시 — 글에서는 지우고 줄 번호만 남긴다(`visible_lines`)
            self.parts.append("\n" + HEAD_MARK + tag[1])
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


HTML_SUFFIXES = (".html", ".htm")
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
HEAD_MARK = "\x00H"


def visible_lines(text: str) -> tuple[list[str], dict[int, int]]:
    """HTML 의 보이는 글 줄과 제목 줄 — (줄들, 줄 번호(1부터) → 제목 수준). 줄들은 `visible_text` 와 같다.

    재판정 창(fixed)이 HTML 에서도 제목 사슬을 실으려고 둔다 — 보이는 글에는 `#` 같은 표시가 없다(2026-10-20).
    """
    p = _Text()
    p.feed(text)
    lines, heads = [], {}
    for raw in "".join(p.parts).splitlines():
        level = None
        if raw.startswith(HEAD_MARK) and raw[len(HEAD_MARK):len(HEAD_MARK) + 1].isdigit():
            level, raw = int(raw[len(HEAD_MARK)]), raw[len(HEAD_MARK) + 1:]
        line = re.sub(r"\s+", " ", raw.replace(HEAD_MARK, "")).strip()
        if line:
            lines.append(line)
            if level:
                heads[len(lines)] = level
    return lines, heads


def visible_text(text: str, suffix: str) -> str:
    """판정에 넘기는 글 — HTML 은 보이는 글만, 나머지는 그대로."""
    if suffix.lower() in HTML_SUFFIXES:
        return "\n".join(visible_lines(text)[0])
    return text


def html_heads(path: Path, lines: list[str]) -> dict[int, int]:
    """그 HTML 파일의 제목 줄 — 지금 파일의 보이는 글이 `lines` 와 다르면(재생 등) 빈 사전."""
    try:
        got, heads = visible_lines(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return {}
    return heads if got == lines else {}


def read_doc(path: Path) -> str:
    return visible_text(path.read_text(encoding="utf-8", errors="replace"), path.suffix)


def line_key(line: str) -> str | None:
    """한글이 든 줄의 해시 · 아니면 None. 앞뒤 공백과 공백 개수는 무시한다."""
    if not HANGUL.search(line):
        return None
    return hashlib.sha256(re.sub(r"\s+", " ", line).strip().encode("utf-8")).hexdigest()[:12]


#: 줄 앞의 서식 표시 — 제목, 인용, 목록, 번호
FORM_MARK = re.compile(r"^\s*(?:#{1,6}\s+|>\s*|[-*+]\s+|\d+[.)]\s+)+")


def form_key(line: str) -> str | None:
    """서식만 다른 줄을 같게 보는 해시 — 줄 앞 목록, 번호, 제목, 인용 표시와 굵게, 기울임, 빈칸을 무시한다.

    (2026-11-12 다른 세션 인계 B1, B2) 문단을 목록으로 바꾸거나 굵은 머리를 떼는 구조 개편만으로 줄 해시가 바뀌어,
    판정기가 이미 본 줄을 다시 판정해 재판정 횟수가 쌓이고(사람 확인 13건, 3건, 2건, 1건) 닫은 지적이 다시 열렸다.
    """
    if not HANGUL.search(line):
        return None
    s = re.sub(r"[*_]", "", FORM_MARK.sub("", line))
    return "f" + hashlib.sha256(re.sub(r"\s+", " ", s).strip().encode("utf-8")).hexdigest()[:12]


def _bare(line: str) -> str:
    return re.sub(r"\s+", "", re.sub(r"[*_]", "", FORM_MARK.sub("", line)))


def words_kept(line: str, olds: list[str]) -> bool:
    """이 줄의 글이 모두 앞선 줄들에 이미 있었나 — 나누거나 합치거나 옮기기만 한 줄(서식, 빈칸 무시).

    (2026-11-12 다른 세션 인계 B2) 구조 개편에서 「판정할 새 줄」 335줄 가운데 94줄이 판정한 줄의 조각(31)이거나
    판정한 문장을 다시 묶은 것(53)이었다. 이런 줄도 문맥이 바뀌어 다시 판정하지만 재판정 횟수는 늘리지 않는다.
    """
    me = _bare(line)
    if len(me) < 6:
        return False
    blob = "\n".join(_bare(o) for o in olds)
    if me in blob:
        return True
    parts = [_bare(p).rstrip(".。!?") for p in re.split(r"(?<=[.。!?])\s+|\s[—·]\s", re.sub(r"[*_]", "", FORM_MARK.sub("", line)))]
    parts = [p for p in parts if len(p) >= 6]
    return bool(parts) and all(p in blob for p in parts)


def form_keys(lines: list[str]) -> list[str]:
    return list(dict.fromkeys(k for k in map(form_key, lines) if k))


def seen_keys(lines: list[str]) -> list[str]:
    """판정 기록에 남길 줄 해시 — 한 묶음에서 한글이 든 줄만, 겹치면 한 번."""
    return list(dict.fromkeys(k for k in map(line_key, lines) if k))


def _git(top: Path | str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(top), *args], capture_output=True, timeout=30)


def repo_of(path: Path) -> tuple[Path, str] | None:
    """(저장소 뿌리, 뿌리 기준 경로) · git 밖이면 None.

    작업 트리에서 부르면 그 작업 트리가 뿌리다 — 뿌리 기준 경로는 기본 checkout 과 같다.
    """
    got = _git(path.resolve().parent, "rev-parse", "--show-toplevel")
    if got.returncode:
        return None
    top = Path(got.stdout.decode("utf-8").strip())
    return top, path.resolve().relative_to(top.resolve()).as_posix()


#: 문서 열쇠에서 뿌리 기준 경로와 저장소 식별자를 가르는 표시
KEY_SEP = "::"


def repo_id(top: Path) -> str:
    """저장소 식별자 — git 공통 폴더의 해시라 작업 트리와 기본 checkout 이 같은 값이다."""
    got = _git(top, "rev-parse", "--git-common-dir")
    common = got.stdout.decode("utf-8").strip() if got.returncode == 0 else ""
    where = (Path(top) / common).resolve() if common else Path(top).resolve()
    return hashlib.sha256(where.as_posix().lower().encode("utf-8")).hexdigest()[:10]


def key_in(top: Path, rel: str) -> str:
    """저장소 `top` 안의 `rel` 문서 열쇠 — push 게이트처럼 파일 없이 커밋만 볼 때 쓴다."""
    return f"{rel}{KEY_SEP}{repo_id(top)}"


def doc_key(path: Path) -> str:
    """판정 기록에서 문서를 가르는 열쇠 — 저장소 안이면 「뿌리 기준 경로::저장소 식별자」, 밖이면 절대 경로.

    뿌리 기준 경로를 쓰는 까닭 — 작업 트리에서 판정하고 같은 가지를 기본 checkout 에서
    밀어도 같은 문서로 읽혀야 한다. 저장소 식별자를 붙이는 까닭 — 경로만 쓰면 다른 저장소의
    같은 이름 문서(`README.md`)에 남긴 처리 기록이 이 저장소의 같은 글줄 지적을 닫았다
    (2026-10-13 게이트 부정 시험).
    """
    found = repo_of(path)
    return key_in(*found) if found else path.resolve().as_posix()


def key_matches(row_key, key: str) -> bool:
    """기록 줄의 열쇠가 이 문서인가 — 저장소 식별자가 없던 옛 기록(2026-10-13 전)은 경로만 맞으면 읽는다.

    옛 기록을 버리면 그때까지의 판정 · 처리 기록이 모두 사라져 같은 줄을 다시 판정하고 다시
    닫아야 한다. 옛 기록끼리의 저장소 혼동은 남지만 새 기록부터는 안 섞인다.
    """
    if row_key == key:
        return True
    return (isinstance(row_key, str) and KEY_SEP not in row_key and KEY_SEP in key
            and key.split(KEY_SEP, 1)[0] == row_key)


#: 원본 선언 — 남이 쓴 원고를 고쳐 내보낼 때 그 원본 파일을 문서가 들고 있게 한다.
#  마크다운은 머리말 `origin: <원본 경로>`, HTML 은 `<meta name="origin" content="<원본 경로>">`.
#  경로는 문서 폴더 기준. 판정기와 게이트는 원본과 글자가 같은 줄을 남의 줄로 보고 막지 않는다.
ORIGIN_MD = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
ORIGIN_KEY = re.compile(r"^origin:[ \t]*(.+?)[ \t]*$", re.M)
ORIGIN_HTML = re.compile(r"""<meta\s+name=["']origin["']\s+content=["']([^"']+)["']""", re.I)
#: 게이트가 권하는 판정 명령의 `--since` 값 — 원본을 선언한 문서는 이 값이든 무엇이든 원본을 기준 판으로 쓴다
ORIGIN_REF = "@origin"


def origin_of(path: Path) -> Path | None:
    """문서가 선언한 원본 파일 · 선언이 없으면 None(파일이 실제로 있는지는 안 본다).

    **왜 있나** (2026-10-30 사용자 결정 — 「내가 스스로 사용하는 한국어 검사기 기준을 다른 사람에게
    강요할 순 없다」). 남의 초안을 고쳐 내보내면 발행 게이트가 남의 줄까지 판정하고 오류 0 을 요구해,
    남의 글을 고치거나 게이트를 넘기는 길밖에 없었다. 선언이 없으면 지금처럼 문서 전체를 본다
    (2026-10-13 사용자 결정 「발행하는 문서 전부」).
    """
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if Path(path).suffix.lower() in HTML_SUFFIXES:
        m = ORIGIN_HTML.search(text)
    else:
        head = ORIGIN_MD.match(text)
        m = ORIGIN_KEY.search(head.group(1)) if head else None
    if not m:
        return None
    return (Path(path).resolve().parent / m.group(1).strip().strip("\"'")).resolve()


def origin_base(path: Path) -> list[str] | None:
    """선언한 원본의 글 줄 · 선언이 없으면 None. ⛔ 선언한 파일이 없으면 ValueError — 조용히 전체를 봐도
    막히기는 하지만, 왜 남의 줄까지 보는지 모르고 남의 글을 고치게 된다."""
    origin = origin_of(path)
    if origin is None:
        return None
    if not origin.is_file():
        raise ValueError(f"원본 선언의 파일이 없습니다 — {origin.as_posix()}")
    return visible_text(origin.read_text(encoding="utf-8", errors="replace"), origin.suffix).splitlines()


def base_lines(path: Path, ref: str) -> list[str] | None:
    """`ref` 와 갈라진 지점의 같은 문서 줄 · 그때 없던 문서면 빈 목록 · git 밖이면 None.

    **원본을 선언한 문서는 `ref` 와 상관없이 원본의 줄**(`origin_base`) — 원본과 같은 줄은 남이 쓴 줄이다.
    ⛔ `ref` 를 못 풀면 ValueError — 갈라진 지점을 모르면 새 줄을 가를 수 없다.
    """
    theirs = origin_base(path)
    if theirs is not None:
        return theirs
    found = repo_of(path)
    if not found:
        return None
    top, rel = found
    mb = _git(top, "merge-base", "HEAD", ref)
    if mb.returncode:
        raise ValueError(f"갈라진 지점을 못 찾았습니다 — {ref}: "
                         + mb.stderr.decode("utf-8", "replace").strip()[:200])
    show = _git(top, "show", f"{mb.stdout.decode().strip()}:{rel}")
    if show.returncode:
        return []
    return visible_text(show.stdout.decode("utf-8", "replace"), path.suffix).splitlines()


def base_time(path: Path, ref: str) -> float | None:
    """`ref` 와 갈라진 지점 커밋의 시각 — 그보다 앞선 판정은 이미 합쳐진 작업이다 · git 밖이면 None."""
    found = repo_of(path)
    if not found:
        return None
    mb = _git(found[0], "merge-base", "HEAD", ref)
    if mb.returncode:
        return None
    got = _git(found[0], "log", "-1", "--format=%ct", mb.stdout.decode().strip())
    try:
        return float(got.stdout.decode().strip())
    except ValueError:
        return None


def _rows(key: str, log: Path, now: float | None, fresh: bool = True):
    """이 문서의 기록 줄 — `fresh` 면 14일 안 것만. 판정 기록과 답 기록이 같이 쓴다."""
    now = time.time() if now is None else now
    if not log.is_file():
        return
    for raw in log.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        if not key_matches(row.get("key"), key):
            continue
        try:
            age = now - float(row.get("when") or 0)
        except (TypeError, ValueError):
            continue
        if fresh and age > FRESH_DAYS * 86400:
            continue
        yield row


def judged(key: str, log: Path | None = None, now: float | None = None,
           fresh: bool = True) -> set[str]:
    """이 문서에서 판정기가 이미 본 줄 해시 — 성공한 호출 · `fresh` 면 14일 안 것만.

    `fresh=False` 는 사이트 배포 게이트가 쓴다 — 배포는 git 의 갈라진 지점이 없어
    「새 줄」을 「판정기가 한 번도 안 본 줄」로 가른다. 기한을 걸면 안 바뀐 페이지를
    14일마다 통째로 다시 판정해야 한다.
    """
    out: set[str] = set()
    for row in _rows(key, log or LOG, now, fresh):
        if row.get("ok"):
            out.update(row.get("seen") or [])
    return out | approved(key, now=now)


def judged_forms(key: str, log: Path | None = None, now: float | None = None, fresh: bool = True) -> set[str]:
    """판정기가 이미 본 줄의 서식 무시 해시(`form_key`) — 2026-11-12 부터 판정 기록에 남김(다른 세션 인계 B2)."""
    out: set[str] = set()
    for row in _rows(key, log or LOG, now, fresh):
        if row.get("ok"):
            out.update(row.get("seen_form") or [])
    return out


def answered(key: str, answers: Path | None = None, now: float | None = None) -> set[str]:
    """사용자가 답한 줄 해시 — 기한 없음(그 줄 글자가 같은 동안은 사용자가 정한 것이 그대로다)."""
    return {row["line_key"] for row in _rows(key, answers or ANSWERS, now, fresh=False)
            if row.get("line_key")}


def approved(key: str, answers: Path | None = None, now: float | None = None) -> set[str]:
    """사용자가 사람 확인에 답한 대로 고친 줄 해시 — 사람이 판정한 줄이라 판정기가 다시 보지 않는다.

    ⛔ 전에는 답대로 고친 줄도 새 줄이라 다시 판정했고, 상한을 넘은 줄은 그 판정의 지적이 모두 사람
       확인으로 갔다. 판정기는 판정마다 다른 것을 짚어서 한 줄에 네 번을 물었다(2026-10-14 lab-docs ·
       사람 확인 208건 중 101건이 상한 때문). 고친 글이 사용자가 고른 글과 글자까지 같을 때만 여기
       오른다 — 1층 검사기는 계속 본다.
    """
    return {row["line_key"] for row in _rows(key, answers or ANSWERS, now, fresh=False)
            if row.get("approved") and row.get("line_key")}


def decided(key: str, decisions: Path | None = None, answers: Path | None = None) -> set[tuple]:
    """사용자가 답한 사람 확인 지적 — (물은 줄 해시, 표현). 보류 · 빈칸은 결정 기록에 안 남는다.

    답 기록에 적힌 「이 답이 닫은 지적」도 넣는다 — 앞 판에서 물어 표현을 따라 뒤 판에 붙은 지적은 뒤 판에
    답해도 줄 해시가 달라, 줄이 또 바뀌면 다시 붙었다(2026-10-14 README).
    """
    out = {(row.get("line_key"), row.get("phrase"))
           for row in _rows(key, decisions or DECISIONS, None, fresh=False) if row.get("line_key")}
    for row in _rows(key, answers or ANSWERS, None, fresh=False):
        out.update(tuple(a) for a in row.get("asks") or [] if isinstance(a, list) and len(a) == 2)
    return out


def ask_rows(key: str, log: Path | None = None, now: float | None = None,
             dismissals: Path | None = None):
    """이 문서의 사람 확인 지적 — 판정기가 넘긴 것과 세션이 고칠 지적에서 올린 것."""
    for row in _rows(key, log or LOG, now, fresh=False):
        if row.get("ok"):
            yield from row.get("asks") or []
    for row in _rows(key, dismissals or DISMISSALS, now, fresh=False):
        if row.get("escalate"):
            yield row


def open_asks(key: str, lines: list[str], log: Path | None = None,
              answers: Path | None = None, now: float | None = None) -> list[tuple[int, dict]]:
    """아직 사용자 답을 못 받은 사람 확인 지적 — (지금 줄 번호, 지적) 목록.

    물은 줄이 그대로 있으면 그 줄에, 바뀌었으면 **짚은 표현이 남아 있는 줄**에 붙인다.
    표현까지 고쳤으면 뺀다 — 고친 것이다. ⛔ 줄 해시만 보면 같은 줄의 다른 낱말 하나만
    바꿔도 묻지 않고 지적이 사라진다(2026-10-06 돌연변이 시험이 짚은 빈틈).

    ⛔ **기한이 없다** — 판정 기록의 14일 기한을 여기에도 걸면 기다리기만 해도 막힘이
    풀린다. 판정한 줄(`judged`)은 기한이 지나면 「다시 판정하라」로 막는 쪽이지만, 사람
    확인은 기한이 지나면 조용히 사라지는 쪽이라 거꾸로 열린다(2026-10-06 재검토).
    """
    where: dict[str, int] = {}
    for n, line in enumerate(lines, 1):
        k = line_key(line)
        if k and k not in where:
            where[k] = n
    done = answered(key, answers, now)
    told = decided(key)
    kept = settled_sentences(key, answers=answers, fixes=False)
    out, seen = [], set()
    for ask in ask_rows(key, log, now):
        n = where.get(ask.get("line_key") or "")
        if n is None:
            # 사용자가 답한 지적은 물은 줄이 바뀌면 닫는다 — 고른 문구 안에 물은 표현이 그대로 들면
            # 답대로 고쳐도 다시 붙어 같은 것을 또 물었다(2026-10-14 「주제 문서」 → 「주제 문서(…)」).
            # 답과 다르게 고쳤으면 그 줄은 새 줄이라 판정기가 다시 본다.
            # `--answer` 로 답한 판도 같다 — 그 판의 줄 해시가 답 기록에 있다
            if (ask.get("line_key"), ask.get("phrase")) in told or ask.get("line_key") in done:
                continue
            phrase = str(ask.get("phrase") or "").strip()
            # 어절 경계로 대조한다(`phrase_left`) — 짚을 때 줄 글은 2026-12-16 부터 판정 기록에 남는다
            n = next((i for i, l in enumerate(lines, 1) if phrase_left(phrase, l, ask.get("text") or None)), None)
        if n is None:
            continue
        k = line_key(lines[n - 1])
        if not k:
            continue            # 한글이 없는 줄 — 이 판정기의 몫이 아니고 답할 길도 없다
        if k in done or (n, ask.get("phrase")) in seen:
            continue
        # 사용자가 그대로 두라고 답한 표현 — 그 문장이 글자 그대로면 같은 줄의 다른 문장을 고쳐 다시 판정해도
        # 다시 묻지 않는다(`sentence_of`)
        if settled_elsewhere(kept, ask.get("phrase"), lines[n - 1], k):
            continue
        seen.add((n, ask.get("phrase")))
        out.append((n, ask))
    return sorted(out, key=lambda x: x[0])


def needs_check(item: dict) -> bool:
    """문서 밖 자료로 확인할 사실이 걸린 지적인가 — 판정기의 `check` 칸 · 없으면 근거의 말로."""
    return bool(str(item.get("check") or "").strip()) or bool(NEEDS_CHECK.search(str(item.get("why") or "")))


#: 수(아라비아 숫자) — 천 단위 쉼표와 소수, 뒤에 붙는 한자어 큰 수 단위(「3천만」, 「1.5억」)까지 한 덩어리
#: 영문자가 바로 붙은 수는 단위(「300ms」)일 때만 받는다 — 커밋 해시(「61947a8」)나 이름(「H2」)의 숫자는 수가 아니다
_NUMBER = re.compile(r"(?<![A-Za-z0-9.,])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?![0-9])"
                     r"(?!(?!(?:[kmgtKMGT][bB]|ms|px|km|kg)(?![A-Za-z]))[A-Za-z])([십백천만억조]*)")
#: 수 뒤의 단위 — 긴 것부터. 같은 값이라도 단위가 다르면 다른 정보다(「3일」과 「3명」)
_UNITS = ("퍼센트", "개월", "시간", "분기", "가지", "차례", "단계", "달러", "%", "％", "년", "월", "일", "주", "시",
          "분", "초", "건", "개", "명", "원", "배", "회", "차", "번", "곳", "쪽", "장", "줄", "행", "자", "점", "위",
          "대", "권", "편", "종", "층", "kb", "mb", "gb", "tb", "ms", "px", "km", "kg")
_UNIT_SAME = {"퍼센트": "%", "％": "%"}
_BIG = {"십": 10, "백": 100, "천": 1000}
_MYRIAD = {"만": 10 ** 4, "억": 10 ** 8, "조": 10 ** 12}
#: 번호 목록의 번호(「3. 」) — 문서에 있는 수로 치지 않는다. 치면 「3.」 항목이 있는 문서에서 새로 들인 「3일」을 못 잡는다
_LIST_MARK = re.compile(r"^\s*\d+[.)]\s")
#: 따옴표 안 이름 — 겹친 따옴표는 가장 안쪽만(바깥 따옴표가 줄을 통째로 감싸 원문과 안 맞는 일을 막는다)
_QUOTED = re.compile(r"「([^「」]{2,})」|『([^『』]{2,})』|“([^“”]{2,})”|\"([^\"]{2,})\"|‘([^‘’]{2,})’")
#: 영문 낱말 — 숫자가 섞인 이름(「H2」, 커밋 해시)도 한 낱말. 수와 단위만 붙은 것(「300ms」)은 수로 본다
_LATIN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*(?:[.+#_-][A-Za-z0-9]+)*")
_NUMBER_UNIT = re.compile(r"\d+(?:\.\d+)?(?:[kmgt]b|ms|px|km|kg)")
_TAG = re.compile(r"<[^>]{0,200}>")
#: 문서 안이나 이웃 파일 링크의 주소(「](#1030-스냅샷-갱신)」) — 제목과 파일 이름에서 만든 주소라 새 정보가 아니다.
#: 바깥 주소(http)는 그대로 본다
_ANCHOR = re.compile(r"\]\((?!https?:)[^)\s]*\)")
#: 범위의 앞 수(「329~330행」, 「3~5일」) — 뒤 수의 단위를 함께 쓴다
_RANGE_TAIL = re.compile(r"\s?[~∼–-]\s?\d[\d,.]*\s?")
#: 줄을 가리키는 수(「765행과 766행을 합침」) — 문서 내용이 아니라 고치는 법을 적은 말이다
_LINE_REF = {"행", "줄"}


def _numbers(text: str) -> list[tuple[str, tuple[float, ...], str]]:
    """글의 수 — (보이는 글자, 값 후보, 단위). 「3천만」과 「3,000만」은 같은 값이다.

    단위 없이 「만」만 붙은 수는 조사로도 읽는다 — 「숫자 8800만 나온 문서」의 8800 을 8,800만으로만 읽어 새 수로 잡았다.
    """
    out = []
    for m in _NUMBER.finditer(text):
        raw = float(m.group(1).replace(",", "") + ("." + m.group(2) if m.group(2) else ""))
        value, group = raw, 1
        for ch in m.group(3):
            if ch in _BIG:
                group *= _BIG[ch]
            else:
                value *= group * _MYRIAD[ch]
                group = 1
        value *= group
        end = m.end()
        if m.group(3) and text[end:end + 1] == " ":     # 「320만 건」 — 큰 수 단위 뒤에만 띄어 쓴 단위를 받는다
            end += 1
        unit = next((u for u in _UNITS if text[end:end + len(u)].lower() == u), "")
        stop = end + len(unit) if unit else m.end()
        tail = _RANGE_TAIL.match(text, m.end()) if not unit else None
        if tail:
            unit = next((u for u in _UNITS if text[tail.end():tail.end() + len(u)].lower() == u), "")
        values = (round(value, 6),) + ((round(raw, 6),) if m.group(3) == "만" and not unit else ())
        out.append((text[m.start():stop].strip(), values, _UNIT_SAME.get(unit, unit)))
    return out


def _squash(text: str) -> str:
    return re.sub(r"[\s*_`]", "", text).lower()


def new_info(fix: str, doc: str) -> list[str]:
    """수정안(`fix`)이 들여오는, 문서(`doc`) 어디에도 없는 정보 — 새로 나온 수, 따옴표 안 이름, 영문 낱말.

    **왜 있나** (2026-11-02) — 판정기 지적을 모델이 그대로 반영한 업무 문서가 고치지 않은 초안보다 낮게
    평가됐고, 판정 사유에 가장 많이 나온 것이 「원문에 없던 조건, 정의, 계산값을 넣음」이다
    (`runs/bench-external-20261031/README.md` 「D3」). 판정기가 `check` 칸을 비우고 근거도 `NEEDS_CHECK` 낱말을
    피하면, 새 숫자를 넣은 수정안이 「바로 반영」으로 일괄 반영에 들어갔다.

    **가르는 기준** — 문서 전체와 대조한다(그 줄만이 아니다). 원문의 수를 옮겨 쓰거나 표기만 바꾼 것(「3천만」과
    「3,000만」, 「30퍼센트」와 「30%」)은 새 정보가 아니다. 문서의 수에 단위가 없으면 같은 값을 안다고 본다(날짜
    「2026-10-30」의 30 과 「30일」). 번호 목록의 번호는 문서의 수로 치지 않는다. 줄을 가리키는 수(「765행」)와 문서 안
    링크 주소는 새 정보로 치지 않는다 — 실제 판정 기록에서 이 둘이 오탐의 대부분이었다(2026-11-02).

    **어디서 쓰나** — 검토 화면(`review_screen.collect`)이 이 값이 있는 고칠 지적을 「작성자 확인」으로 돌려 일괄
    반영과 신뢰 설정에서 뺀다. `needs_check` 에는 안 넣는다(까닭은 `collect` 의 주석).

    ⛔ 수 없이 들여온 조건이나 정의(「승인 후」, 「주문 기준」)는 못 잡는다 — 판정기의 `check` 칸과 사람이 본다.
    ⛔ 한글로 쓴 수(「세 번」)는 안 본다 — 「한 번 더」 같은 굳은 말이 많아 오탐이 앞선다.
    """
    if not fix or not fix.strip():
        return []
    fix = _ANCHOR.sub("]", fix)
    known = {(v, u) for _, vs, u in _numbers("\n".join(_LIST_MARK.sub(" ", l) for l in doc.splitlines()))
             for v in vs}
    values = {v for v, _ in known}
    bare = {v for v, u in known if not u}
    out: list[str] = []
    for shown, vs, u in _numbers(fix):
        if u in _LINE_REF or any((v, u) in known or v in bare or (not u and v in values) for v in vs):
            continue
        out.append(shown)
    flat = _squash(doc)
    for m in _QUOTED.finditer(fix):
        name = next(g for g in m.groups() if g)
        if _squash(name).strip("○") and _squash(name) not in flat:     # 「○○」 자리표시는 이름이 아니다
            out.append(f"「{name}」")
    plain = _TAG.sub(" ", fix)
    for word in _LATIN.findall(plain):
        if (len(word) >= 2 and not _NUMBER_UNIT.fullmatch(word.lower()) and word.lower() not in doc.lower()
                and not any(word in o for o in out)):
            out.append(word)
    return list(dict.fromkeys(out))


def _plain(text: str) -> str:
    """강조 표시를 뺀 글 — 판정기는 `**굵게**` 를 빼고 표현을 옮겨 적는다(2026-10-12 고리 시험)."""
    return re.sub(r"[*_`]", "", text)


def _word_start(text: str, i: int) -> bool:
    return i == 0 or not text[i - 1].isalnum()


def phrase_left(phrase, line: str, origin: str | None = None) -> bool:
    """짚은 표현이 줄에 남았나 — 강조 표시를 뺀 글로 대조한다.

    `origin`(짚을 때 줄 글)에서 표현이 어절 첫머리에 있었으면 지금 줄에서도 어절 첫머리에 있어야 남은 것으로 본다.
    「택하든」을 「선택하든」으로 고친 뒤에도 글자로는 남아 닫은 지적이 두 번 다시 열렸다(2026-12-15 대외 백서
    검토). 뒤쪽 경계는 안 본다 — 조사와 어미가 붙는 곳이라 「검증」→「검증을」은 고친 것이 아니다.
    앞말과 붙여 쓰기만 한 것(「검토 결과를」→「검토결과를」)도 남은 것이다.
    짚을 때도 어절 가운데였거나, 원래 줄을 모르거나(옛 기록), 원래 줄에 표현이 없으면 전처럼 글자로 대조한다 —
    지적을 놓치는 쪽보다 한 번 더 여는 쪽이다.
    """
    p, now = _plain(str(phrase or "")).strip(), _plain(line or "")
    if not p or p not in now:
        return False
    if origin is None or not p[0].isalnum():
        return True
    was = _plain(str(origin))
    starts = [m.start() for m in re.finditer(re.escape(p), was)]
    if not starts or not all(_word_start(was, i) for i in starts):
        return True
    before = ["".join(ch for ch in was[:i] if ch.isalnum()) for i in starts]
    for m in re.finditer(re.escape(p), now):
        i = j = m.start()
        while i and now[i - 1].isalnum():
            i -= 1
        if i == j or any(b.endswith(now[i:j]) for b in before):
            return True
    return False


#: 문장 끝 — 마침표, 물음표, 느낌표 뒤의 빈칸
SENTENCE_END = re.compile(r"(?<=[.!?。])\s+")


def sentence_of(phrase, line: str | None) -> str | None:
    """줄 안에서 짚은 표현이 든 문장(강조 표시를 뺀 글) — 표현이 없거나 문장 경계에 걸치면 None.

    닫은 기록과 사용자 답을 줄 해시만이 아니라 이 문장에도 묶는다. 같은 줄의 다른 문장만 고쳐도 줄 해시가
    바뀌어 닫은 지적이 다시 열렸고, 「그대로」라고 답한 표현을 판정기가 다시 짚어 또 물었다(2026-11-24 블로그
    원고 인계 — 같은 근거로 세 번 다시 닫음). 표현이 든 문장이 한 글자라도 바뀌면 묶이지 않는다 — 근거가
    바뀌었을 수 있다.
    """
    p = _plain(str(phrase or "")).strip()
    if not p or not line:
        return None
    for s in SENTENCE_END.split(_plain(line).strip()):
        if p in s:
            return s.strip()
    return None


def _anchor(phrase, line: str | None) -> tuple[str, str] | None:
    s = sentence_of(phrase, line)
    return (_plain(str(phrase)).strip(), s) if s else None


def settled_sentences(key: str, dismissals: Path | None = None, decisions: Path | None = None,
                      answers: Path | None = None, fixes: bool = True) -> dict[tuple[str, str], set]:
    """닫았거나 사용자가 답한 지적 — {(표현, 그 표현이 든 문장): 닫은 판의 줄 해시들}.

    `fixes` 면 세션이 닫은 고칠 지적(받지 않음, 사람 확인으로 올림)도 넣는다. 사람 확인 쪽(`fixes=False`)은
    사용자 답만 — 세션이 받지 않은 것으로 사람에게 물을 지적을 닫지 않는다. 사용자 답은 「그대로」와
    `--answer` 기록만 센다 — 「고침」은 고칠 것이 남았다는 답이다.
    """
    out: dict[tuple[str, str], set] = {}

    def add(phrase, text, line_key_) -> None:
        a = _anchor(phrase, text)
        if a:
            out.setdefault(a, set()).add(line_key_)

    if fixes:
        for row in _rows(key, dismissals or DISMISSALS, None, fresh=False):
            add(row.get("phrase"), row.get("text"), row.get("line_key"))
    for row in _rows(key, decisions or DECISIONS, None, fresh=False):
        if row.get("kind") == "그대로":
            add(row.get("phrase"), row.get("text"), row.get("line_key"))
    for row in _rows(key, answers or ANSWERS, None, fresh=False):
        for pair in row.get("asks") or []:
            if isinstance(pair, list) and len(pair) == 2:
                add(pair[1], row.get("text"), row.get("line_key"))
    return out


def settled_elsewhere(kept: dict, phrase, line: str, own_key) -> bool:
    """이 지적의 표현이 든 문장을 **지금 줄과 다른 판에서** 이미 닫았거나 사용자가 답했나 — `own_key` 는 지금 줄 해시.

    같은 판(같은 줄 해시)의 닫음과 답은 줄 해시 대조(`dismissed`, `answered`)가 맡는다 — 여기서 같은 판까지 닫으면
    표 답을 읽는 순서(답 기록을 먼저 남기고 `answer` 를 부름)에서 `answer` 가 받을 지적을 못 찾았다.
    """
    keys = kept.get(_anchor(phrase, line)) if kept else None
    return bool(keys) and any(k != own_key for k in keys)


#: 링크 주소 — 줄이 비슷한지는 보이는 글로 가른다
LINK_TARGET = re.compile(r"\]\([^)\s]*\)|https?://\S+")
#: 마크다운 안에 쓴 HTML 태그와 주석 — 링크 주소와 같은 까닭으로 뺀다
INLINE_TAG = re.compile(r"<!--.*?-->|</?[A-Za-z][^<>]*>", re.S)


def _visible(text: str) -> str:
    """링크 주소와 HTML 태그를 뺀 글. ⛔ 같은 출처 주소를 담은 서로 다른 줄이 주소 길이 때문에 글자 절반 이상이
    같아져 한 계보로 묶였다 — 출처 소개 줄이 원문 목록 줄의 판정 횟수를 물려받아 상한에 일찍 닿고,
    기준 판도 그 줄로 잡혔다(2026-10-14 lab-docs · 주소를 넣으면 0.57 · 빼면 0.21).
    ⛔ 태그도 같다(2026-11-03 git 밖 Marp 덱) — 같은 표의 다른 행이 `<tr><td class=…>` 마크업 때문에 0.6~0.79 로
    기준 0.5 를 넘어, 표를 다시 짜며 새로 쓴 행이 옛 행의 판정 횟수를 물려받아 곧장 「재판정 상한」으로 사람 확인에
    올랐고 서로 다른 새 행 넷이 같은 옛 행을 기준 판으로 달았다. 보이는 글로는 0.22~0.38 이다.
    HTML 파일은 `visible_text` 가 이미 태그를 뺀다 — 이것은 마크다운에 섞인 태그 몫이다. 태그를 뺀 자리의 빈칸과
    들여쓰기는 하나로 줄인다 — 남기면 빈칸끼리 맞아 다시 유사도를 올린다."""
    seen = re.sub(r"\s+", " ", INLINE_TAG.sub(" ", LINK_TARGET.sub("", text))).strip()
    return seen if seen else text


def _similar(a: str, b: str) -> float:
    import difflib
    m = difflib.SequenceMatcher(None, _visible(a), _visible(b), autojunk=False)
    return m.ratio() if m.real_quick_ratio() >= SUCCESSOR and m.quick_ratio() >= SUCCESSOR else 0.0


def _ratio(a: str, b: str) -> float:
    import difflib
    return difflib.SequenceMatcher(None, _visible(a), _visible(b), autojunk=False).ratio()


#: 한 부모를 둘째 이후로 잡은 줄을 나눈 줄로 보는 몫 — 제가 부모와 맞춘 글자 가운데 앞선 줄이 아직 안 맞춘 것의 비율.
#: 나눈 줄은 부모의 서로 다른 부분을 나눠 가져 0.55~0.64, 그대로 옮긴 줄 옆에서 같은 말을 빌린 새 줄은 0 안팎이다
#: (2026-11-03 시험 문장 · 기존 나눈 줄 시험 0.55). 둘 사이에 여유를 두어 0.4.
SPLIT_FRESH = 0.4


def heirs(parent: str, rivals: list[str], held: bool = False) -> list[bool]:
    """한 부모 줄(`parent`)을 함께 잡은 줄들(`rivals` · 부모와 비슷한 순) 가운데 정말 이어 받는 줄.

    첫 줄은 이어 받는다. 그 뒤 줄은 **나눈 줄일 때만** — 앞서 이어 받은 줄들이 안 맞춘 부모의 다른 부분을
    맞춰야 한다(`SPLIT_FRESH`). 한 줄을 둘로 나누면 판정 횟수가 이어진다는 뜻은 지키고, 부모 하나를 서로 다른
    새 줄 여럿이 나눠 갖지는 못하게 한다(2026-11-03 git 밖 Marp 덱 — 새 표 행 넷이 같은 옛 행을 기준 판으로
    달았다). 글자는 한글 · 영문 · 숫자만 센다 — 빈칸과 문장부호는 어느 줄과도 맞는다.
    `held` — 부모가 지금 글의 다른 줄에 그대로 남아 있음. 남은 줄이 자기 자신이므로 아무도 못 이어 받는다.
    """
    import difflib
    if held:
        return [False] * len(rivals)
    p = _visible(parent)
    taken: set[int] = set()
    out = []
    for r in rivals:
        m = difflib.SequenceMatcher(None, p, _visible(r), autojunk=False)
        mine = {i for b in m.get_matching_blocks() if b.size >= 2
                for i in range(b.a, b.a + b.size) if p[i].isalnum()}
        ok = bool(mine) and (not taken or len(mine - taken) >= SPLIT_FRESH * len(mine))
        if ok:
            taken |= mine
        out.append(ok)
    return out


def successor(seen, old_key: str, lines: list[str], text: str) -> int | None:
    """고친 줄(`old_key`)을 이어 받은 지금 줄 번호 · 지웠으면 None.

    판정 때의 줄 순서(`seen` — 그 묶음의 줄 해시 순서)와 지금 줄 순서를 맞대어, 그 줄이 바뀐
    자리 안에서만 찾는다. ⛔ 문서 전체에서 가장 비슷한 줄을 고르면 지운 줄의 지적이 내용이 다른
    줄에 붙었다 — 무관한 두 줄이 0.588 로 기준 0.5 를 넘었고(2026-10-13 게이트 부정 시험), git
    이력에서 지운 줄 18개 중 13개가 그렇게 엉뚱한 줄을 찾았다. 줄 순서가 없는 옛 기록만 전체에서 찾는다.
    """
    import difflib
    now = [(n, line_key(l)) for n, l in enumerate(lines, 1)]
    now = [(n, k) for n, k in now if k]
    if isinstance(seen, list) and old_key in seen:
        i = seen.index(old_key)
        sm = difflib.SequenceMatcher(None, seen, [k for _, k in now], autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if not i1 <= i < i2:
                continue
            if tag != "replace":
                return None                 # 그 자리에서 지웠다
            block = [now[j][0] for j in range(j1, j2)]
            best = max(block, key=lambda n: _ratio(lines[n - 1], text))
            return best if _ratio(lines[best - 1], text) >= IN_PLACE else None
        return None
    best = max(range(1, len(lines) + 1), key=lambda n: _similar(lines[n - 1], text), default=None)
    return best if best is not None and _similar(lines[best - 1], text) >= SUCCESSOR else None


def dismissed(key: str, dismissals: Path | None = None, now: float | None = None) -> set[tuple]:
    """받지 않음 · 사람 확인으로 올림으로 닫은 고칠 지적 — (줄 해시, 표현).

    닫을 때 그 줄 글이 남아 있으면 서식만 다른 줄 해시(`form_key`)로도 닫는다 — 문단을 목록으로 바꾸거나 굵은
    머리를 떼는 구조 개편만으로 닫은 지적이 다시 열려 같은 근거로 세 번 닫았다(다른 세션 인계 B1). 글이 바뀌면
    여전히 다시 열린다(근거가 바뀌었을 수 있다).
    """
    out = set()
    for row in _rows(key, dismissals or DISMISSALS, now, fresh=False):
        if row.get("line_key"):
            out.add((row.get("line_key"), row.get("phrase")))
        if row.get("text") and form_key(str(row["text"])):
            out.add((form_key(str(row["text"])), row.get("phrase")))
    return out


def open_fixes(key: str, lines: list[str], log: Path | None = None,
               dismissals: Path | None = None, now: float | None = None,
               base: list[str] | None = None) -> list[tuple[int, dict]]:
    """아직 처리 안 된 고칠 지적 — (지금 줄 번호, 지적).

    **열림** — 그 줄이 그대로이거나, 그 줄을 고친 줄(글자가 절반 이상 같음)에 짚은 표현이 남아
    있음. 줄이 그대로면 표현이 안 맞아도 연다 — 판정기가 강조 표시를 빼고 옮겨 적어 표현이 글자로
    안 맞는 일이 있는데, 그때 닫으면 아무도 안 고친 지적이 사라진다.
    **닫힘** — 표현이 사라짐(고침) · 받지 않음이나 사람 확인으로 올림 기록(줄 해시 + 표현).
    받지 않음은 짚은 표현이 든 문장이 바뀌면 다시 열린다 — 근거가 바뀌었을 수 있다. 같은 줄의 다른 문장만
    바뀌었으면 닫힌 채로 둔다(`sentence_of`).
    **사실 확인 지적**(`needs_check`)은 고쳐도 안 닫힌다 — 고친 줄에 붙어 「확인함」이나 사람
    확인을 기다린다.
    ⛔ 기한이 없다 — 사람 확인과 같은 까닭이다.
    **`base`(기준 가지와 갈라진 지점의 줄)를 주면** 사실 확인 지적이 고친 줄을 따라갈 때 그 판에 그대로
    있던 줄에는 안 붙는다. 이번 가지가 손대지 않은 줄은 그 지적을 고친 줄일 수 없다 — 같은 저장소의
    다른 checkout 이 커밋하지 않은 판에서 남긴 지적이, 그 줄을 바꾸기 전의 원래 줄을 「고친 줄」로 잡아
    지적한 문장이 없는 push 를 막았다(2026-10-30 · README 155행).
    """
    where: dict[str, int] = {}
    for n, line in enumerate(lines, 1):
        k = line_key(line)
        if k and k not in where:
            where[k] = n
    untouched = {k for k in map(line_key, base or []) if k}
    done = dismissed(key, dismissals, now)
    # 닫은 표현이 든 문장이 그대로인 줄 — 같은 줄의 다른 문장만 고쳤으면 닫은 채로 둔다(`sentence_of`)
    kept = settled_sentences(key, dismissals)
    # 「확인함」으로 닫은 적이 있는 사실 확인 표현 — 그 뒤 표현이 사라졌으면 다시 열지 않는다(2026-10-23).
    # 닫음 기록이 줄 해시에 묶여 있어, 갈래 수처럼 같은 줄의 숫자를 고칠 때마다 이미 확인한 옛 숫자
    # 지적(36가지, 37가지 …)까지 고친 줄에 다시 붙어 손으로 거듭 닫아야 했다. 새 숫자는 새 줄 판정이 따로 짚는다.
    confirmed = {row.get("phrase") for row in _rows(key, dismissals or DISMISSALS, now, fresh=False)
                 if row.get("reason") == "확인함"}
    out, seen = [], set()
    for row in _rows(key, log or LOG, now, fresh=False):
        if not row.get("ok"):
            continue
        for fx in row.get("fixes") or []:
            phrase = str(fx.get("phrase") or "").strip()
            n = where.get(fx.get("line_key") or "")
            if n is None:
                if not phrase:
                    continue
                text = str(fx.get("text") or "")
                cands = [i for i, l in enumerate(lines, 1) if phrase_left(phrase, l, fx.get("text") or None)]
                if text:
                    cands = [i for i in cands if _similar(lines[i - 1], text) >= SUCCESSOR]
                if not cands and text and needs_check(fx) and fx.get("phrase") not in confirmed:
                    # ⛔ 사실 확인 지적은 고쳐도 안 닫힌다 — 확인 없이 다른 수치로 바꿔도 표현은
                    #    사라진다(외부 검토 「표현 소멸은 해결 증거가 아님」). 고친 줄에 붙여 둔다.
                    #    줄을 통째로 지웠으면 닫는다 — 확인 안 된 주장이 안 나가는 쪽이다. 지워서
                    #    남은 글의 뜻이 바뀌었는지는 지운 자리 판정이 본다.
                    best = successor(row.get("seen"), fx.get("line_key") or "", lines, text)
                    if best is not None and line_key(lines[best - 1]) not in untouched:
                        cands = [best]
                if not cands:
                    continue                # 표현이 사라짐 — 고쳤다
                hint = fx.get("line") if isinstance(fx.get("line"), int) else 0
                n = min(cands, key=lambda i: abs(i - hint))
            k = line_key(lines[n - 1])
            if not k or (k, fx.get("phrase")) in done or (form_key(lines[n - 1]), fx.get("phrase")) in done \
                    or (n, phrase) in seen or settled_elsewhere(kept, phrase, lines[n - 1], k):
                continue
            seen.add((n, phrase))
            out.append((n, fx))
    return sorted(out, key=lambda x: x[0])


def deletions(lines: list[str], base: list[str] | None) -> list[tuple[int, list[str]]]:
    """새 줄 없이 지우기만 한 자리 — (그 자리를 대표할 지금 줄 번호, 지운 한글 줄들).

    대표 줄은 지운 자리 바로 다음의 한글 줄(없으면 앞의 한글 줄)이다. 다른 곳으로 옮긴 줄(지금 글에
    같은 줄이 있음)은 지운 것이 아니다. ⛔ 지우기만 하면 판정기가 아무것도 안 봐서, 필요한 조건을
    지워도 게이트를 통과했다(2026-10-13 게이트 부정 시험 · 외부 검토 「삭제는 재검증 대상」).
    """
    if not base:
        return []
    import difflib
    now = {k for k in map(line_key, lines) if k}
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, base, lines, autojunk=False).get_opcodes():
        if tag != "delete":
            continue
        gone = [b for b in base[i1:i2] if (k := line_key(b)) and k not in now]
        if not gone:
            continue
        after = next((n for n in range(j1 + 1, len(lines) + 1) if line_key(lines[n - 1])), None)
        before = next((n for n in range(j1, 0, -1) if line_key(lines[n - 1])), None)
        if after or before:
            out.append((after or before, gone))
    return out


def deleted_seen(key: str, log: Path | None = None, now: float | None = None) -> set[str]:
    """판정기가 지운 줄로 받아 본 기준 판 줄 해시 — 성공한 호출 · 14일 안 것만."""
    return {k for row in _rows(key, log or LOG, now) if row.get("ok")
            for k in row.get("deleted_seen") or []}


def open_deletions(lines: list[str], base: list[str] | None, seen: set[str]) -> list[tuple[int, list[str]]]:
    """판정기가 아직 안 본 지운 자리 — `deletions` 가운데 지운 줄이 하나라도 `seen` 에 없는 것."""
    return [(n, gone) for n, gone in deletions(lines, base)
            if not all(line_key(g) in seen for g in gone)]


def open_lines(lines: list[str], base: list[str] | None, seen: set[str],
               forms: set[str] | None = None) -> list[int]:
    """판정이 필요한 줄 번호(1부터) — 한글이 들었고, 갈라진 지점에 없었고, 아직 안 본 줄.

    서식만 바꾼 줄(`form_key` 가 같음)은 갈라진 지점에 있던 줄이나 이미 본 줄(`forms` — `judged_forms`)과 같게
    본다(다른 세션 인계 B2).
    """
    old = {k for k in map(line_key, base or []) if k}
    old_forms = set(form_keys(base or [])) | (forms or set())
    return [n for n, line in enumerate(lines, 1)
            if (k := line_key(line)) and k not in old and k not in seen and form_key(line) not in old_forms]
