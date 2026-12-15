from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services.chunker import tokenizer_svc


def test_bundled_tokenizer_loaded():
    assert tokenizer_svc.BUNDLED_TOKENIZER_PATH.exists()
    info = tokenizer_svc.get_tokenizer_info()
    assert info["model"] == "dragonkue/BGE-m3-ko"
    assert info["source"] == "bundled"
    assert info["loaded"] is True


def test_count_tokens_basic():
    assert tokenizer_svc.count_tokens("") == 0
    assert tokenizer_svc.count_tokens("   \n\t ") == 0

    ko = "제1조(목적) 이 법은 산업안전보건에 관한 기준을 확립함을 목적으로 한다."
    ko_tokens = tokenizer_svc.count_tokens(ko)
    assert ko_tokens > 10

    en = "The quick brown fox jumps over the lazy dog."
    en_tokens = tokenizer_svc.count_tokens(en)
    assert 8 <= en_tokens <= 16

    mixed = "BGE-m3-ko 토크나이저는 한국어와 English를 함께 처리합니다."
    mixed_tokens = tokenizer_svc.count_tokens(mixed)
    assert mixed_tokens > 5


def test_count_tokens_no_truncation_on_long_text():
    long_text = " ".join(["tokenization"] * 6000)
    count = tokenizer_svc.count_tokens(long_text)
    assert count >= 6000


def test_count_tokens_batch_matches_single():
    texts = [
        "",
        "   ",
        "안녕하세요. 반갑습니다.",
        "Hello world! How are you doing today?",
        "RAG chunking with 512 token limit.",
    ]
    batch_counts = tokenizer_svc.count_tokens_batch(texts)
    assert batch_counts == [tokenizer_svc.count_tokens(t) for t in texts]
    assert tokenizer_svc.count_tokens_batch([]) == []


def test_fallback_heuristic_when_tokenizer_unavailable():
    with patch.object(tokenizer_svc, "_get_tokenizer", return_value=None):
        assert tokenizer_svc.count_tokens("") == 0
        assert tokenizer_svc.count_tokens("   ") == 0

        en = "The quick brown fox jumps over the lazy dog."
        en_est = tokenizer_svc.count_tokens(en)
        assert 8 <= en_est <= 15

        ko = "한국어 문장 토큰 수 테스트"
        ko_est = tokenizer_svc.count_tokens(ko)
        assert ko_est > 0

        batch_est = tokenizer_svc.count_tokens_batch(["", en, ko])
        assert batch_est == [0, en_est, ko_est]


def test_etl_tokenize_endpoint():
    client = TestClient(app)
    resp = client.post(
        "/api/etl/tokenize",
        json={
            "texts": [
                "",
                "The quick brown fox jumps over the lazy dog.",
                "제1항 이 규칙은 회사의 모든 근로자에게 적용한다.",
            ]
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["model"] == "dragonkue/BGE-m3-ko"
    assert data["source"] == "bundled"
    assert len(data["tokens"]) == 3
    assert data["tokens"][0] == 0
    assert 8 <= data["tokens"][1] <= 16
    assert data["tokens"][2] > 10
