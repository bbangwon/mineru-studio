import type {
  EtlResult,
  PdfListResponse,
  ParseRequestParams,
  ParserConfig,
  BackupItem,
  BackupListResponse,
  CreateBackupRequest,
  RestoreBackupResponse,
  FolderTreeResponse,
  PartsStatusInfo,
} from '../types';

export async function getPdfList(): Promise<PdfListResponse> {
  const res = await fetch('/api/pdf/list');
  if (!res.ok) {
    throw new Error('PDF 목록을 불러오지 못했습니다.');
  }
  return res.json();
}

export async function selectPdf(filename: string): Promise<{ success: boolean; current: string; total_pages: number }> {
  const res = await fetch('/api/pdf/select', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filename }),
  });
  if (!res.ok) {
    throw new Error('PDF 선택 변경에 실패했습니다.');
  }
  return res.json();
}

export async function uploadPdf(file: File, folder?: string): Promise<{
  success: boolean;
  filename: string;
  folder?: string;
  relative_path?: string;
  total_pages: number;
  size_bytes: number;
}> {
  const formData = new FormData();
  formData.append('file', file);

  const url = folder ? `/api/pdf/upload?folder=${encodeURIComponent(folder)}` : '/api/pdf/upload';
  const res = await fetch(url, {
    method: 'POST',
    body: formData,
  });

  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || 'PDF 업로드에 실패했습니다.');
  }
  return res.json();
}

export interface PdfPageImageUrlParams {
  filename?: string;
  page: number;
  dpi?: number;
  fmt?: 'webp' | 'png';
}

export function getPdfPageImageUrl(params: PdfPageImageUrlParams): string {
  const safePage = Number.isFinite(params.page) ? Math.max(1, Math.floor(params.page)) : 1;
  const search = new URLSearchParams();
  search.set('page', String(safePage));
  if (params.filename) {
    search.set('filename', params.filename);
  }
  if (params.dpi !== undefined) {
    search.set('dpi', String(params.dpi));
  }
  if (params.fmt) {
    search.set('fmt', params.fmt);
  }
  return `/api/pdf/page-image?${search.toString()}`;
}

export function getOriginalPdfUrl(filename?: string, page?: number): string {
  const base = filename
    ? `/api/pdf?filename=${encodeURIComponent(filename)}`
    : '/api/pdf';
  if (page !== undefined && Number.isFinite(page) && page >= 1) {
    return `${base}#page=${Math.floor(page)}`;
  }
  return base;
}

export async function getEtlSample(strategy: string = 'general', filename?: string): Promise<EtlResult> {
  const params = new URLSearchParams({ strategy });
  if (filename) {
    params.set('filename', filename);
  }
  const res = await fetch(`/api/etl/sample?${params.toString()}`);
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || 'ETL 분석 샘플을 불러오지 못했습니다.');
  }
  return res.json();
}

export interface TokenizeResponse {
  tokens: number[];
  model: string;
  source: string;
}

export async function countTokensBatch(
  texts: string[],
  signal?: AbortSignal
): Promise<TokenizeResponse> {
  const res = await fetch('/api/etl/tokenize', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ texts }),
    signal,
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || '토큰 계산에 실패했습니다.');
  }
  return res.json();
}

export async function runEtlParse(params: ParseRequestParams): Promise<EtlResult> {
  const res = await fetch('/api/etl/parse', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });

  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || 'ETL 파이프라인 실행 중 오류가 발생했습니다.');
  }
  return res.json();
}

export async function startEtlJob(params: ParseRequestParams): Promise<{ success: boolean; task_id: string; status: string; message: string }> {
  const res = await fetch('/api/etl/parse-job', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });

  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || '백그라운드 태스크 등록에 실패했습니다.');
  }
  return res.json();
}

export async function getJobStatus(taskId: string): Promise<import('../types').JobStatusResponse> {
  const res = await fetch(`/api/etl/jobs/${encodeURIComponent(taskId)}`);
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || '태스크 상태 조회 실패');
  }
  return res.json();
}

