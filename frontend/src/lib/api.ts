import type {
  BrandListOut,
  ChannelDetailOut,
  ChannelFilters,
  ChannelListOut,
  OverviewOut,
  RunsListOut,
  TagsOut,
  TopicListOut,
  TrendingListOut,
  TrendsListOut,
} from '@/types/api';

const BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';

async function fetchJson<T>(path: string): Promise<T> {
  const resp = await fetch(`${BASE_URL}${path}`, {
    headers: { Accept: 'application/json' },
  });
  if (!resp.ok) {
    throw new Error(`API ${path} failed: ${resp.status}`);
  }
  return resp.json() as Promise<T>;
}

export async function fetchOverview(): Promise<OverviewOut> {
  return fetchJson('/api/overview');
}

export async function fetchTopics(): Promise<TopicListOut> {
  return fetchJson('/api/topics');
}

export async function fetchBrands(): Promise<BrandListOut> {
  return fetchJson('/api/brands');
}

export async function fetchChannels(
  filters: ChannelFilters = {}
): Promise<ChannelListOut> {
  const params = new URLSearchParams();
  if (filters.tier !== undefined) params.set('tier', String(filters.tier));
  if (filters.brand_id !== undefined) params.set('brand_id', String(filters.brand_id));
  if (filters.topic_id !== undefined) params.set('topic_id', String(filters.topic_id));
  if (filters.language_id !== undefined) params.set('language_id', String(filters.language_id));
  if (filters.search) params.set('search', filters.search);
  if (filters.offset !== undefined) params.set('offset', String(filters.offset));
  if (filters.limit !== undefined) params.set('limit', String(filters.limit));
  const query = params.toString();
  return fetchJson(`/api/channels${query ? `?${query}` : ''}`);
}

export async function fetchChannelDetail(
  channelId: string
): Promise<ChannelDetailOut> {
  return fetchJson(`/api/channel/${encodeURIComponent(channelId)}`);
}

export async function fetchTrending(snapshotDate?: string): Promise<TrendingListOut> {
  const q = snapshotDate ? `?snapshot_date=${snapshotDate}` : '';
  return fetchJson(`/api/trending${q}`);
}

export async function fetchTrends(keywords: string[] = []): Promise<TrendsListOut> {
  const params = new URLSearchParams();
  for (const kw of keywords) params.append('keyword', kw);
  const q = params.toString();
  return fetchJson(`/api/trends${q ? `?${q}` : ''}`);
}

export async function fetchTags(): Promise<TagsOut> {
  return fetchJson('/api/tags');
}

export async function fetchRuns(): Promise<RunsListOut> {
  return fetchJson('/api/runs');
}
