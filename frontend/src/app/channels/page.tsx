'use client';

import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { fetchChannels, fetchTags } from '@/lib/api';
import { LoadingState } from '@/components/LoadingState';
import { EmptyState } from '@/components/EmptyState';
import { formatCompact, formatDate } from '@/lib/format';
import { useFilterStore } from '@/lib/store';

export default function ChannelsPage() {
  const [offset, setOffset] = useState(0);
  const tier = useFilterStore((s) => s.tier);
  const brandId = useFilterStore((s) => s.brandId);
  const topicId = useFilterStore((s) => s.topicId);
  const languageId = useFilterStore((s) => s.languageId);
  const search = useFilterStore((s) => s.search);
  const setTier = useFilterStore((s) => s.setTier);
  const setSearch = useFilterStore((s) => s.setSearch);
  const setBrandId = useFilterStore((s) => s.setBrandId);

  const limit = 50;
  const { data: tags } = useQuery({ queryKey: ['tags'], queryFn: fetchTags });
  const { data, isLoading, error } = useQuery({
    queryKey: ['channels', { tier, brandId, topicId, languageId, search, offset, limit }],
    queryFn: () =>
      fetchChannels({
        tier,
        brand_id: brandId,
        topic_id: topicId,
        language_id: languageId,
        search: search || undefined,
        offset,
        limit,
      }),
  });

  return (
    <div className="space-y-6 max-w-7xl">
      <header>
        <h1 className="text-4xl font-display">Channels</h1>
        <p className="text-text-muted mt-2">
          {data ? `${data.total.toLocaleString('en-IN')} channels tracked` : '…'}
        </p>
      </header>

      <div className="card-elevated flex flex-wrap gap-3 items-center">
        <input
          type="search"
          placeholder="Search channels…"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setOffset(0);
          }}
          className="bg-bg border border-border rounded-md px-3 py-2 text-sm flex-1 min-w-[200px] focus:outline-none focus:border-accent"
        />

        <select
          value={tier ?? ''}
          onChange={(e) => {
            setTier(e.target.value ? Number(e.target.value) : undefined);
            setOffset(0);
          }}
          className="bg-bg border border-border rounded-md px-3 py-2 text-sm focus:outline-none focus:border-accent"
        >
          <option value="">All tiers</option>
          <option value="1">Tier 1 (10M+)</option>
          <option value="2">Tier 2 (1M+)</option>
          <option value="3">Tier 3 (&lt;1M)</option>
        </select>

        {tags && (
          <select
            value={brandId ?? ''}
            onChange={(e) => {
              setBrandId(e.target.value ? Number(e.target.value) : undefined);
              setOffset(0);
            }}
            className="bg-bg border border-border rounded-md px-3 py-2 text-sm focus:outline-none focus:border-accent"
          >
            <option value="">All brands</option>
            {tags.brands.map((b) => (
              <option key={b.brand_id} value={b.brand_id}>
                {b.brand}
              </option>
            ))}
          </select>
        )}
      </div>

      {isLoading && <LoadingState label="Loading channels…" />}
      {error && (
        <EmptyState title="Error loading channels" description={String((error as Error).message)} />
      )}
      {data && data.channels.length === 0 && !isLoading && (
        <EmptyState title="No channels match" description="Try relaxing your filters." />
      )}

      {data && data.channels.length > 0 && (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wider text-text-muted border-b border-border">
                <th className="pb-3">Channel</th>
                <th className="pb-3 text-right">Subs</th>
                <th className="pb-3 text-right">Views</th>
                <th className="pb-3 text-right">Videos</th>
                <th className="pb-3">Tier</th>
                <th className="pb-3">Brands</th>
                <th className="pb-3">Topics</th>
                <th className="pb-3">Langs</th>
                <th className="pb-3">Last Seen</th>
              </tr>
            </thead>
            <tbody>
              {data.channels.map((c) => (
                <tr key={c.channel_id} className="border-b border-border last:border-0 hover:bg-bg-elevated">
                  <td className="py-3 font-medium">{c.name}</td>
                  <td className="py-3 text-right font-mono text-accent">{formatCompact(c.subscribers)}</td>
                  <td className="py-3 text-right font-mono text-accent-secondary">{formatCompact(c.total_views)}</td>
                  <td className="py-3 text-right font-mono text-text-muted">{formatCompact(c.video_count)}</td>
                  <td className="py-3">
                    <span className="px-2 py-0.5 rounded bg-bg-elevated text-xs">
                      T{c.tier}
                    </span>
                  </td>
                  <td className="py-3 text-xs text-text-muted">{c.brands.join(', ') || '—'}</td>
                  <td className="py-3 text-xs text-text-muted">{c.topics.join(', ') || '—'}</td>
                  <td className="py-3 text-xs text-text-muted">{c.languages.join(', ') || '—'}</td>
                  <td className="py-3 text-xs text-text-muted">{formatDate(c.last_collected_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {data && data.total > limit && (
        <div className="flex items-center gap-3">
          <button
            onClick={() => setOffset(Math.max(0, offset - limit))}
            disabled={offset === 0}
            className="px-4 py-2 rounded-md border border-border disabled:opacity-40 disabled:cursor-not-allowed hover:bg-bg-elevated"
          >
            ← Previous
          </button>
          <span className="text-sm text-text-muted">
            {offset + 1}–{Math.min(offset + limit, data.total)} of{' '}
            {data.total.toLocaleString('en-IN')}
          </span>
          <button
            onClick={() => setOffset(offset + limit)}
            disabled={offset + limit >= data.total}
            className="px-4 py-2 rounded-md border border-border disabled:opacity-40 disabled:cursor-not-allowed hover:bg-bg-elevated"
          >
            Next →
          </button>
        </div>
      )}
    </div>
  );
}
