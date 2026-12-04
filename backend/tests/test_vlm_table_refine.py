import base64
import io
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.main import app
from backend.app.services.llm_config_svc import LLMConfig, resolve_vlm_config
from backend.app.services.llm_refine_svc import (
    _extract_clean_html_table,
    _load_and_encode_image,
    llm_refine_svc,
)

client = TestClient(app)


def _make_test_image_b64(width: int = 120, height: int = 80, mode: str = "RGB") -> str:
    img = Image.new(mode, (width, height), color=(240, 240, 240))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def test_resolve_vlm_config_inheritance_and_override():
    base_cfg = LLMConfig(
        base_url="http://localhost:11434/v1",
        model_name="gemma4:12b-mlx",
        api_key="local-key",
        temperature=0.2,
        max_tokens=1024,
        timeout=30,
    )
    # 1. VLM 필드 미지정 시 기본 설정 상속 (온도/토큰/타임아웃은 VLM 기본값 적용)
    inherited = resolve_vlm_config(base_cfg)
    assert inherited.base_url == "http://localhost:11434/v1"
    assert inherited.model_name == "gemma4:12b-mlx"
    assert inherited.api_key == "local-key"
    assert inherited.max_tokens == 4096
    assert inherited.timeout == 120

    # 2. VLM 전용 설정 지정 시 우선 적용
    override_cfg = base_cfg.model_copy(
        update={
            "vlm_base_url": "https://ollama.com/v1",
            "vlm_model_name": "qwen3-vl:235b-cloud",
            "vlm_api_key": "cloud-secret",
            "vlm_temperature": 0.1,
            "vlm_max_tokens": 8192,
            "vlm_timeout": 180,
        }
    )
    resolved = resolve_vlm_config(override_cfg)
    assert resolved.base_url == "https://ollama.com/v1"
    assert resolved.model_name == "qwen3-vl:235b-cloud"
    assert resolved.api_key == "cloud-secret"
    assert resolved.temperature == 0.1
    assert resolved.max_tokens == 8192
    assert resolved.timeout == 180


def test_extract_clean_html_table():
    raw = """```html
<table border="1" class="my-tbl" style="width:100%">
  <tr>
    <th colspan="2" style="color:red">구분<br/>항목</th>
  </tr>
  <tr>
    <td rowspan="2" width="50">백자</td>
    <td>12점</td>
  </tr>
</table>
```"""
    cleaned = _extract_clean_html_table(raw)
    assert cleaned.startswith("<table")
    assert cleaned.endswith("</table>")
    assert 'colspan="2"' in cleaned
    assert 'rowspan="2"' in cleaned
    assert "<br/>" in cleaned
    assert "style=" not in cleaned
    assert "class=" not in cleaned
    assert "border=" not in cleaned
    assert "width=" not in cleaned

    with pytest.raises(RuntimeError):
        _extract_clean_html_table("표가 없는 일반 텍스트 응답입니다.")


