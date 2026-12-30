import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Crop,
  ExternalLink,
  FileText,
  Hand,
  Link2,
  Loader2,
  RotateCcw,
  ScanText,
  Unlink2,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { extractRegionWithVision, getOriginalPdfUrl, getPdfPageImageUrl } from '../../api/client';

export interface PdfHighlightBbox {
  bbox: number[];
  label?: string;
}

export interface PdfViewerPaneProps {
  filename?: string;
  currentPage: number;
  totalPages?: number;
  onPageChange: (page: number) => void;
  isPageSynced: boolean;
  onTogglePageSync: () => void;
  activeChunkPageStart?: number;
  activeChunkPageEnd?: number;
  onClose?: () => void;
  highlightBboxes?: PdfHighlightBbox[];
  disableShortcuts?: boolean;
  className?: string;
  regionEtlMode?: boolean;
  onToggleRegionEtlMode?: () => void;
}

type ZoomOption = 'fit' | 75 | 100 | 125 | 150 | 200;

interface RegionBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

interface RegionResult {
  text: string;
  model: string;
  page: number;
}

const loadImageElement = (src: string): Promise<HTMLImageElement> =>
  new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('페이지 이미지를 불러오지 못했습니다.'));
    img.src = src;
  });

const NUMERIC_ZOOM_STEPS: readonly (75 | 100 | 125 | 150 | 200)[] = [
  75,
  100,
  125,
  150,
  200,
];

