export interface PdfItemStats {
  total_chunks: number;
  parent_sections: number;
  parent_chunks: number;
  tables_count: number;
  estimated_tokens: number;
}

export interface PartsBatchInfo {
  start_page: number;
  end_page: number;
  pages_count: number;
  elapsed_time: number;
  parsed_at: number;
}

export interface PartsStatusInfo {
  tier?: string;
  method?: string;
  lang?: string;
  total_pages: number;
  parsed_pages: number[];
  parsed_count: number;
  remaining_count: number;
  parsed_ranges: [number, number][];
  batches: PartsBatchInfo[];
  has_merged_output?: boolean;
  last_updated?: number;
}

export interface PdfItem {
  filename: string;
  folder?: string;
  relative_path?: string;
  size_bytes: number;
  total_pages: number;
  is_current: boolean;
  mtime?: number;
  etl_status?: 'not_started' | 'partial' | 'running' | 'completed' | 'failed';
  backend?: string;
  method?: string;
  strategy?: string;
  has_saved_edit?: boolean;
  is_embedded?: boolean;
  active_job?: {
    task_id: string;
    status: string;
    progress_msg?: string;
    elapsed_time?: number;
  } | null;
  stats?: PdfItemStats | null;
  parts_info?: PartsStatusInfo | null;
  last_modified?: string | null;
}

export interface FolderNode {
  name: string;
  path: string;
  depth: number;
  doc_count: number;
  total_doc_count: number;
  subfolders: FolderNode[];
}

export interface FolderTreeResponse {
  root: FolderNode;
  total_documents: number;
}

export interface QdrantStatus {
  connected: boolean;
  mode?: string;
  collection?: string;
  error?: string | null;
  used_cache?: boolean;
}

export interface GlobalStats {
  total_pdfs: number;
  parsed_pdfs: number;
  running_jobs: number;
  total_chunks: number;
  embedded_pdfs: number;
  qdrant_connected?: boolean;
}

export interface PdfListResponse {
  pdfs: PdfItem[];
  current: string | null;
  global_stats?: GlobalStats;
  qdrant_status?: QdrantStatus;
}


// 1. Section (목차 노드 / 거시 계층)
export interface SectionNode {
  id: string;                      // 예: "d_xxxx_s01"
  title: string;                   // "제1장 총칙"
  level: number;                   // 1 (장), 2 (절), 3 (관) ...
  parent_section_id?: string;      // 상위 섹션 참조
  breadcrumbs: string[];           // ["규정집", "제1장 총칙"]
  parent_chunk_ids: string[];      // 소속된 Parent 청크 ID 목록
  child_chunk_ids: string[];       // 소속된 Child 청크 ID 목록 (하위 호환 및 편의)
  full_text?: string;
  page_range: [number, number];
  bbox?: number[];
}

// 하위 호환성 타입 별칭
export type ParentSection = SectionNode;

export type SectionInsertPosition =
  | { type: 'end' }
  | { type: 'start' }
  | { type: 'after'; sectionId: string };

// 2. Parent Chunk (문맥 / 중간 계층, ~2048 tokens)
export interface ParentChunk {
  parent_chunk_id: string;         // 예: "d_xxxx_p001"
  id?: string;                     // 호환성 별칭
  section_id: string;              // 소속 섹션 ID ("d_xxxx_s01")
  title?: string;                  // 서브섹션명 또는 "제1조(목적)"
  text: string;                    // LLM 주입용 결합 문맥 텍스트 (~2048 토큰)
  token_estimate: number;
  child_chunk_ids: string[];       // 소속된 Child 청크 ID 목록
  page_range: [number, number];
  breadcrumbs?: string[];
  summary?: string;                // 부모 청크 핵심 요약문
  is_edited?: boolean;
}

export type ParentInsertPosition =
  | { type: 'end' }
  | { type: 'start' }
  | { type: 'after'; parentId: string };

