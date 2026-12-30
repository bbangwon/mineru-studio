from difflib import SequenceMatcher
import logging
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app.common import OUTPUT_DIR, find_latest_content_list
from backend.app.services.llm_config_svc import (
    LLMConfig,
    get_default_system_prompt,
    get_default_summary_prompt,
    get_default_parent_summary_prompt,
    get_default_region_vision_prompt,
    get_default_table_vision_prompt,
    get_llm_config,
    save_llm_config,
)
from backend.app.services.llm_refine_svc import llm_refine_svc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/llm", tags=["llm"])


class LLMTestRequest(BaseModel):
    base_url: Optional[str] = None
    model_name: Optional[str] = None
    temperature: Optional[float] = None
    api_key: Optional[str] = None
    timeout: Optional[int] = None


class RefineChunkRequest(BaseModel):
    text: str
    custom_prompt: Optional[str] = None


class SummarizeChunkRequest(BaseModel):
    text: str
    custom_prompt: Optional[str] = None
    is_parent: Optional[bool] = False


class TableImageCandidatesRequest(BaseModel):
    filename: str
    page_number: int
    page_end: Optional[int] = None
    current_html: Optional[str] = None


class RefineTableVisionRequest(BaseModel):
    image_path: Optional[str] = None
    image_base64: Optional[str] = None
    current_html: Optional[str] = None
    include_current_html: bool = False
    custom_prompt: Optional[str] = None


class RegionVisionExtractRequest(BaseModel):
    image_base64: str
    custom_prompt: Optional[str] = None


@router.get("/config")
async def api_get_llm_config():
    """현재 저장된 LLM 설정 조회"""
    return get_llm_config()


@router.post("/config")
async def api_save_llm_config(config: LLMConfig):
    """LLM 설정 저장 및 영속화"""
    try:
        saved = save_llm_config(config)
        return {"success": True, "config": saved}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"LLM 설정 저장 실패: {str(e)}")


@router.get("/config/default-prompt")
async def api_get_default_prompt():
    """기본 시스템 프롬프트 텍스트 조회"""
    return {"default_prompt": get_default_system_prompt()}


@router.get("/config/default-summary-prompt")
async def api_get_default_summary_prompt():
    """기본 청크 요약 시스템 프롬프트 텍스트 조회"""
    return {"default_prompt": get_default_summary_prompt()}


@router.get("/config/default-parent-summary-prompt")
async def api_get_default_parent_summary_prompt():
    """기본 부모 청크 요약 시스템 프롬프트 텍스트 조회"""
    return {"default_prompt": get_default_parent_summary_prompt()}


@router.get("/config/default-table-vision-prompt")
async def api_get_default_table_vision_prompt():
    """기본 표 이미지 HTML 변환 VLM 시스템 프롬프트 조회"""
    return {"default_prompt": get_default_table_vision_prompt()}


@router.get("/config/default-region-vision-prompt")
async def api_get_default_region_vision_prompt():
    """기본 PDF 선택 구역 텍스트 추출 VLM 시스템 프롬프트 조회"""
    return {"default_prompt": get_default_region_vision_prompt()}


@router.get("/models")
async def api_get_llm_models(
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
):
    """지정되거나 저장된 LLM 엔드포인트에서 사용 가능한 모델 목록 조회"""
    cfg = get_llm_config()
    if base_url:
        cfg.base_url = base_url
    if api_key is not None:
        cfg.api_key = api_key
    models = await llm_refine_svc.fetch_models(cfg)
    return {"success": True, "models": models}


@router.post("/test")
async def api_test_llm_connection(req: Optional[LLMTestRequest] = None):
    """LLM 엔드포인트 연결 테스트"""
    cfg = get_llm_config()
    if req:
        if req.base_url:
            cfg.base_url = req.base_url
        if req.model_name:
            cfg.model_name = req.model_name
        if req.temperature is not None:
            cfg.temperature = req.temperature
        if req.api_key is not None:
            cfg.api_key = req.api_key
        if req.timeout is not None:
            cfg.timeout = req.timeout

    res = await llm_refine_svc.test_connection(cfg)
    return res


@router.post("/refine-chunk")
async def api_refine_chunk(req: RefineChunkRequest):
    """단일 청크 텍스트 LLM 자동 교정"""
    if not req.text or not req.text.strip():
        raise HTTPException(status_code=400, detail="교정할 텍스트가 비어 있습니다.")

    try:
        result = await llm_refine_svc.refine_chunk_text(
            text=req.text,
            custom_prompt=req.custom_prompt,
        )
        return result
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"텍스트 교정 중 오류가 발생했습니다: {str(e)}",
        )