export async function getActiveJob(): Promise<import('../types').JobStatusResponse | null> {
  try {
    const res = await fetch('/api/etl/jobs/active');
    if (!res.ok) return null;
    const data = await res.json();
    return data.active === false ? null : data;
  } catch {
    return null;
  }
}

export async function cancelJob(taskId: string): Promise<{ success: boolean; message?: string }> {
  const res = await fetch(`/api/etl/jobs/${encodeURIComponent(taskId)}/cancel`, {
    method: 'POST',
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || '작업 중단 요청에 실패했습니다.');
  }
  return res.json();
}

export async function saveEtlResult(data: EtlResult): Promise<import('../types').SaveEtlResponse> {
  const res = await fetch('/api/etl/save', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });

  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || '수정본 저장에 실패했습니다.');
  }
  return res.json();
}

export async function resetEtlResult(strategy: string = 'general', filename?: string): Promise<EtlResult> {
  const res = await fetch('/api/etl/reset', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ strategy, filename }),
  });

  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || '원본 데이터 초기화에 실패했습니다.');
  }
  return res.json();
}

export async function reindexEtlResult(data?: EtlResult): Promise<EtlResult> {
  const res = await fetch('/api/etl/reindex', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: data ? JSON.stringify(data) : JSON.stringify({}),
  });

  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || 'ID 재정렬에 실패했습니다.');
  }
  return res.json();
}

export async function getEtlPartsStatus(
  filename: string,
  backend?: string,
  method?: string,
  lang: string = 'korean'
): Promise<{
  filename: string;
  total_pages: number;
  parts_status: PartsStatusInfo | null;
  all_pipelines: PartsStatusInfo[];
}> {
  const params = new URLSearchParams({ filename, lang });
  if (backend) params.set('backend', backend);
  if (method) params.set('method', method);
  const res = await fetch(`/api/etl/parts/status?${params.toString()}`);
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || '분할 파싱 상태 조회에 실패했습니다.');
  }
  return res.json();
}

export async function mergeEtlParts(params: {
  filename: string;
  backend?: string;
  method?: string;
  lang?: string;
  strategy?: string;
  preserve_newlines?: boolean;
}): Promise<EtlResult> {
  const res = await fetch('/api/etl/parts/merge', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || '분할 파싱 결과 병합 및 청킹에 실패했습니다.');
  }
  return res.json();
}

