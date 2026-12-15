import { useEffect, useState } from 'react';
import { estimateKoreanTokens } from '../utils/idUtils';
import { fetchTokenCounts, getCachedTokenCount } from '../utils/tokenApi';

function getSyncCounts(texts: string[]): { counts: number[]; allCached: boolean } {
  let allCached = true;
  const counts = texts.map((t) => {
    const cached = getCachedTokenCount(t);
    if (cached !== undefined) {
      return cached;
    }
    allCached = false;
    return estimateKoreanTokens(t);
  });
  return { counts, allCached };
}

/**
 * 텍스트 배열에 대해 백엔드 BGE-m3-ko 토크나이저로 정확한 토큰 수를 디바운스 조회합니다.
 * 캐시 미스 시 즉시 로컬 추정치를 반환해 깜빡임을 방지하고, API 응답 도착 시 정확한 값으로 갱신합니다.
 */
export function useTokenCounts(texts: string[], debounceMs = 150): number[] {
  const key = texts.join('\u0000');
  const [counts, setCounts] = useState<number[]>(() => getSyncCounts(texts).counts);

  useEffect(() => {
    const { counts: syncCounts, allCached } = getSyncCounts(texts);
    setCounts(syncCounts);

    if (allCached || texts.length === 0) {
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      fetchTokenCounts(texts, controller.signal)
        .then((exact) => {
          if (!controller.signal.aborted) {
            setCounts(exact);
          }
        })
        .catch(() => {
          // AbortError 또는 네트워크 오류 시 이미 설정된 폴백 값 유지
        });
    }, debounceMs);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, debounceMs]);

  return counts;
}

/**
 * 단일 텍스트에 대해 백엔드 BGE-m3-ko 토크나이저로 정확한 토큰 수를 디바운스 조회합니다.
 */
export function useTokenCount(text: string, debounceMs = 150): number {
  const [count] = useTokenCounts([text], debounceMs);
  return count ?? 0;
}