// 3. Child Chunk (검색 / 미시 계층, ~512 tokens or Atomic Table or Composite)
export interface EmbeddedTableItem {
  table_index: number;
  table_id?: string;
  caption?: string;
  footnote?: string;
  raw_html?: string;
  table_type?: string;
  row_count?: number;
  token_estimate?: number;
  page_number?: number;
  page_end?: number;
}

export type ChildInsertPosition =
  | { type: 'end' }
  | { type: 'start' }
  | { type: 'after'; chunkId: string };

export interface AddChildData {
  parentChunkId: string;
  text: string;
  chunkType?: string;              // 레거시 호환용 (단일 복합 모델 전환 후 내부 자동 결정)
  pageNumber: number;
  pageEnd?: number;
  rawHtml?: string;
  tableCaption?: string;
  tableFootnote?: string;
  tables?: EmbeddedTableItem[];
  articleNo?: string;              // 조문 번호 (예: "제1조")
  articleTitle?: string;           // 조문 제목 (예: "목적")
  customTags?: string[];
  insertPosition?: 'end' | 'start' | 'after';
  insertAfterChunkId?: string;
}

export interface ChildChunk {
  chunk_id: string;                // 예: "d_xxxx_c001"
  parent_chunk_id: string;         // 소속 Parent 청크 ID ("d_xxxx_p001")
  parent_id?: string;              // 하위 호환성 별칭 (일부 컴포넌트 호환)
  section_id: string;              // 소속 Section ID ("d_xxxx_s01")
  chunk_type?: string;             // [DEPRECATED] 단일 복합 모델 수렴: getChunkKind()로 파생 계산
  text: string;                    // 검색/임베딩 대상 텍스트 (~512 토큰 or 표 요약)
  token_estimate: number;
  page_number: number;
  page_end?: number;
  breadcrumbs: string[];           // ["제1장 총칙", "제1조(목적)"]
  raw_html?: string;               // 표 원형 보존 (복수 표 결합 지원 완성형 HTML)
  table_caption?: string;          // 단독 표 하위 호환용 캡션
  table_footnote?: string;         // 단독 표 하위 호환용 각주
  tables?: EmbeddedTableItem[];    // 청크에 포함된 개별 표 목록 (0개 이상)
  image_path?: string;
  image_url?: string;
  table_type?: string;
  is_table?: boolean;              // [DEPRECATED] tables 배열 기준으로 판단
  is_atomic_table?: boolean;       // [DEPRECATED]
  is_edited?: boolean;
  is_ignored?: boolean;            // Vector DB 임베딩 제외 플래그
  parent_text?: string;            // 부모 청크 전체 문맥 텍스트
  summary?: string;                // 청크 핵심 요약문
  metadata?: Record<string, any>;
}

export interface SaveEtlResponse {
  success: boolean;
  message: string;
  saved_at: number;
  total_chunks: number;
}

export interface EtlStats {
  total_sections?: number;
  total_parent_sections: number;
  total_parent_chunks?: number;
  total_child_chunks: number;
  paragraph_chunks: number;
  table_chunks: number;
  composite_chunks?: number;
  article_chunks?: number;
  total_words: number;
}

// 4. 전체 ETL 결과 컨테이너 (3단계 계층 Single Source of Truth)
export interface HierarchicalEtlResult {
  doc_id: string;
  doc_title: string;
  strategy?: 'general' | 'legal' | string;
  stats: EtlStats;
  sections: SectionNode[];
  parent_sections?: SectionNode[]; // 하위 호환성 별칭
  parent_chunks: ParentChunk[];
  child_chunks: ChildChunk[];
  elapsed_time?: number;
  active_pdf?: string;
  total_pages?: number;
  preserve_newlines?: boolean;
}

// 하위 호환성 타입 별칭
export type EtlResult = HierarchicalEtlResult;