export async function clearEtlParts(
  filename: string,
  backend?: string,
  method?: string,
  lang: string = 'korean'
): Promise<{ success: boolean; deleted: boolean; filename: string }> {
  const params = new URLSearchParams({ filename, lang });
  if (backend) params.set('backend', backend);
  if (method) params.set('method', method);
  const res = await fetch(`/api/etl/parts?${params.toString()}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || '분할 파싱 임시 데이터 삭제에 실패했습니다.');
  }
  return res.json();
}

export async function rechunkDocument(params: {
  filename: string;
  strategy?: string;
  preserve_newlines?: boolean;
}): Promise<EtlResult> {
  const res = await fetch('/api/etl/rechunk', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || '재청킹에 실패했습니다.');
  }
  return res.json();
}

// 5. Qdrant & 하이브리드 검색 API
export async function getQdrantConfig(): Promise<import('../types').QdrantConfig> {
  const res = await fetch('/api/qdrant/config');
  if (!res.ok) throw new Error('Qdrant 설정을 불러오지 못했습니다.');
  return res.json();
}

export async function saveQdrantConfig(
  config: import('../types').QdrantConfig
): Promise<{ success: boolean; config: import('../types').QdrantConfig }> {
  const res = await fetch('/api/qdrant/config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(config),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Qdrant 설정 저장에 실패했습니다.');
  }
  return res.json();
}

export async function testQdrantConnection(
  params?: Partial<import('../types').QdrantConfig>
): Promise<import('../types').QdrantTestResponse> {
  const res = await fetch('/api/qdrant/test-connection', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params || {}),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Qdrant 연결 테스트 실패');
  }
  return res.json();
}

export async function getQdrantCollections(): Promise<{
  success: boolean;
  current_collection: string;
  collections: string[];
  error?: string;
}> {
  const res = await fetch('/api/qdrant/collections');
  if (!res.ok) {
    throw new Error('Qdrant 컬렉션 목록을 불러오지 못했습니다.');
  }
  return res.json();
}

export async function startEmbedJob(params?: {
  collection_name?: string;
  recreate_collection?: boolean;
  chunks?: any[];
  parent_chunks?: any[];
}): Promise<{ success: boolean; message: string; total_chunks?: number; status: string }> {
  const res = await fetch('/api/etl/embed', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params || {}),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '임베딩 작업 등록 실패');
  }
  return res.json();
}

export async function getEmbedStatus(): Promise<import('../types').EmbedStatusResponse> {
  const res = await fetch('/api/etl/embed/status');
  if (!res.ok) {
    throw new Error('임베딩 상태 조회 실패');
  }
  return res.json();
}

export async function searchTest(
  query: string,
  limit: number = 10,
  collection_name?: string
): Promise<import('../types').SearchTestResponse> {
  const res = await fetch('/api/etl/search/test', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, limit, collection_name }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '하이브리드 검색 실패');
  }
  return res.json();
}

// 6. LLM 설정 및 청크 텍스트 자동 교정 API
export async function getLLMConfig(): Promise<import('../types').LLMConfig> {
  const res = await fetch('/api/llm/config');
  if (!res.ok) throw new Error('LLM 설정을 불러오지 못했습니다.');
  return res.json();
}

export async function saveLLMConfig(
  config: import('../types').LLMConfig
): Promise<{ success: boolean; config: import('../types').LLMConfig }> {
  const res = await fetch('/api/llm/config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(config),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'LLM 설정 저장에 실패했습니다.');
  }
  return res.json();
}

export async function getDefaultSystemPrompt(): Promise<{ default_prompt: string }> {
  const res = await fetch('/api/llm/config/default-prompt');
  if (!res.ok) throw new Error('기본 프롬프트를 불러오지 못했습니다.');
  return res.json();
}

export async function getDefaultSummaryPrompt(): Promise<{ default_prompt: string }> {
  const res = await fetch('/api/llm/config/default-summary-prompt');
  if (!res.ok) throw new Error('기본 요약 프롬프트를 불러오지 못했습니다.');
  return res.json();
}

export async function getDefaultParentSummaryPrompt(): Promise<{ default_prompt: string }> {
  const res = await fetch('/api/llm/config/default-parent-summary-prompt');
  if (!res.ok) throw new Error('기본 부모 요약 프롬프트를 불러오지 못했습니다.');
  return res.json();
}

export async function getDefaultTableVisionPrompt(): Promise<{ default_prompt: string }> {
  const res = await fetch('/api/llm/config/default-table-vision-prompt');
  if (!res.ok) throw new Error('기본 표 Vision 프롬프트를 불러오지 못했습니다.');
  return res.json();
}

export async function getDefaultRegionVisionPrompt(): Promise<{ default_prompt: string }> {
  const res = await fetch('/api/llm/config/default-region-vision-prompt');
  if (!res.ok) throw new Error('기본 구역 Vision 프롬프트를 불러오지 못했습니다.');
  return res.json();
}

export async function getLLMModels(
  baseUrl?: string,
  apiKey?: string
): Promise<{ success: boolean; models: string[] }> {
  const params = new URLSearchParams();
  if (baseUrl) params.append('base_url', baseUrl);
  if (apiKey) params.append('api_key', apiKey);
  const queryStr = params.toString() ? `?${params.toString()}` : '';
  const res = await fetch(`/api/llm/models${queryStr}`);
  if (!res.ok) throw new Error('모델 목록을 조회하지 못했습니다.');
  return res.json();
}

export async function testLLMConnection(
  params?: Partial<import('../types').LLMConfig>
): Promise<import('../types').LLMTestResponse> {
  const res = await fetch('/api/llm/test', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params || {}),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'LLM 연결 테스트 실패');
  }
  return res.json();
}

export async function refineChunkText(
  text: string,
  customPrompt?: string
): Promise<import('../types').LLMRefineResponse> {
  const res = await fetch('/api/llm/refine-chunk', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, custom_prompt: customPrompt }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '청크 텍스트 교정 실패');
  }
  return res.json();
}

export async function summarizeChunkText(
  text: string,
  customPrompt?: string,
  isParent?: boolean
): Promise<import('../types').LLMSummarizeResponse> {
  const res = await fetch('/api/llm/summarize-chunk', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      text,
      custom_prompt: customPrompt,
      is_parent: isParent ?? false,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '청크 요약 생성 실패');
  }
  return res.json();
}

export async function getTableImageCandidates(params: {
  filename: string;
  page_number: number;
  page_end?: number;
  current_html?: string;
}): Promise<import('../types').TableImageCandidatesResponse> {
  const res = await fetch('/api/llm/table-image-candidates', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '표 이미지 후보 조회 실패');
  }
  return res.json();
}

export async function refineTableWithVision(params: {
  image_path?: string;
  image_base64?: string;
  current_html?: string;
  include_current_html?: boolean;
  custom_prompt?: string;
}): Promise<import('../types').RefineTableVisionResponse> {
  const res = await fetch('/api/llm/refine-table-vision', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Vision LLM 표 HTML 재생성 실패');
  }
  return res.json();
}

export async function extractRegionWithVision(params: {
  image_base64: string;
  custom_prompt?: string;
}): Promise<import('../types').RegionVisionExtractResponse> {
  const res = await fetch('/api/llm/extract-region-vision', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Vision LLM 구역 텍스트 추출 실패');
  }
  return res.json();
}

export async function getDefaultRAGPrompt(): Promise<{ default_prompt: string }> {
  const res = await fetch('/api/llm/rag-query/default-prompt');
  if (!res.ok) throw new Error('RAG 기본 프롬프트를 불러오지 못했습니다.');
  return res.json();
}

export interface StreamRAGCallbacks {
  onStart?: (data: import('../types').RAGStreamStartPayload) => void;
  onToken?: (token: string) => void;
  onDone?: (data: import('../types').RAGStreamDonePayload) => void;
  onError?: (error: Error) => void;
}

export async function streamRAGQuery(
  params: import('../types').RAGStreamRequest,
  callbacks: StreamRAGCallbacks,
  signal?: AbortSignal
): Promise<void> {
  const res = await fetch('/api/llm/rag-query/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
    signal,
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `RAG 요청 실패 (HTTP ${res.status})`);
  }

  if (!res.body) {
    throw new Error('응답 스트림 본문이 비어 있습니다.');
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';

      let currentEvent = '';
      for (const line of lines) {
        const trimmed = line.trim();
        if (trimmed.startsWith('event: ')) {
          currentEvent = trimmed.slice(7).trim();
        } else if (trimmed.startsWith('data: ')) {
          const dataStr = trimmed.slice(6).trim();
          try {
            const data = JSON.parse(dataStr);
            const eventName = data.event || currentEvent;
            if (eventName === 'start' && callbacks.onStart) {
              callbacks.onStart(data);
            } else if (eventName === 'token' && callbacks.onToken) {
              callbacks.onToken(data.token || '');
            } else if (eventName === 'done' && callbacks.onDone) {
              callbacks.onDone(data);
            } else if (eventName === 'error' && callbacks.onError) {
              callbacks.onError(new Error(data.message || 'RAG 스트리밍 오류 발생'));
            }
          } catch (e) {
            console.warn('SSE JSON parse error:', e, dataStr);
          }
        }
      }
    }
  } catch (err: any) {
    if (signal?.aborted) {
      return; // 사용자에 의한 취소
    }
    if (callbacks.onError) {
      callbacks.onError(err);
    } else {
      throw err;
    }
  }
}

export async function deletePdfDocument(
  filename: string,
  deleteVectors: boolean = true
): Promise<{ success: boolean; message: string; current_selected_pdf?: string }> {
  const res = await fetch(`/api/pdf/${encodeURIComponent(filename)}?delete_vectors=${deleteVectors}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || '문서 삭제에 실패했습니다.');
  }
  return res.json();
}