def test_load_and_encode_image_path_traversal_and_base64():
    # Path Traversal 차단
    with pytest.raises(ValueError, match="허용되지 않은"):
        _load_and_encode_image(image_path="../../etc/passwd")

    # RGBA 투명 배경 + 리사이즈 처리 확인
    large_b64 = _make_test_image_b64(width=3000, height=1500, mode="RGBA")
    encoded, mime = _load_and_encode_image(image_base64=f"data:image/png;base64,{large_b64}", max_side=1024)
    assert mime == "image/jpeg"
    decoded = Image.open(io.BytesIO(base64.b64decode(encoded)))
    assert decoded.mode == "RGB"
    assert max(decoded.size) == 1024


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_post_vision_chat_ollama_native_and_openai_fallback():
    img_b64 = _make_test_image_b64()

    # 1. Ollama 네이티브 /api/chat 우선 호출 검증
    ollama_cfg = LLMConfig(
        base_url="http://localhost:11434/v1",
        model_name="qwen3-vl:8b",
        vlm_model_name="qwen3-vl:8b",
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"message": {"content": "<table><tr><td>OK</td></tr></table>"}}

    with patch("backend.app.services.llm_refine_svc.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_resp
        mock_client_cls.return_value.__aenter__.return_value = mock_client

        result = await llm_refine_svc._post_vision_chat(
            cfg=resolve_vlm_config(ollama_cfg),
            system_prompt="sys",
            user_text="usr",
            image_b64=img_b64,
        )
        assert "<table>" in result
        called_url, called_kwargs = mock_client.post.call_args[0][0], mock_client.post.call_args[1]
        assert called_url == "http://localhost:11434/api/chat"
        assert called_kwargs["json"]["think"] is False
        assert called_kwargs["json"]["messages"][1]["images"] == [img_b64]

    # 2. 비-Ollama 엔드포인트는 OpenAI 멀티모달 포맷(/v1/chat/completions) 사용
    openai_cfg = LLMConfig(
        base_url="https://api.example.com/v1",
        model_name="gpt-4o",
        vlm_base_url="https://api.example.com/v1",
        vlm_model_name="gpt-4o",
        vlm_api_key="sk-test",
    )
    mock_openai_resp = MagicMock()
    mock_openai_resp.status_code = 200
    mock_openai_resp.json.return_value = {
        "choices": [{"message": {"content": "<table><tr><td>Cloud</td></tr></table>"}, "finish_reason": "stop"}]
    }

    with patch("backend.app.services.llm_refine_svc.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_openai_resp
        mock_client_cls.return_value.__aenter__.return_value = mock_client

        result = await llm_refine_svc._post_vision_chat(
            cfg=resolve_vlm_config(openai_cfg),
            system_prompt="sys",
            user_text="usr",
            image_b64=img_b64,
        )
        assert "Cloud" in result
        called_url, called_kwargs = mock_client.post.call_args[0][0], mock_client.post.call_args[1]
        assert called_url == "https://api.example.com/v1/chat/completions"
        assert "think" not in called_kwargs["json"]
        user_content = called_kwargs["json"]["messages"][1]["content"]
        assert user_content[1]["type"] == "image_url"
        assert user_content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_api_default_table_vision_prompt():
    response = client.get("/api/llm/config/default-table-vision-prompt")
    assert response.status_code == 200
    data = response.json()
    assert "default_prompt" in data
    assert "<table>" in data["default_prompt"]
    assert "rowspan" in data["default_prompt"]


def test_api_table_image_candidates(tmp_path: Path):
    doc_dir = tmp_path / "doc_out" / "ocr"
    img_dir = doc_dir / "images"
    img_dir.mkdir(parents=True)

    img1 = img_dir / "page_2_table_1.jpg"
    img2 = img_dir / "page_2_table_2.jpg"
    Image.new("RGB", (60, 40), color=(255, 255, 255)).save(img1)
    Image.new("RGB", (60, 40), color=(255, 255, 255)).save(img2)

    content_list = [
        [],
        [
            {
                "type": "table",
                "content": {
                    "html": "<table><tr><td>청자</td><td>10점</td></tr></table>",
                    "table_caption": [{"type": "text", "content": "표 1. 청자 목록"}],
                    "image_source": {"path": "images/page_2_table_1.jpg"},
                },
            },
            {
                "type": "table",
                "content": {
                    "html": "<table><tr><td>백자 대접</td><td>신안 해저</td></tr></table>",
                    "table_caption": [{"type": "text", "content": "표 2. 백자 현황"}],
                    "image_source": {"path": "images/page_2_table_2.jpg"},
                },
            },
        ],
    ]
    cl_path = doc_dir / "sample_content_list_v2.json"
    cl_path.write_text(json.dumps(content_list, ensure_ascii=False), encoding="utf-8")

    with (
        patch("backend.app.routers.llm.OUTPUT_DIR", tmp_path),
        patch("backend.app.routers.llm.find_latest_content_list", return_value=(cl_path, content_list)),
    ):
        res = client.post(
            "/api/llm/table-image-candidates",
            json={
                "filename": "sample.pdf",
                "page_number": 2,
                "current_html": "<table><tr><td>백자 대접</td><td>신안</td></tr></table>",
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert len(data["candidates"]) == 2
        recommended = [c for c in data["candidates"] if c["is_recommended"]]
        assert len(recommended) == 1
        assert recommended[0]["image_path"].endswith("page_2_table_2.jpg")
        assert recommended[0]["image_url"].startswith("/output/")


def test_api_refine_table_vision_empty_and_mocked():
    # 빈 요청은 400 반환
    res_empty = client.post("/api/llm/refine-table-vision", json={})
    assert res_empty.status_code == 400

    # 정상 Mock 응답 검증
    with patch(
        "backend.app.services.llm_refine_svc.llm_refine_svc.refine_table_from_image",
        new_callable=AsyncMock,
    ) as mock_refine:
        mock_refine.return_value = {
            "success": True,
            "html": "<table><tr><td>유물명</td><td>수량</td></tr></table>",
            "model": "qwen3-vl:235b-cloud",
            "elapsed_seconds": 1.23,
        }
        res = client.post(
            "/api/llm/refine-table-vision",
            json={"image_base64": _make_test_image_b64()},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert data["model"] == "qwen3-vl:235b-cloud"
        assert "<table>" in data["html"]
