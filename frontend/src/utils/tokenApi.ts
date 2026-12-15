import { countTokensBatch } from '../api/client';
import { estimateKoreanTokens } from './idUtils';

const MAX_CACHE_SIZE = 500;
const tokenCache = new Map<string, number>();

function setCache(key: string, value: number): void {
  if (tokenCache.has(key)) {
    tokenCache.delete(key);
  } else if (tokenCache.size >= MAX_CACHE_SIZE) {
    const oldestKey = tokenCache.keys().next().value;
    if (oldestKey !== undefined) {
      tokenCache.delete(oldestKey);
    }
  }
  tokenCache.set(key, value);
}

export function getCachedTokenCount(text: string): number | undefined {
  if (!text || !text.trim()) return 0;
  return tokenCache.get(text);
}

/**
 * 백엔드 BGE-m3-ko 토크나이저 API를 호출해 정확한 토큰 수를 일괄 조회합니다.
 * 캐시 히트 항목은 재요청하지 않으며, 네트워크 오류 시 로컬 휴리스틱으로 폴백합니다.
 */
export async function fetchTokenCounts(
  texts: string[],
  signal?: AbortSignal
): Promise<number[]> {
  if (texts.length === 0) return [];

  const results: number[] = new Array(texts.length).fill(0);
  const uncachedIndices: number[] = [];
  const uncachedTexts: string[] = [];

  for (let i = 0; i < texts.length; i++) {
    const t = texts[i] || '';
    if (!t.trim()) {
      results[i] = 0;
      continue;
    }
    const cached = tokenCache.get(t);
    if (cached !== undefined) {
      results[i] = cached;
    } else {
      uncachedIndices.push(i);
      uncachedTexts.push(t);
    }
  }

  if (uncachedTexts.length === 0) {
    return results;
  }

  try {
    const res = await countTokensBatch(uncachedTexts, signal);
    for (let j = 0; j < uncachedIndices.length; j++) {
      const idx = uncachedIndices[j];
      const count = typeof res.tokens[j] === 'number' ? res.tokens[j] : estimateKoreanTokens(uncachedTexts[j]);
      results[idx] = count;
      setCache(uncachedTexts[j], count);
    }
    return results;
  } catch (err: any) {
    if (err?.name === 'AbortError') {
      throw err;
    }
    for (let j = 0; j < uncachedIndices.length; j++) {
      const idx = uncachedIndices[j];
      results[idx] = estimateKoreanTokens(uncachedTexts[j]);
    }
    return results;
  }
}