export interface ParseRequestParams {
  filename?: string;
  all_pages?: boolean;
  start_page?: number | null;
  end_page?: number | null;
  lang?: string;
  backend?: string;
  method?: string;
  formula?: boolean;
  strategy?: 'general' | 'legal' | string;
  preserve_newlines?: boolean;
  mode?: 'full' | 'part' | 'merge_chunk';
}

export interface JobStatusResponse {
  task_id: string;
  status: 'pending' | 'running' | 'completed' | 'failed' | 'cancelled';
  mode?: 'full' | 'part' | 'merge_chunk';
  progress_msg?: string;
  elapsed_time?: number;
  cancel_requested?: boolean;
  progress_pct?: number | null;
  filename?: string;
  strategy?: string;
  result?: HierarchicalEtlResult & {
    mode?: string;
    parts_status?: PartsStatusInfo;
    batch_pages?: number[];
  };
  error?: string;
  active?: boolean;
}

// 5. Qdrant & 하이브리드 임베딩 관련 타입
export interface QdrantConfig {
  mode: 'embedded' | 'remote';
  local_path: string;
  url?: string;
  api_key?: string | null;
  collection_name: string;
  recreate_collection: boolean;
  dense_model_name?: string;
  dense_dim?: number;
  batch_size?: number;
  dense_vector_name?: string;
  sparse_vector_name?: string;
}

export interface QdrantTestResponse {
  success: boolean;
  mode: string;
  target: string;
  collections?: string[];
  collections_count?: number;
  message: string;
  error?: string;
}

export interface EmbedStatusResponse {
  status: 'idle' | 'running' | 'done' | 'error';
  progress_msg: string;
  progress_pct: number;
  last_result?: {
    success: boolean;
    collection_name: string;
    total_chunks: number;
    upserted_count: number;
    elapsed_time: number;
    dense_dim: number;
    export_file?: string;
  };
  error?: string | null;
  elapsed_time: number;
}

export interface SearchResultItem {
  rank: number;
  id: string;
  score: number;
  chunk_id: string;
  parent_chunk_id?: string;
  parent_text?: string;
  section_id?: string;
  text: string;
  title: string;
  page_number?: number;
  page_end?: number;
  page_idx: number;
  chunk_type: string;
  heading_hierarchy: string[];
  breadcrumbs?: string[];
  token_count: number;
  token_estimate?: number;
  raw_html?: string;
  table_caption?: string;
  table_footnote?: string;
  is_table?: boolean;
  image_url?: string | null;
  metadata?: Record<string, any>;
  payload?: Record<string, any>;
}

export interface SearchTestResponse {
  success: boolean;
  query: string;
  collection_name: string;
  total_matches: number;
  results: SearchResultItem[];
}

// 6. LLM 설정 및 텍스트 자동 교정 관련 타입
export interface LLMConfig {
  base_url: string;
  model_name: string;
  api_key?: string;
  temperature: number;
  max_tokens: number;
  timeout?: number;
  system_prompt: string;
  summary_prompt?: string;
  parent_summary_prompt?: string;
  vlm_base_url?: string;
  vlm_model_name?: string;
  vlm_api_key?: string;
  vlm_temperature?: number;
  vlm_max_tokens?: number;
  vlm_timeout?: number;
  table_vision_prompt?: string;
  region_vision_prompt?: string;
}

export interface TableImageCandidate {
  image_path: string;
  image_url: string;
  page_number: number;
  caption?: string | null;
  similarity_score: number;
  is_recommended: boolean;
}

export interface TableImageCandidatesResponse {
  success: boolean;
  candidates: TableImageCandidate[];
}

export interface RefineTableVisionResponse {
  success: boolean;
  html: string;
  model: string;
  elapsed_seconds: number;
}

export interface RegionVisionExtractResponse {
  success: boolean;
  text: string;
  model: string;
  elapsed_seconds: number;
}

export interface LLMTestResponse {
  success: boolean;
  message: string;
  model: string;
  latency_ms?: number;
  error?: string;
}