export const PdfViewerPane: React.FC<PdfViewerPaneProps> = ({
  filename,
  currentPage,
  totalPages,
  onPageChange,
  isPageSynced,
  onTogglePageSync,
  activeChunkPageStart,
  activeChunkPageEnd,
  onClose,
  highlightBboxes,
  disableShortcuts = false,
  className = '',
  regionEtlMode = false,
  onToggleRegionEtlMode,
}) => {
  const [zoom, setZoom] = useState<ZoomOption>('fit');
  const [draftPageInput, setDraftPageInput] = useState<string | null>(null);
  const [displayedUrl, setDisplayedUrl] = useState<string | null>(null);
  const [isLoadingImage, setIsLoadingImage] = useState<boolean>(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [retryNonce, setRetryNonce] = useState<number>(0);
  const [isHandMode, setIsHandMode] = useState<boolean>(true);
  const [isSpacePressed, setIsSpacePressed] = useState<boolean>(false);
  const [isDragging, setIsDragging] = useState<boolean>(false);

  // 구역 ETL(3번 키) 상태: PDF 위 드래그 선택 → VLM 텍스트 추출 → 클립보드 복사
  const [regionBox, setRegionBox] = useState<RegionBox | null>(null);
  const [isSelectingRegion, setIsSelectingRegion] = useState<boolean>(false);
  const [isExtractingRegion, setIsExtractingRegion] = useState<boolean>(false);
  const [regionResult, setRegionResult] = useState<RegionResult | null>(null);
  const [regionError, setRegionError] = useState<string | null>(null);
  const [regionCopyNotice, setRegionCopyNotice] = useState<string | null>(null);

  const isHandActive = isHandMode || isSpacePressed;

  const viewportRef = useRef<HTMLDivElement | null>(null);
  const pageContainerRef = useRef<HTMLDivElement | null>(null);
  const regionDragRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
  } | null>(null);
  const regionBoxRef = useRef<RegionBox | null>(null);
  const isPointerOverViewportRef = useRef<boolean>(false);
  const dragStateRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    startScrollLeft: number;
    startScrollTop: number;
  } | null>(null);
  const prevPageRef = useRef<number>(currentPage);
  const prevFilenameRef = useRef<string | undefined>(filename);

  const maxPage = totalPages && totalPages >= 1 ? totalPages : undefined;

  const safePage = useMemo(() => {
    const raw = Number.isFinite(currentPage) ? Math.max(1, Math.floor(currentPage)) : 1;
    return maxPage ? Math.min(raw, maxPage) : raw;
  }, [currentPage, maxPage]);

  const targetDpi = typeof zoom === 'number' && zoom >= 150 ? 220 : 150;

  const targetUrl = useMemo(() => {
    if (!filename) return null;
    const base = getPdfPageImageUrl({
      filename,
      page: safePage,
      dpi: targetDpi,
      fmt: 'webp',
    });
    return retryNonce > 0 ? `${base}&_r=${retryNonce}` : base;
  }, [filename, safePage, targetDpi, retryNonce]);

  useEffect(() => {
    if (prevFilenameRef.current !== filename) {
      prevFilenameRef.current = filename;
      setDraftPageInput(null);
      setDisplayedUrl(null);
      setLoadError(null);
      setRegionBox(null);
      setRegionResult(null);
      setRegionError(null);
      viewportRef.current?.scrollTo({ top: 0, left: 0 });
    }
  }, [filename]);

  // 페이지 이동 또는 구역 ETL 모드 종료 시 선택 상자 초기화
  useEffect(() => {
    regionBoxRef.current = regionBox;
  }, [regionBox]);

  useEffect(() => {
    regionDragRef.current = null;
    setIsSelectingRegion(false);
    setRegionBox(null);
    setRegionError(null);
  }, [safePage, filename, regionEtlMode]);

  useEffect(() => {
    if (!targetUrl) {
      setDisplayedUrl(null);
      setIsLoadingImage(false);
      setLoadError(null);
      return;
    }

    let cancelled = false;
    setIsLoadingImage(true);
    setLoadError(null);

    const img = new Image();

    const handleLoaded = () => {
      if (cancelled) return;
      setDisplayedUrl(targetUrl);
      setIsLoadingImage(false);
      setLoadError(null);
      if (prevPageRef.current !== safePage) {
        prevPageRef.current = safePage;
        viewportRef.current?.scrollTo({ top: 0 });
      }
    };

    const handleFailed = () => {
      if (cancelled) return;
      setIsLoadingImage(false);
      setLoadError(`${safePage}페이지 이미지를 불러오지 못했습니다.`);
    };

    img.onload = handleLoaded;
    img.onerror = handleFailed;
    img.src = targetUrl;

    if (img.complete && img.naturalWidth > 0) {
      handleLoaded();
    }

    return () => {
      cancelled = true;
      img.onload = null;
      img.onerror = null;
    };
  }, [targetUrl, safePage]);

  // 인접 페이지(p+1, p-1) 백그라운드 프리페치
  useEffect(() => {
    if (!filename || isLoadingImage || loadError) return;
    const candidates: number[] = [];
    if (!maxPage || safePage + 1 <= maxPage) {
      candidates.push(safePage + 1);
    }
    if (safePage - 1 >= 1) {
      candidates.push(safePage - 1);
    }

    for (const p of candidates) {
      const preImg = new Image();
      preImg.src = getPdfPageImageUrl({
        filename,
        page: p,
        dpi: targetDpi,
        fmt: 'webp',
      });
    }
  }, [filename, safePage, maxPage, targetDpi, isLoadingImage, loadError]);

  const handleZoomOut = useCallback(() => {
    setZoom((prev) => {
      if (prev === 'fit') return 75;
      const idx = NUMERIC_ZOOM_STEPS.indexOf(prev);
      return idx > 0 ? NUMERIC_ZOOM_STEPS[idx - 1] : prev;
    });
  }, []);

  const handleZoomIn = useCallback(() => {
    setZoom((prev) => {
      if (prev === 'fit') return 125;
      const idx = NUMERIC_ZOOM_STEPS.indexOf(prev);
      return idx !== -1 && idx < NUMERIC_ZOOM_STEPS.length - 1
        ? NUMERIC_ZOOM_STEPS[idx + 1]
        : prev;
    });
  }, []);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (!viewportRef.current || viewportRef.current.offsetParent === null) {
        return;
      }

      const target = e.target as HTMLElement | null;
      const tag = target?.tagName;
      if (
        tag === 'INPUT' ||
        tag === 'TEXTAREA' ||
        tag === 'SELECT' ||
        target?.isContentEditable
      ) {
        return;
      }

      if (filename && !disableShortcuts && !e.isComposing && !e.ctrlKey && !e.metaKey && !e.altKey) {
        if (e.key === 'Escape' && regionBoxRef.current) {
          e.preventDefault();
          regionDragRef.current = null;
          setIsSelectingRegion(false);
          setRegionBox(null);
          setRegionError(null);
          return;
        }
        if (e.key === '+' || e.key === '=' || e.code === 'Equal' || e.code === 'NumpadAdd') {
          e.preventDefault();
          handleZoomIn();
          return;
        }
        if (!e.shiftKey && (e.key === '-' || e.code === 'Minus' || e.code === 'NumpadSubtract')) {
          e.preventDefault();
          handleZoomOut();
          return;
        }
      }

      if ((e.code !== 'Space' && e.key !== ' ') || e.ctrlKey || e.metaKey || e.altKey) {
        return;
      }

      if (target?.closest('button, a, [role="button"]') && !isPointerOverViewportRef.current) {
        return;
      }

      e.preventDefault();
      if (!e.repeat) {
        setIsSpacePressed(true);
      }
    };

    const handleKeyUp = (e: KeyboardEvent) => {
      if (e.code === 'Space' || e.key === ' ') {
        setIsSpacePressed(false);
      }
    };

    const handleBlur = () => {
      setIsSpacePressed(false);
      dragStateRef.current = null;
      setIsDragging(false);
      regionDragRef.current = null;
      setIsSelectingRegion(false);
    };

    window.addEventListener('keydown', handleKeyDown);
    window.addEventListener('keyup', handleKeyUp);
    window.addEventListener('blur', handleBlur);

    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      window.removeEventListener('keyup', handleKeyUp);
      window.removeEventListener('blur', handleBlur);
    };
  }, [filename, disableShortcuts, handleZoomIn, handleZoomOut]);

  const getRegionPoint = (
    clientX: number,
    clientY: number,
    clampToPage: boolean
  ): { x: number; y: number } | null => {
    const el = pageContainerRef.current;
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    if (
      !clampToPage &&
      (clientX < rect.left || clientX > rect.right || clientY < rect.top || clientY > rect.bottom)
    ) {
      return null;
    }
    const x = ((clientX - rect.left) / rect.width) * 100;
    const y = ((clientY - rect.top) / rect.height) * 100;
    return {
      x: Math.min(100, Math.max(0, x)),
      y: Math.min(100, Math.max(0, y)),
    };
  };

  const makeRegionBox = (ax: number, ay: number, bx: number, by: number): RegionBox => ({
    x0: Math.min(ax, bx),
    y0: Math.min(ay, by),
    x1: Math.max(ax, bx),
    y1: Math.max(ay, by),
  });

  const endRegionSelection = (pointerId?: number): boolean => {
    const regionDrag = regionDragRef.current;
    if (!regionDrag) return false;
    if (pointerId !== undefined && regionDrag.pointerId !== pointerId) return false;

    regionDragRef.current = null;
    try {
      if (viewportRef.current?.hasPointerCapture(regionDrag.pointerId)) {
        viewportRef.current.releasePointerCapture(regionDrag.pointerId);
      }
    } catch {
      // Ignore if pointer capture was already released
    }
    setIsSelectingRegion(false);
    setRegionBox((prev) => {
      if (!prev) return null;
      const width = prev.x1 - prev.x0;
      const height = prev.y1 - prev.y0;
      return width < 1 || height < 0.5 ? null : prev;
    });
    return true;
  };

  const endPanDrag = (pointerId?: number) => {
    const currentDrag = dragStateRef.current;
    if (!currentDrag) return;
    if (pointerId !== undefined && currentDrag.pointerId !== pointerId) return;

    try {
      if (viewportRef.current?.hasPointerCapture(currentDrag.pointerId)) {
        viewportRef.current.releasePointerCapture(currentDrag.pointerId);
      }
    } catch {
      // Ignore if pointer capture was already released
    }

    dragStateRef.current = null;
    setIsDragging(false);
  };

  const handleViewportPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!displayedUrl || e.pointerType === 'touch') return;

    if ((e.target as HTMLElement | null)?.closest('button, a, input, select')) {
      return;
    }

    const viewport = viewportRef.current;
    if (!viewport) return;

    const rect = viewport.getBoundingClientRect();
    const onVerticalScrollbar =
      e.clientX >= rect.left + viewport.clientLeft + viewport.clientWidth;
    const onHorizontalScrollbar =
      e.clientY >= rect.top + viewport.clientTop + viewport.clientHeight;
    if (onVerticalScrollbar || onHorizontalScrollbar) return;

    // 구역 ETL 모드: 좌클릭 드래그로 추출 영역 선택 (Space를 누른 동안은 화면 이동)
    if (regionEtlMode && e.button === 0 && !isSpacePressed) {
      const point = getRegionPoint(e.clientX, e.clientY, false);
      if (point) {
        e.preventDefault();
        viewport.focus({ preventScroll: true });
        regionDragRef.current = {
          pointerId: e.pointerId,
          startX: point.x,
          startY: point.y,
        };
        setRegionBox({ x0: point.x, y0: point.y, x1: point.x, y1: point.y });
        setIsSelectingRegion(true);
        setRegionError(null);
        setRegionCopyNotice(null);
        try {
          viewport.setPointerCapture(e.pointerId);
        } catch {
          // Ignore if pointer capture is unsupported
        }
        return;
      }
    }

    const isAllowedButton =
      (e.button === 0 && isHandActive) || e.button === 1;
    if (!isAllowedButton) return;

    e.preventDefault();
    viewport.focus({ preventScroll: true });

    dragStateRef.current = {
      pointerId: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      startScrollLeft: viewport.scrollLeft,
      startScrollTop: viewport.scrollTop,
    };

    try {
      viewport.setPointerCapture(e.pointerId);
    } catch {
      // Ignore if pointer capture is unsupported
    }
    setIsDragging(true);
  };

  const handleViewportPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const regionDrag = regionDragRef.current;
    if (regionDrag) {
      if (regionDrag.pointerId !== e.pointerId) return;
      const point = getRegionPoint(e.clientX, e.clientY, true);
      if (!point) return;
      setRegionBox(makeRegionBox(regionDrag.startX, regionDrag.startY, point.x, point.y));
      return;
    }

    const currentDrag = dragStateRef.current;
    const viewport = viewportRef.current;
    if (!currentDrag || currentDrag.pointerId !== e.pointerId || !viewport) return;

    viewport.scrollLeft = currentDrag.startScrollLeft - (e.clientX - currentDrag.startX);
    viewport.scrollTop = currentDrag.startScrollTop - (e.clientY - currentDrag.startY);
  };

  const commitPageInput = () => {
    const raw = draftPageInput ?? String(safePage);
    const parsed = parseInt(raw, 10);
    setDraftPageInput(null);
    if (isNaN(parsed)) {
      return;
    }
    const clamped = maxPage
      ? Math.min(Math.max(1, parsed), maxPage)
      : Math.max(1, parsed);
    if (clamped !== safePage) {
      onPageChange(clamped);
    }
  };

  // 선택 구역을 300 DPI 원본 렌더 이미지에서 잘라 base64(JPEG)로 변환
  const cropRegionToBase64 = useCallback(
    async (box: RegionBox): Promise<string> => {
      if (!filename) {
        throw new Error('선택된 PDF 문서가 없습니다.');
      }

      let sourceImg: HTMLImageElement | null = null;
      try {
        sourceImg = await loadImageElement(
          getPdfPageImageUrl({ filename, page: safePage, dpi: 300, fmt: 'png' })
        );
      } catch {
        sourceImg = pageContainerRef.current?.querySelector('img') ?? null;
      }

      const natW = sourceImg?.naturalWidth || 0;
      const natH = sourceImg?.naturalHeight || 0;
      if (!sourceImg || !natW || !natH) {
        throw new Error('선택 구역을 잘라낼 페이지 이미지를 불러오지 못했습니다.');
      }

      const sx = Math.max(0, Math.floor((box.x0 / 100) * natW));
      const sy = Math.max(0, Math.floor((box.y0 / 100) * natH));
      const sw = Math.min(
        natW - sx,
        Math.max(1, Math.round(((box.x1 - box.x0) / 100) * natW))
      );
      const sh = Math.min(
        natH - sy,
        Math.max(1, Math.round(((box.y1 - box.y0) / 100) * natH))
      );
      if (sw < 2 || sh < 2) {
        throw new Error('선택 영역이 너무 작습니다. 조금 더 크게 드래그해 주세요.');
      }

      const canvas = document.createElement('canvas');
      // 작은 구역은 VLM 판독 품질을 위해 최대 4배까지 업스케일
      const upscale = Math.min(
        4,
        Math.max(1, 1000 / Math.max(sw, sh), 90 / Math.min(sw, sh))
      );
      canvas.width = Math.max(1, Math.round(sw * upscale));
      canvas.height = Math.max(1, Math.round(sh * upscale));
      const ctx = canvas.getContext('2d');
      if (!ctx) {
        throw new Error('선택 구역 이미지를 생성하지 못했습니다.');
      }
      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(sourceImg, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL('image/jpeg', 0.92);
    },
    [filename, safePage]
  );

  const handleRunRegionExtraction = useCallback(async () => {
    if (!regionBox || isExtractingRegion) return;
    setIsExtractingRegion(true);
    setRegionError(null);
    setRegionCopyNotice(null);
    try {
      const imageBase64 = await cropRegionToBase64(regionBox);
      const res = await extractRegionWithVision({ image_base64: imageBase64 });
      setRegionResult({ text: res.text || '', model: res.model, page: safePage });
    } catch (err: any) {
      setRegionResult(null);
      setRegionError(err?.message || '구역 텍스트 추출 중 오류가 발생했습니다.');
    } finally {
      setIsExtractingRegion(false);
    }
  }, [regionBox, isExtractingRegion, cropRegionToBase64, safePage]);

  const handleCopyRegionText = useCallback(async () => {
    const text = regionResult?.text ?? '';
    if (!text.trim()) {
      setRegionCopyNotice('복사할 텍스트가 없습니다.');
      window.setTimeout(() => setRegionCopyNotice(null), 2000);
      return;
    }

    let copied = false;
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        copied = true;
      }
    } catch {
      copied = false;
    }

    if (!copied) {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '-1000px';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try {
        copied = document.execCommand('copy');
      } catch {
        copied = false;
      }
      document.body.removeChild(ta);
    }

    setRegionCopyNotice(copied ? '클립보드에 복사되었습니다.' : '클립보드 복사에 실패했습니다.');
    window.setTimeout(() => setRegionCopyNotice(null), 2200);
  }, [regionResult?.text]);

  const canZoomOut = zoom === 'fit' || zoom > 75;
  const canZoomIn = zoom === 'fit' || zoom < 200;

  // 다중 페이지 청크 점프 칩 계산 (6개 초과 시 축약)
  const chunkPageChips = useMemo<Array<number | 'ellipsis'>>(() => {
    if (
      !activeChunkPageStart ||
      !activeChunkPageEnd ||
      activeChunkPageEnd <= activeChunkPageStart
    ) {
      return [];
    }
    const start = Math.max(1, activeChunkPageStart);
    const end = maxPage ? Math.min(activeChunkPageEnd, maxPage) : activeChunkPageEnd;
    if (end <= start) return [];

    const totalRange = end - start + 1;
    if (totalRange <= 6) {
      return Array.from({ length: totalRange }, (_, i) => start + i);
    }
    return [start, start + 1, start + 2, start + 3, start + 4, 'ellipsis', end];
  }, [activeChunkPageStart, activeChunkPageEnd, maxPage]);

  const isAwayFromActiveChunk = Boolean(
    activeChunkPageStart &&
      (safePage < activeChunkPageStart ||
        safePage > (activeChunkPageEnd || activeChunkPageStart))
  );

  const showContextBar = chunkPageChips.length > 0 || isAwayFromActiveChunk;

  const canGoPrev = safePage > 1;
  const canGoNext = maxPage ? safePage < maxPage : true;

  return (
    <section
      className={`flex flex-col bg-slate-100 dark:bg-slate-950 min-h-0 overflow-hidden ${className}`}
    >
      {/* 1행: 메인 툴바 */}
      <div className="px-2.5 py-2 border-b border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex items-center justify-between gap-2 flex-wrap shrink-0">
        {/* 좌측: 페이지 네비게이션 */}
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            disabled={!filename || !canGoPrev}
            onClick={() => onPageChange(Math.max(1, safePage - 1))}
            className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700 disabled:opacity-40 disabled:cursor-not-allowed transition cursor-pointer"
            title="이전 페이지"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </button>

          <div className="flex items-center gap-1 text-xs font-mono">
            <input
              type="number"
              min={1}
              max={maxPage}
              disabled={!filename}
              value={draftPageInput ?? String(safePage)}
              onChange={(e) => setDraftPageInput(e.target.value)}
              onBlur={commitPageInput}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  commitPageInput();
                  (e.currentTarget as HTMLInputElement).blur();
                }
              }}
              aria-label="PDF 페이지 번호"
              className="w-12 text-center text-xs font-mono font-semibold bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-700 rounded-lg py-1 text-slate-800 dark:text-slate-100 focus:outline-hidden focus:ring-1 focus:ring-indigo-500 disabled:opacity-50"
            />
            <span className="text-slate-500 dark:text-slate-400 select-none">
              / {maxPage ?? '?'}
            </span>
          </div>

          <button
            type="button"
            disabled={!filename || !canGoNext}
            onClick={() => onPageChange(safePage + 1)}
            className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700 disabled:opacity-40 disabled:cursor-not-allowed transition cursor-pointer"
            title="다음 페이지"
          >
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* 우측: 줌, 청크 연동, 새 탭 원본, 닫기 */}
        <div className="flex items-center gap-1.5 flex-wrap">
          {/* 줌 컨트롤 */}
          <div className="flex items-center gap-0.5 bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-700 rounded-lg p-0.5">
            <button
              type="button"
              disabled={!filename || !canZoomOut}
              onClick={handleZoomOut}
              className="p-1 rounded text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800 disabled:opacity-40 disabled:cursor-not-allowed transition cursor-pointer"
              title="축소 (-)"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <select
              value={String(zoom)}
              disabled={!filename}
              onChange={(e) => {
                const val = e.target.value;
                setZoom(val === 'fit' ? 'fit' : (Number(val) as 75 | 100 | 125 | 150 | 200));
              }}
              aria-label="PDF 확대 배율"
              className="text-[11px] font-semibold bg-transparent text-slate-700 dark:text-slate-200 px-1 py-0.5 focus:outline-hidden cursor-pointer disabled:opacity-50"
            >
              <option value="fit" className="bg-white dark:bg-slate-900">폭 맞춤</option>
              <option value="75" className="bg-white dark:bg-slate-900">75%</option>
              <option value="100" className="bg-white dark:bg-slate-900">100%</option>
              <option value="125" className="bg-white dark:bg-slate-900">125%</option>
              <option value="150" className="bg-white dark:bg-slate-900">150%</option>
              <option value="200" className="bg-white dark:bg-slate-900">200%</option>
            </select>
            <button
              type="button"
              disabled={!filename || !canZoomIn}
              onClick={handleZoomIn}
              className="p-1 rounded text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800 disabled:opacity-40 disabled:cursor-not-allowed transition cursor-pointer"
              title="확대 (+)"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
          </div>

          {targetDpi === 220 && (
            <span
              className="text-[10px] font-mono font-bold px-1.5 py-0.5 rounded bg-indigo-50 dark:bg-indigo-950/70 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800"
              title="고해상도 220 DPI 렌더링 활성"
            >
              HD
            </span>
          )}

          {/* 손 도구(화면 드래그 이동) 토글 */}
          <button
            type="button"
            disabled={!filename}
            onClick={() => setIsHandMode((v) => !v)}
            aria-pressed={isHandActive}
            className={`px-2 py-1 rounded-lg border text-[11px] font-semibold flex items-center gap-1 transition cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
              isHandActive
                ? 'bg-indigo-50 dark:bg-indigo-950/70 text-indigo-700 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800'
                : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700'
            }`}
            title={
              isHandActive
                ? '손 도구 활성: PDF 화면을 클릭해 드래그 이동 (Space 누른 상태 또는 휠 클릭 드래그로도 사용 가능)'
                : '손 도구 꺼짐 (클릭하여 켜기, 또는 Space를 누른 채 드래그 / 휠 클릭 드래그)'
            }
          >
            <Hand className="w-3.5 h-3.5 shrink-0" />
            <span className="hidden sm:inline">손 도구</span>
          </button>

          {/* 구역 ETL(3) 모드 토글: PDF 영역 드래그 → VLM 텍스트 추출 */}
          {onToggleRegionEtlMode && (
            <button
              type="button"
              disabled={!filename}
              onClick={onToggleRegionEtlMode}
              aria-pressed={regionEtlMode}
              className={`px-2 py-1 rounded-lg border text-[11px] font-semibold flex items-center gap-1 transition cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
                regionEtlMode
                  ? 'bg-amber-50 dark:bg-amber-950/70 text-amber-700 dark:text-amber-300 border-amber-300 dark:border-amber-700'
                  : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700'
              }`}
              title={
                regionEtlMode
                  ? '구역 ETL 모드 켜짐: PDF에서 영역을 드래그해 VLM으로 텍스트 추출 (3키로 종료)'
                  : '구역 ETL 모드: PDF에서 영역을 드래그해 VLM으로 텍스트 추출 후 클립보드 복사 (3)'
              }
            >
              <Crop className="w-3.5 h-3.5 shrink-0" />
              <span className="hidden sm:inline">구역 ETL</span>
            </button>
          )}

          {/* 청크 자동 연동 토글 */}
          <button
            type="button"
            onClick={onTogglePageSync}
            className={`px-2 py-1 rounded-lg border text-[11px] font-semibold flex items-center gap-1 transition cursor-pointer ${
              isPageSynced
                ? 'bg-indigo-50 dark:bg-indigo-950/70 text-indigo-700 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800'
                : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700'
            }`}
            title={
              isPageSynced
                ? '청크 선택 시 해당 페이지로 자동 이동 (클릭하여 해제)'
                : '자동 페이지 연동 꺼짐 (클릭하여 다시 연동)'
            }
          >
            {isPageSynced ? (
              <Link2 className="w-3.5 h-3.5 shrink-0" />
            ) : (
              <Unlink2 className="w-3.5 h-3.5 shrink-0" />
            )}
            <span className="hidden sm:inline">{isPageSynced ? '연동' : '자유'}</span>
          </button>

          {/* 새 탭에서 원본 PDF 열기 */}
          {filename ? (
            <a
              href={getOriginalPdfUrl(filename, safePage)}
              target="_blank"
              rel="noopener noreferrer"
              className="px-2 py-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-[11px] font-semibold text-slate-700 dark:text-slate-200 flex items-center gap-1 transition"
              title="새 브라우저 탭에서 원본 PDF 열기 (텍스트 복사 및 Ctrl+F 검색)"
            >
              <ExternalLink className="w-3.5 h-3.5 shrink-0" />
              <span className="hidden md:inline">새 탭</span>
            </a>
          ) : (
            <span
              className="px-2 py-1 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900 text-[11px] font-semibold text-slate-400 flex items-center gap-1 opacity-50 cursor-not-allowed"
              title="선택된 PDF 문서가 없습니다"
            >
              <ExternalLink className="w-3.5 h-3.5 shrink-0" />
              <span className="hidden md:inline">새 탭</span>
            </span>
          )}

          {/* 닫기 버튼 */}
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-rose-50 dark:hover:bg-rose-950/60 text-slate-500 hover:text-rose-600 dark:text-slate-400 dark:hover:text-rose-400 transition cursor-pointer"
              title="원본 PDF 뷰어 닫기 (Alt+P)"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* 구역 ETL 모드 안내 바 */}
      {regionEtlMode && (
        <div className="px-2.5 py-1.5 border-b border-amber-200 dark:border-amber-900 bg-amber-50/90 dark:bg-amber-950/40 flex items-center gap-1.5 shrink-0">
          <Crop className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400 shrink-0" />
          <span className="text-[11px] font-semibold text-amber-800 dark:text-amber-300">
            구역 ETL: 텍스트를 추출할 영역을 마우스로 드래그하세요.
          </span>
          <span className="text-[10px] text-amber-600/80 dark:text-amber-400/80 hidden sm:inline">
            Space 누른 채 드래그 = 화면 이동 · 3 = 종료
          </span>
        </div>
      )}

      {/* 선택 영역 액션 바 */}
      {regionBox && displayedUrl && !isSelectingRegion && (
        <div className="px-2.5 py-1.5 border-b border-amber-200 dark:border-amber-900 bg-white dark:bg-slate-900 flex items-center justify-between gap-2 flex-wrap shrink-0">
          <span className="text-[11px] font-semibold text-amber-700 dark:text-amber-300 font-mono">
            선택 영역 p.{safePage} · 가로 {Math.round(regionBox.x1 - regionBox.x0)}% × 세로{' '}
            {Math.round(regionBox.y1 - regionBox.y0)}%
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={handleRunRegionExtraction}
              disabled={isExtractingRegion}
              className="px-2 py-1 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-[11px] font-bold flex items-center gap-1 transition cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
              title="선택한 영역을 설정된 Vision LLM으로 판독하여 텍스트를 추출합니다"
            >
              {isExtractingRegion ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <ScanText className="w-3.5 h-3.5" />
              )}
              <span>{isExtractingRegion ? '추출 중...' : 'VLM으로 텍스트 추출'}</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setRegionBox(null);
                setRegionError(null);
              }}
              className="px-2 py-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 text-[11px] font-semibold hover:bg-slate-100 dark:hover:bg-slate-700 transition cursor-pointer"
            >
              선택 취소
            </button>
          </div>
        </div>
      )}

      {/* 구역 ETL 추출 결과 패널 */}
      {(regionResult || regionError || isExtractingRegion) && (
        <div className="px-2.5 py-2 border-b border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 space-y-1.5 shrink-0">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-bold text-slate-700 dark:text-slate-200 flex items-center gap-1.5 min-w-0">
              <ScanText className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400 shrink-0" />
              <span className="truncate">구역 ETL 결과</span>
              {regionResult && (
                <span className="font-mono text-[10px] font-normal text-slate-500 dark:text-slate-400 truncate">
                  p.{regionResult.page} · {regionResult.model}
                </span>
              )}
            </span>
            <div className="flex items-center gap-1 shrink-0">
              {regionResult && (
                <button
                  type="button"
                  onClick={handleCopyRegionText}
                  className={`px-2 py-1 rounded-lg text-[11px] font-bold flex items-center gap-1 transition cursor-pointer ${
                    regionCopyNotice === '클립보드에 복사되었습니다.'
                      ? 'bg-emerald-600 text-white'
                      : 'bg-slate-800 hover:bg-slate-900 dark:bg-slate-700 dark:hover:bg-slate-600 text-white'
                  }`}
                  title="추출된 텍스트를 클립보드에 복사합니다"
                >
                  {regionCopyNotice === '클립보드에 복사되었습니다.' ? (
                    <Check className="w-3.5 h-3.5" />
                  ) : (
                    <Copy className="w-3.5 h-3.5" />
                  )}
                  <span>{regionCopyNotice || '복사'}</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  setRegionResult(null);
                  setRegionError(null);
                }}
                className="p-1 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition cursor-pointer"
                title="결과 패널 닫기"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {isExtractingRegion ? (
            <div className="flex items-center gap-2 px-1 py-2 text-[11px] text-slate-500 dark:text-slate-400">
              <Loader2 className="w-4 h-4 animate-spin text-amber-500" />
              <span>선택 구역을 Vision LLM으로 판독하고 있습니다...</span>
            </div>
          ) : regionError ? (
            <div className="px-2.5 py-2 rounded-lg bg-rose-50 dark:bg-rose-950/60 border border-rose-200 dark:border-rose-800 text-rose-700 dark:text-rose-300 text-[11px] flex items-start gap-1.5">
              <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              <span>{regionError}</span>
            </div>
          ) : (
            <textarea
              rows={5}
              value={regionResult?.text || ''}
              onChange={(e) =>
                setRegionResult((prev) => (prev ? { ...prev, text: e.target.value } : prev))
              }
              className="w-full font-mono text-xs p-2.5 bg-slate-50 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-700 rounded-lg text-slate-800 dark:text-slate-100 focus:outline-hidden focus:ring-1 focus:ring-amber-500 resize-y leading-relaxed"
              placeholder="추출된 텍스트가 없습니다. 영역을 다시 선택해 보세요."
              spellCheck={false}
            />
          )}
        </div>
      )}

      {/* 2행: 다중 페이지 청크 점프 칩 & 수동 이탈 복귀 바 */}
      {showContextBar && (
        <div className="px-2.5 py-1.5 border-b border-slate-200 dark:border-slate-800 bg-slate-50/90 dark:bg-slate-900/80 flex items-center justify-between gap-2 flex-wrap shrink-0">
          <div className="flex items-center gap-1 flex-wrap">
            {chunkPageChips.length > 0 && (
              <>
                <span className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 mr-0.5">
                  청크 범위:
                </span>
                {chunkPageChips.map((item, idx) =>
                  typeof item !== 'number' ? (
                    <span
                      key={`ellipsis-${idx}`}
                      className="text-[11px] text-slate-400 px-1 select-none"
                    >
                      …
                    </span>
                  ) : (
                    <button
                      key={item}
                      type="button"
                      onClick={() => onPageChange(item)}
                      className={`text-[10px] font-mono font-semibold px-1.5 py-0.5 rounded border transition cursor-pointer ${
                        item === safePage
                          ? 'bg-indigo-600 text-white border-indigo-600 shadow-2xs'
                          : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:border-indigo-400 hover:text-indigo-600 dark:hover:text-indigo-300'
                      }`}
                    >
                      p.{item}
                    </button>
                  )
                )}
              </>
            )}
          </div>

          {isAwayFromActiveChunk && activeChunkPageStart && (
            <button
              type="button"
              onClick={() => onPageChange(activeChunkPageStart)}
              className="ml-auto text-[10px] font-semibold px-2 py-0.5 rounded-md bg-amber-50 dark:bg-amber-950/70 text-amber-800 dark:text-amber-300 border border-amber-300 dark:border-amber-800 hover:bg-amber-100 dark:hover:bg-amber-900/70 transition cursor-pointer"
              title="현재 편집 중인 청크 시작 페이지로 복귀"
            >
              현재 청크(p.{activeChunkPageStart})로
            </button>
          )}
        </div>
      )}

      {/* 뷰포트: 스크롤 가능한 페이지 캔버스 */}
      <div
        ref={viewportRef}
        tabIndex={-1}
        onPointerEnter={() => {
          isPointerOverViewportRef.current = true;
        }}
        onPointerLeave={() => {
          isPointerOverViewportRef.current = false;
        }}
        onPointerDown={handleViewportPointerDown}
        onPointerMove={handleViewportPointerMove}
        onPointerUp={(e) => {
          if (!endRegionSelection(e.pointerId)) {
            endPanDrag(e.pointerId);
          }
        }}
        onPointerCancel={(e) => {
          if (!endRegionSelection(e.pointerId)) {
            endPanDrag(e.pointerId);
          }
        }}
        onLostPointerCapture={(e) => {
          if (!endRegionSelection(e.pointerId)) {
            endPanDrag(e.pointerId);
          }
        }}
        onMouseDown={(e) => {
          if (e.button === 1 && displayedUrl) {
            e.preventDefault();
          }
        }}
        className={`flex-1 overflow-auto bg-slate-200/70 dark:bg-slate-950 p-3 sm:p-4 relative outline-none ${
          displayedUrl
            ? regionEtlMode
              ? isSelectingRegion
                ? 'cursor-crosshair select-none'
                : 'cursor-crosshair'
              : isDragging
                ? 'cursor-grabbing select-none'
                : isHandActive
                  ? 'cursor-grab'
                  : ''
            : ''
        }`}
      >
        {!filename ? (
          <div className="h-full flex flex-col items-center justify-center text-center p-6 text-slate-500 dark:text-slate-400">
            <FileText className="w-10 h-10 text-slate-300 dark:text-slate-700 mb-2" />
            <p className="text-xs font-semibold">표시할 원본 PDF 문서가 선택되지 않았습니다.</p>
          </div>
        ) : loadError && !displayedUrl ? (
          <div className="h-full flex flex-col items-center justify-center text-center p-6">
            <div className="max-w-xs bg-white dark:bg-slate-900 border border-rose-200 dark:border-rose-900 rounded-xl p-4 shadow-xs space-y-2.5">
              <AlertCircle className="w-7 h-7 text-rose-500 mx-auto" />
              <p className="text-xs font-semibold text-slate-800 dark:text-slate-200">
                {loadError}
              </p>
              <button
                type="button"
                onClick={() => setRetryNonce((n) => n + 1)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold transition cursor-pointer"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                <span>다시 시도</span>
              </button>
            </div>
          </div>
        ) : (
          <div className="min-h-full">
            {loadError && displayedUrl && (
              <div className="mb-2 px-3 py-1.5 rounded-lg bg-rose-50 dark:bg-rose-950/70 border border-rose-200 dark:border-rose-800 text-rose-700 dark:text-rose-300 text-xs flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 truncate">
                  <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                  <span className="truncate">{loadError}</span>
                </span>
                <button
                  type="button"
                  onClick={() => setRetryNonce((n) => n + 1)}
                  className="px-2 py-0.5 rounded bg-rose-600 hover:bg-rose-700 text-white text-[11px] font-semibold flex items-center gap-1 shrink-0 cursor-pointer"
                >
                  <RotateCcw className="w-3 h-3" />
                  <span>다시 시도</span>
                </button>
              </div>
            )}

            {/* CSS 블록 mx-auto 구조 유지 (확대 시 좌측 잘림 없이 가로 스크롤 가능) */}
            <div
              ref={pageContainerRef}
              className="relative mx-auto bg-white shadow-md rounded-md overflow-hidden border border-slate-300/80 dark:border-slate-700"
              style={zoom === 'fit' ? { width: '100%' } : { width: `${zoom}%` }}
            >
              {displayedUrl ? (
                <img
                  src={displayedUrl}
                  alt={`${filename} - ${safePage}페이지`}
                  draggable={false}
                  className={`block w-full h-auto select-none transition-opacity duration-150 ${
                    isLoadingImage ? 'opacity-60' : 'opacity-100'
                  }`}
                />
              ) : (
                <div className="w-full aspect-[1/1.414] flex flex-col items-center justify-center gap-2 text-slate-400 dark:text-slate-500 bg-white dark:bg-slate-900">
                  <Loader2 className="w-6 h-6 animate-spin text-indigo-500" />
                  <span className="text-xs font-medium">
                    {safePage}페이지 렌더링 중...
                  </span>
                </div>
              )}

              {/* 향후 bbox 하이라이트 오버레이 확장 포인트 (0~1000 정규화 좌표) */}
              {highlightBboxes && highlightBboxes.length > 0 && displayedUrl && (
                <div className="absolute inset-0 pointer-events-none">
                  {highlightBboxes.map((item, idx) => {
                    if (!Array.isArray(item.bbox) || item.bbox.length < 4) return null;
                    const [x0, y0, x1, y1] = item.bbox;
                    const left = Math.max(0, Math.min(100, x0 / 10));
                    const top = Math.max(0, Math.min(100, y0 / 10));
                    const width = Math.max(0, Math.min(100 - left, (x1 - x0) / 10));
                    const height = Math.max(0, Math.min(100 - top, (y1 - y0) / 10));
                    return (
                      <div
                        key={idx}
                        className="absolute border-2 border-indigo-500 bg-indigo-500/15 rounded-xs"
                        style={{
                          left: `${left}%`,
                          top: `${top}%`,
                          width: `${width}%`,
                          height: `${height}%`,
                        }}
                      >
                        {item.label && (
                          <span className="absolute -top-5 left-0 px-1.5 py-0.2 rounded bg-indigo-600 text-white text-[10px] font-semibold whitespace-nowrap shadow-xs">
                            {item.label}
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {/* 구역 ETL 드래그 선택 오버레이 */}
              {regionBox && displayedUrl && (
                <div className="absolute inset-0 pointer-events-none">
                  <div
                    className={`absolute border-2 ${
                      isSelectingRegion
                        ? 'border-amber-400 bg-amber-300/15'
                        : 'border-amber-500 bg-amber-400/20'
                    }`}
                    style={{
                      left: `${regionBox.x0}%`,
                      top: `${regionBox.y0}%`,
                      width: `${Math.max(0, regionBox.x1 - regionBox.x0)}%`,
                      height: `${Math.max(0, regionBox.y1 - regionBox.y0)}%`,
                      boxShadow: '0 0 0 9999px rgba(15, 23, 42, 0.35)',
                    }}
                  >
                    {isSelectingRegion && (
                      <span className="absolute -top-6 left-0 px-1.5 py-0.5 rounded bg-amber-500 text-white text-[10px] font-bold whitespace-nowrap shadow-xs">
                        p.{safePage} 구역 선택 중
                      </span>
                    )}
                  </div>
                </div>
              )}

              {/* 전환 로딩 중 우상단 미니 스피너 */}
              {isLoadingImage && displayedUrl && (
                <div className="absolute top-2.5 right-2.5 px-2 py-1 rounded-full bg-slate-900/75 text-white text-[11px] font-medium flex items-center gap-1.5 shadow-md pointer-events-none">
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>{safePage}p</span>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </section>
  );
};
