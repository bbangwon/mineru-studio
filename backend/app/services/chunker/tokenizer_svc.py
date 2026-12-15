import logging
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

DEFAULT_TOKENIZER_NAME = "dragonkue/BGE-m3-ko"
BUNDLED_TOKENIZER_PATH = (
    Path(__file__).resolve().parents[2]
    / "assets"
    / "tokenizers"
    / "bge-m3-ko"
    / "tokenizer.json"
)

_RE_CJK_HANGUL = re.compile(r"[\uAC00-\uD7A3\u3131-\u318E\u4E00-\u9FFF]")

_lock = threading.Lock()
_tokenizer: Optional[Any] = None
_tokenizer_source: str = "uninitialized"
_initialized: bool = False


def _get_tokenizer() -> Optional[Any]:
    """Thread-safe lazy singleton loader for the bundled BGE-m3-ko fast tokenizer."""
    global _tokenizer, _tokenizer_source, _initialized
    if _initialized:
        return _tokenizer

    with _lock:
        if _initialized:
            return _tokenizer
        try:
            if BUNDLED_TOKENIZER_PATH.exists():
                from tokenizers import Tokenizer

                tok = Tokenizer.from_file(str(BUNDLED_TOKENIZER_PATH))
                # Disable truncation/padding so long chunks/tables/parents are never silently clipped
                tok.no_truncation()
                tok.no_padding()
                _tokenizer = tok
                _tokenizer_source = "bundled"
            else:
                logger.warning(
                    "Bundled tokenizer not found at %s; falling back to heuristic.",
                    BUNDLED_TOKENIZER_PATH,
                )
                _tokenizer = None
                _tokenizer_source = "fallback"
        except Exception as exc:
            logger.warning(
                "Failed to load bundled tokenizer (%s); falling back to heuristic.",
                exc,
            )
            _tokenizer = None
            _tokenizer_source = "fallback"
        finally:
            _initialized = True

    return _tokenizer


def count_tokens_fallback(text: str) -> int:
    """Language-aware fallback token heuristic when the fast tokenizer is unavailable."""
    if not text or not text.strip():
        return 0
    cjk_count = len(_RE_CJK_HANGUL.findall(text))
    non_ws_count = len(re.sub(r"\s+", "", text))
    other_count = max(0, non_ws_count - cjk_count)
    estimated = cjk_count * 0.5 + other_count * 0.25
    return max(1, int(round(estimated)))


def count_tokens(text: str) -> int:
    """Count BGE-m3-ko tokens for a single string (with heuristic fallback)."""
    if not text or not text.strip():
        return 0
    tok = _get_tokenizer()
    if tok is None:
        return count_tokens_fallback(text)
    return len(tok.encode(text, add_special_tokens=False).ids)


def count_tokens_batch(texts: List[str]) -> List[int]:
    """Count BGE-m3-ko tokens for a list of strings using Rust parallel encode_batch."""
    if not texts:
        return []
    tok = _get_tokenizer()
    if tok is None:
        return [count_tokens_fallback(t) for t in texts]

    results = [0] * len(texts)
    non_empty_indices: List[int] = []
    non_empty_texts: List[str] = []
    for idx, t in enumerate(texts):
        if t and t.strip():
            non_empty_indices.append(idx)
            non_empty_texts.append(t)

    if non_empty_texts:
        encodings = tok.encode_batch(non_empty_texts, add_special_tokens=False)
        for idx, enc in zip(non_empty_indices, encodings):
            results[idx] = len(enc.ids)

    return results


def get_tokenizer_info() -> Dict[str, Any]:
    """Return metadata about the active tokenizer."""
    tok = _get_tokenizer()
    return {
        "model": DEFAULT_TOKENIZER_NAME,
        "source": _tokenizer_source,
        "loaded": tok is not None,
    }