export interface LLMRefineResponse {
  success: boolean;
  original_text: string;
  refined_text: string;
  elapsed_seconds: number;
  original_chars: number;
  refined_chars: number;
}

export interface LLMSummarizeResponse {
  success: boolean;
  original_text: string;
  summary_text: string;
  elapsed_seconds: number;
  original_chars: number;
  summary_chars: number;
  token_estimate?: number;
  target_sentences?: string;
  target_chars?: string;
  tier?: number;
  is_parent?: boolean;
}

// 6-1. RAG 질의응답 및 스트리밍 타입
export interface RAGStreamRequest {
  query: string;
  collection_name?: string;
  limit?: number;
  use_parent_context?: boolean;
  system_prompt?: string;
  temperature?: number;
  max_tokens?: number;
}

export interface RAGStreamStartPayload {
  event: 'start';
  collection_name: string;
  search_elapsed_seconds: number;
  retrieved_chunks: SearchResultItem[];
  used_context: string;
  model_name: string;
}

export interface RAGStreamDonePayload {
  event: 'done';
  llm_elapsed_seconds: number;
  total_elapsed_seconds: number;
}

export interface RAGStreamState {
  status: 'idle' | 'searching' | 'generating' | 'completed' | 'error';
  query: string;
  answer: string;
  retrieved_chunks: SearchResultItem[];
  used_context: string;
  model_name: string;
  collection_name: string;
  search_elapsed_seconds?: number;
  llm_elapsed_seconds?: number;
  total_elapsed_seconds?: number;
  error?: string;
}

// 7. 기본 파서 설정 관련 타입
export interface ParserConfig {
  backend: string;
  method: string;
  formula: boolean;
  strategy: string;
  all_pages: boolean;
  start_page: number;
  end_page: number;
  preserve_newlines?: boolean;
}

// 8. 작업공간 및 문서 백업/원복(복원) 관련 타입
export interface BackupStats {
  pdf_count: number;
  pdf_names: string[];
  edited_docs_count: number;
  total_chunks: number;
  has_configs: boolean;
  includes_vector_db?: boolean;
}

export interface BackupItem {
  version?: string;
  backup_id: string;
  filename: string;
  name: string;
  description?: string;
  backup_type: 'workspace' | 'document';
  target_doc?: string;
  created_at: string;
  timestamp: number;
  size_bytes: number;
  is_safety_backup?: boolean;
  includes_vector_db?: boolean;
  stats: BackupStats;
}

export interface BackupListResponse {
  success: boolean;
  backups: BackupItem[];
}

export interface CreateBackupRequest {
  name?: string;
  description?: string;
  backup_type?: 'workspace' | 'document';
  target_doc?: string;
  include_vector_db?: boolean;
}

export interface RestoreBackupResponse {
  success: boolean;
  result: {
    success: boolean;
    backup_id: string;
    restored_files_count: number;
    safety_backup_id?: string;
    manifest?: BackupItem;
    message: string;
  };
  message: string;
}

// 9. Child 청크 단위 Parent 재할당 매개변수
export interface ReparentChildChunkParams {
  chunkIds: string[];
  targetParentChunkId: string | null;
  createNewParent?: {
    sectionId: string;
    title: string;
    insertPosition?: ParentInsertPosition;
  };
}

// 10. Drag & Drop 계층 재배치 및 소속 이동 타입
export type DragItemType = 'section' | 'parent' | 'child';

export interface DragItemPayload {
  type: DragItemType;
  id: string; // sectionId, parentId, or chunkId
  parentId?: string; // Section's parent_section_id, or Parent's section_id, or Child's parent_chunk_id
  sectionId?: string; // 소속 섹션 ID
}

export type DropPosition = 'before' | 'inside' | 'after';

export interface DropTargetInfo {
  type: DragItemType;
  id: string;
  position: DropPosition;
}