@router.post("/summarize-chunk")
async def api_summarize_chunk(req: SummarizeChunkRequest):
    """단일 청크(Child/Parent) 텍스트 LLM 동적 적응형 요약 생성"""
    if not req.text or not req.text.strip():
        raise HTTPException(status_code=400, detail="요약할 텍스트가 비어 있습니다.")

    try:
        result = await llm_refine_svc.summarize_chunk_text(
            text=req.text,
            custom_prompt=req.custom_prompt,
            is_parent=bool(req.is_parent),
        )
        return result
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"청크 요약 중 오류가 발생했습니다: {str(e)}",
        )


def _strip_html_for_similarity(html_text: Optional[str]) -> str:
    if not html_text:
        return ""
    text = re.sub(r"<[^>]+>", " ", html_text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_caption_str(caption_val: Any) -> str:
    if isinstance(caption_val, str):
        return caption_val.strip()
    if isinstance(caption_val, list):
        parts = []
        for item in caption_val:
            if isinstance(item, dict):
                parts.append(str(item.get("content", "")).strip())
            elif isinstance(item, str):
                parts.append(item.strip())
        return " ".join(p for p in parts if p)
    return ""


@router.post("/table-image-candidates")
async def api_get_table_image_candidates(req: TableImageCandidatesRequest):
    """청크 스키마 변경 없이 content_list_v2.json에서 해당 페이지의 표 이미지 후보를 온디맨드 조회합니다."""
    if not req.filename or not req.filename.strip():
        return {"success": True, "candidates": []}

    found = find_latest_content_list(req.filename.strip())
    if not found:
        return {"success": True, "candidates": []}

    content_list_path, data = found
    if not isinstance(data, list) or not data:
        return {"success": True, "candidates": []}

    p_start = max(1, req.page_number)
    p_end = max(p_start, req.page_end or p_start)
    output_root = OUTPUT_DIR.resolve()
    base_dir = content_list_path.parent
    cur_plain = _strip_html_for_similarity(req.current_html)

    raw_candidates: List[Dict[str, Any]] = []

    def _collect_table_block(block: Dict[str, Any], page_num: int):
        if not isinstance(block, dict) or block.get("type") != "table":
            return
        content = block.get("content")
        if isinstance(content, dict):
            img_rel = ((content.get("image_source") or {}).get("path") or "").strip()
            block_html = content.get("html") or ""
            caption_str = _extract_caption_str(content.get("table_caption"))
        else:
            img_rel = (block.get("img_path") or "").strip()
            block_html = block.get("table_body") or block.get("html") or ""
            caption_str = _extract_caption_str(block.get("table_caption"))

        if not img_rel:
            return
        full_img = (base_dir / img_rel).resolve()
        if not full_img.is_relative_to(output_root) or not full_img.is_file():
            return

        rel_from_output = full_img.relative_to(output_root).as_posix()
        encoded_url = "/output/" + "/".join(quote(seg) for seg in rel_from_output.split("/"))

        blk_plain = _strip_html_for_similarity(block_html)
        if cur_plain and blk_plain:
            sim = round(SequenceMatcher(None, cur_plain[:1500], blk_plain[:1500]).ratio(), 4)
        else:
            sim = 0.0

        raw_candidates.append({
            "image_path": rel_from_output,
            "image_url": encoded_url,
            "page_number": page_num,
            "caption": caption_str or None,
            "similarity_score": sim,
            "is_recommended": False,
        })

    if isinstance(data[0], list):
        # MinerU v2: 페이지별 리스트
        for page_idx, page_blocks in enumerate(data):
            page_num = page_idx + 1
            if p_start <= page_num <= p_end and isinstance(page_blocks, list):
                for blk in page_blocks:
                    _collect_table_block(blk, page_num)
    else:
        # MinerU v1: flat 리스트
        for blk in data:
            if isinstance(blk, dict):
                page_num = int(blk.get("page_idx", 0)) + 1
                if p_start <= page_num <= p_end:
                    _collect_table_block(blk, page_num)

    if len(raw_candidates) == 1:
        raw_candidates[0]["is_recommended"] = True
    elif len(raw_candidates) > 1:
        best_idx = max(range(len(raw_candidates)), key=lambda i: raw_candidates[i]["similarity_score"])
        raw_candidates[best_idx]["is_recommended"] = True

    return {"success": True, "candidates": raw_candidates}


@router.post("/refine-table-vision")
async def api_refine_table_vision(req: RefineTableVisionRequest):
    """표 이미지를 Vision LLM으로 분석하여 순수 HTML <table> 코드로 재생성합니다."""
    if not (req.image_path and req.image_path.strip()) and not (req.image_base64 and req.image_base64.strip()):
        raise HTTPException(status_code=400, detail="표 이미지 경로 또는 이미지 데이터가 필요합니다.")

    try:
        result = await llm_refine_svc.refine_table_from_image(
            image_path=req.image_path,
            image_base64=req.image_base64,
            current_html=req.current_html,
            include_current_html=req.include_current_html,
            custom_prompt=req.custom_prompt,
        )
        return result
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Vision LLM 표 HTML 재생성 중 오류가 발생했습니다: {str(e)}",
        )


