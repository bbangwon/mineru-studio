import base64
import io
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.main import app
from backend.app.services.llm_config_svc import (
    DEFAULT_REGION_VISION_PROMPT,
    LLMConfig,
    get_default_region_vision_prompt,
)
from backend.app.services.llm_refine_svc import llm_refine_svc

client = TestClient(app)


def _make_test_image_b64(width: int = 160, height: int = 90) -> str:
    img = Image.new("RGB", (width, height), color=(245, 245, 245))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_default_region_vision_prompt_config():
    assert "구역" in get_default_region_vision_prompt()
    assert "Markdown" in get_default_region_vision_prompt()
    # 기존 llm_config.json에 필드가 없어도 기본 프롬프트가 채워져야 함
    assert LLMConfig().region_vision_prompt == DEFAULT_REGION_VISION_PROMPT


def test_api_default_region_vision_prompt():
    res = client.get("/api/llm/config/default-region-vision-prompt")
    assert res.status_code == 200
    data = res.json()
    assert "default_prompt" in data
    assert data["default_prompt"] == DEFAULT_REGION_VISION_PROMPT


def test_api_extract_region_vision_empty_image():
    res = client.post("/api/llm/extract-region-vision", json={"image_base64": ""})
    assert res.status_code == 400

    res_missing = client.post("/api/llm/extract-region-vision", json={})
    assert res_missing.status_code == 422


def test_api_extract_region_vision_mocked():
    with patch(
        "backend.app.services.llm_refine_svc.llm_refine_svc.extract_region_text",
        new_callable=AsyncMock,
    ) as mock_extract:
        mock_extract.return_value = {
            "success": True,
            "text": "선택 구역에서 추출된 텍스트",
            "model": "qwen3-vl:235b-cloud",
            "elapsed_seconds": 0.42,
        }
        res = client.post(
            "/api/llm/extract-region-vision",
            json={"image_base64": _make_test_image_b64()},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert data["text"] == "선택 구역에서 추출된 텍스트"
        assert data["model"] == "qwen3-vl:235b-cloud"
        mock_extract.assert_awaited_once()
        assert mock_extract.call_args.kwargs["image_base64"].startswith("iVBOR")


def test_api_extract_region_vision_value_error():
    with patch(
        "backend.app.services.llm_refine_svc.llm_refine_svc.extract_region_text",
        new_callable=AsyncMock,
    ) as mock_extract:
        mock_extract.side_effect = ValueError("유효하지 않은 base64 이미지 데이터입니다.")
        res = client.post(
            "/api/llm/extract-region-vision",
            json={"image_base64": "not-an-image"},
        )
        assert res.status_code == 400
        assert "유효하지 않은" in res.json()["detail"]


@pytest.mark.anyio
async def test_extract_region_text_uses_region_prompt_and_cleans_fence():
    img_b64 = _make_test_image_b64()
    cfg = LLMConfig(
        vlm_model_name="qwen3-vl:8b",
        region_vision_prompt="테스트 구역 프롬프트",
    )

    with patch.object(
        llm_refine_svc, "_post_vision_chat", new_callable=AsyncMock
    ) as mock_chat:
        mock_chat.return_value = "```\n추출된 텍스트 본문\n```"
        result = await llm_refine_svc.extract_region_text(
            image_base64=img_b64,
            config=cfg,
        )

    assert result["success"] is True
    assert result["text"] == "추출된 텍스트 본문"
    assert result["model"] == "qwen3-vl:8b"
    kwargs = mock_chat.call_args.kwargs
    assert kwargs["system_prompt"] == "테스트 구역 프롬프트"
    assert kwargs["mime_type"] == "image/jpeg"
    assert kwargs["image_b64"]


@pytest.mark.anyio
async def test_extract_region_text_custom_prompt_override_and_empty_guard():
    with pytest.raises(ValueError):
        await llm_refine_svc.extract_region_text(image_base64="   ")

    img_b64 = _make_test_image_b64()
    cfg = LLMConfig(region_vision_prompt="기본 구역 프롬프트")

    with patch.object(
        llm_refine_svc, "_post_vision_chat", new_callable=AsyncMock
    ) as mock_chat:
        mock_chat.return_value = "사용자 지정 결과"
        result = await llm_refine_svc.extract_region_text(
            image_base64=img_b64,
            custom_prompt=" 사용자 지정 프롬프트 ",
            config=cfg,
        )

    assert result["text"] == "사용자 지정 결과"
    assert mock_chat.call_args.kwargs["system_prompt"] == "사용자 지정 프롬프트"
