"""MinerU CLI 출력에서 파싱 진행률(윈도우/tqdm)을 추출합니다."""

import re
from typing import Any, Dict, Optional, Tuple

_WINDOW_PLAN_RE = re.compile(
    r"Hybrid processing-window run\.\s*page_count=(\d+),\s*window_size=(\d+),\s*total_windows=(\d+)"
)
_WINDOW_START_RE = re.compile(r"Hybrid processing window (\d+)/(\d+): pages (\d+)-(\d+)/(\d+)")
_TQDM_RE = re.compile(
    r"(?P<desc>[A-Za-z][A-Za-z0-9 _\-.()/]{0,60}?):\s+"
    r"(?P<pct>\d{1,3})%\|[^\r\n]*\|\s*(?P<done>\d+)/(?P<total>\d+)"
)
_INFER_DONE_RE = re.compile(r"model_list infer finished")

_STAGE_LABELS = {
    "OCR-det": "OCR 영역 감지",
    "OCR-rec": "OCR 인식",
    "OCR-seal": "직인 OCR",
    "Layout Predict": "레이아웃 분석",
    "Layout": "레이아웃 분석",
    "MFD Predict": "도형/수식 감지",
    "MFD": "도형/수식 감지",
    "Table Predict": "표 인식",
    "Table-wireless Predict": "표 인식(무선)",
    "Formula Predict": "수식 인식",
}


class MineruProgressTracker:
    """MinerU stdout 로그를 누적 파싱해 진행률 스냅샷(dict)을 만듭니다.

    진행 단위는 MinerU의 처리 윈도우(기본 64페이지)이며, 윈도우 내부에서는
    tqdm 단계 진행률을 최대 90%까지만 반영해 다음 윈도우로 넘어갈 때
    진행률이 자연스럽게 증가하도록 합니다.
    """

    def __init__(self, include_page_range: bool = True):
        self.include_page_range = include_page_range
        self.total_windows: Optional[int] = None
        self.page_count: Optional[int] = None
        self.window_index: int = 0
        self.window_pages: Optional[Tuple[int, int]] = None
        self.stage_desc: Optional[str] = None
        self.stage_done: int = 0
        self.stage_total: int = 0
        self.completed = False
        self._buffer = ""
        self._last_snapshot: Optional[Dict[str, Any]] = None

    def feed(self, text: str) -> Optional[Dict[str, Any]]:
        """새 출력 조각을 파싱하고, 표시할 상태가 바뀌었을 때만 스냅샷을 반환합니다."""
        if not text:
            return None
        self._buffer += text
        parts = re.split(r"[\r\n]+", self._buffer)
        self._buffer = parts.pop() if parts else ""
        changed = False
        for line in parts:
            changed = self._handle_line(line) or changed
        if not changed:
            return None
        return self._emit()

    def finish(self, cancelled: bool = False) -> Dict[str, Any]:
        """프로세스 종료 시 남은 버퍼를 반영한 최종 스냅샷을 반환합니다."""
        if self._buffer:
            self._handle_line(self._buffer)
            self._buffer = ""
        if not cancelled:
            self.completed = True
        snapshot = self._snapshot()
        self._last_snapshot = snapshot
        return snapshot

    def _handle_line(self, line: str) -> bool:
        stripped = line.strip()
        if not stripped:
            return False

        match = _WINDOW_PLAN_RE.search(stripped)
        if match:
            self.page_count = int(match.group(1))
            self.total_windows = int(match.group(3))
            return True

        match = _WINDOW_START_RE.search(stripped)
        if match:
            self.window_index = int(match.group(1))
            self.total_windows = int(match.group(2))
            self.window_pages = (int(match.group(3)), int(match.group(4)))
            self.page_count = int(match.group(5))
            # 새 윈도우가 시작되면 이전 윈도우의 tqdm 상태는 더 이상 유효하지 않습니다.
            self.stage_desc = None
            self.stage_done = 0
            self.stage_total = 0
            return True

        match = _TQDM_RE.search(stripped)
        if match:
            self.stage_desc = match.group("desc").strip()
            self.stage_done = int(match.group("done"))
            self.stage_total = int(match.group("total"))
            return True

        if _INFER_DONE_RE.search(stripped):
            self.completed = True
            return True
        return False

    def _stage_fraction(self) -> float:
        if self.stage_total <= 0:
            return 0.0
        return min(max(self.stage_done / self.stage_total, 0.0), 1.0)

    def percent(self) -> Optional[int]:
        if self.completed:
            return 100
        if self.total_windows and self.window_index:
            stage = min(self._stage_fraction(), 0.9)
            overall = (self.window_index - 1 + stage) / self.total_windows
            return max(0, min(99, int(round(overall * 100))))
        if self.stage_total:
            return max(0, min(99, int(round(self._stage_fraction() * 100))))
        return None

    def message(self) -> str:
        if self.completed:
            return "MinerU 파싱 완료 · 산출물 정리 중..."
        parts = ["MinerU 파싱 중"]
        if self.total_windows and self.window_index:
            parts.append(f"윈도우 {self.window_index}/{self.total_windows}")
            if self.include_page_range and self.window_pages:
                start, end = self.window_pages
                parts.append(f"({start}~{end}p)")
        if self.stage_desc and self.stage_total:
            label = _STAGE_LABELS.get(self.stage_desc, self.stage_desc)
            parts.append(f"{label} {self.stage_done}/{self.stage_total}")
        return " · ".join(parts)

    def _snapshot(self) -> Dict[str, Any]:
        return {"pct": self.percent(), "msg": self.message()}

    def _emit(self) -> Optional[Dict[str, Any]]:
        snapshot = self._snapshot()
        if snapshot == self._last_snapshot:
            return None
        self._last_snapshot = snapshot
        return snapshot