export async function resetEtlByFilename(
  filename: string,
  deleteVectors: boolean = true
): Promise<{ success: boolean; message: string }> {
  const res = await fetch(`/api/etl/${encodeURIComponent(filename)}?delete_vectors=${deleteVectors}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || '파싱 산출물 초기화에 실패했습니다.');
  }
  return res.json();
}

// ----------------------------------------------------
// Parser Configuration API
// ----------------------------------------------------

export async function getParserConfig(): Promise<ParserConfig> {
  const res = await fetch('/api/parser/config');
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '파서 설정을 불러오지 못했습니다.');
  }
  return res.json();
}

export async function saveParserConfig(
  config: ParserConfig
): Promise<{ success: boolean; config: ParserConfig }> {
  const res = await fetch('/api/parser/config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(config),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '파서 설정을 저장하지 못했습니다.');
  }
  return res.json();
}

export async function resetParserConfig(): Promise<{ success: boolean; config: ParserConfig }> {
  const res = await fetch('/api/parser/config/reset', {
    method: 'POST',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '파서 설정을 초기화하지 못했습니다.');
  }
  return res.json();
}

// ----------------------------------------------------
// Backup & Restore API
// ----------------------------------------------------

export async function getBackupList(): Promise<BackupListResponse> {
  const res = await fetch('/api/backup/list');
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '백업 목록을 불러오지 못했습니다.');
  }
  return res.json();
}

export async function createBackup(
  req: CreateBackupRequest
): Promise<{ success: boolean; manifest: BackupItem; message: string }> {
  const res = await fetch('/api/backup/create', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '백업 생성에 실패했습니다.');
  }
  return res.json();
}

export async function restoreBackup(
  backupId: string,
  createSafetyBackup: boolean = true,
  wipeExisting: boolean = false
): Promise<RestoreBackupResponse> {
  const res = await fetch(`/api/backup/${encodeURIComponent(backupId)}/restore`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      create_safety_backup: createSafetyBackup,
      wipe_existing: wipeExisting,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '백업 복원 중 오류가 발생했습니다.');
  }
  return res.json();
}

export async function deleteBackup(
  backupId: string
): Promise<{ success: boolean; message: string }> {
  const res = await fetch(`/api/backup/${encodeURIComponent(backupId)}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '백업 삭제에 실패했습니다.');
  }
  return res.json();
}