@router.post("/extract-region-vision")
async def api_extract_region_vision(req: RegionVisionExtractRequest):
    """PDF에서 선택한 특정 구역 이미지를 Vision LLM으로 판독하여 텍스트로 추출합니다."""
    if not req.image_base64 or not req.image_base64.strip():
        raise HTTPException(status_code=400, detail="구역 이미지 데이터가 비어 있습니다.")

    try:
        result = await llm_refine_svc.extract_region_text(
            image_base64=req.image_base64,
            custom_prompt=req.custom_prompt,
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Vision LLM 구역 텍스트 추출 중 오류가 발생했습니다: {str(e)}",
        )


class RAGStreamRequest(BaseModel):
    query: str
    collection_name: Optional[str] = None
    limit: Optional[int] = 5
    use_parent_context: Optional[bool] = True
    system_prompt: Optional[str] = None
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None


@router.get("/rag-query/default-prompt")
async def api_get_default_rag_prompt():
    """RAG 기본 시스템 프롬프트 조회"""
    from backend.app.services.llm_refine_svc import get_default_rag_prompt
    return {"default_prompt": get_default_rag_prompt()}


@router.post("/rag-query/stream")
async def api_stream_rag_query(req: RAGStreamRequest):
    """자연어 질문에 대한 하이브리드 검색 후 LLM 스트리밍 답변 생성 (SSE)"""
    import json
    import time
    from fastapi.responses import StreamingResponse

    from backend.app.services.embedding_svc import embedding_svc
    from backend.app.services.qdrant_config_svc import get_qdrant_config

    if not req.query or not req.query.strip():
        raise HTTPException(status_code=400, detail="질문(Query)이 비어 있습니다.")

    qdrant_cfg = get_qdrant_config()
    target_col = req.collection_name or qdrant_cfg.collection_name
    llm_cfg = get_llm_config()

    # 1. 하이브리드 검색 실행 및 지연시간 측정
    search_t0 = time.perf_counter()
    try:
        retrieved_chunks = embedding_svc.hybrid_search(
            query=req.query,
            limit=req.limit or 5,
            config=qdrant_cfg,
            collection_name=target_col,
        )
    except Exception as search_err:
        logger.warning(f"RAG 하이브리드 검색 실패: {search_err}")
        retrieved_chunks = []

    search_elapsed = round(time.perf_counter() - search_t0, 3)

    async def sse_generator():
        use_parent = True if req.use_parent_context is None else req.use_parent_context
        used_context = llm_refine_svc.build_rag_context(
            retrieved_chunks,
            use_parent_context=use_parent,
        )

        # 1. 검색 메타데이터 및 청크 목록 전송
        start_payload = {
            "event": "start",
            "collection_name": target_col,
            "search_elapsed_seconds": search_elapsed,
            "retrieved_chunks": retrieved_chunks,
            "used_context": used_context,
            "model_name": llm_cfg.model_name,
        }
        yield f"event: start\ndata: {json.dumps(start_payload, ensure_ascii=False)}\n\n"

        # 2. LLM 스트리밍 토큰 생성
        llm_t0 = time.perf_counter()
        try:
            async for token in llm_refine_svc.stream_rag_answer(
                query=req.query,
                retrieved_chunks=retrieved_chunks,
                use_parent_context=use_parent,
                custom_system_prompt=req.system_prompt,
                temperature=req.temperature,
                max_tokens=req.max_tokens,
            ):
                token_payload = {"event": "token", "token": token}
                yield f"event: token\ndata: {json.dumps(token_payload, ensure_ascii=False)}\n\n"

            llm_elapsed = round(time.perf_counter() - llm_t0, 3)
            total_elapsed = round(search_elapsed + llm_elapsed, 3)
            done_payload = {
                "event": "done",
                "llm_elapsed_seconds": llm_elapsed,
                "total_elapsed_seconds": total_elapsed,
            }
            yield f"event: done\ndata: {json.dumps(done_payload, ensure_ascii=False)}\n\n"
        except Exception as e:
            logger.error(f"RAG LLM 스트리밍 실패: {e}")
            err_payload = {"event": "error", "message": str(e)}
            yield f"event: error\ndata: {json.dumps(err_payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        sse_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