export async function uploadBackup(
  file: File,
  restoreImmediately: boolean = false,
  wipeExisting: boolean = false
): Promise<{ success: boolean; backup_id: string; manifest: BackupItem; restored: boolean; message: string }> {
  const formData = new FormData();
  formData.append('file', file);

  const res = await fetch(
    `/api/backup/upload?restore_immediately=${restoreImmediately}&wipe_existing=${wipeExisting}`,
    {
      method: 'POST',
      body: formData,
    }
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '백업 파일 업로드에 실패했습니다.');
  }
  return res.json();
}

export async function getFolderTree(): Promise<FolderTreeResponse> {
  const res = await fetch('/api/pdf/folders');
  if (!res.ok) {
    throw new Error('폴더 목록을 불러오지 못했습니다.');
  }
  return res.json();
}

export async function createFolder(folderPath: string): Promise<{ success: boolean; message: string; path: string }> {
  const res = await fetch('/api/pdf/folders', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ folder_path: folderPath }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '폴더 생성에 실패했습니다.');
  }
  return res.json();
}

export async function deleteFolder(
  folderPath: string,
  evacuateTo: string = ''
): Promise<{ success: boolean; message: string; evacuated_count: number }> {
  const res = await fetch(`/api/pdf/folders/${encodeURIComponent(folderPath)}?evacuate_to=${encodeURIComponent(evacuateTo)}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '폴더 삭제에 실패했습니다.');
  }
  return res.json();
}

export async function movePdfFiles(
  filenames: string[],
  targetFolder: string
): Promise<{ success: boolean; moved_count: number; moved: any[]; errors: string[] }> {
  const res = await fetch('/api/pdf/folders/move', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filenames, target_folder: targetFolder }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || '파일 이동에 실패했습니다.');
  }
  return res.json();
}




