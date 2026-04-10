'use client';

import { useQuery } from '@tanstack/react-query';
import { fetchBrands } from '@/lib/api';
import { LoadingState } from '@/components/LoadingState';
import { EmptyState } from '@/components/EmptyState';
import { formatCompact } from '@/lib/format';

export default function BrandsPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['brands'],
    queryFn: fetchBrands,
  });

  if (isLoading) return <LoadingState label="Loading brands…" />;
  if (error) return <EmptyState title="Error loading brands" description={String((error as Error).message)} />;
  if (!data || data.brands.length === 0) {
    return (
      <EmptyState
        title="No brand data yet"
        description="Brands appear here once channels have been tagged by the LLM pipeline."
      />
    );
  }

  const maxViews = Math.max(...data.brands.map((b) => b.total_views), 1);

  return (
    <div className="space-y-8 max-w-7xl">
      <header>
        <h1 className="text-4xl font-display">Brands</h1>
        <p className="text-text-muted mt-2">
          Leading networks, labels, and studios in India&apos;s YouTube market.
        </p>
      </header>

      <div className="card">
        <h3 className="text-sm uppercase tracking-wider text-text-muted mb-4">
          Leaderboard
        </h3>
        <div className="space-y-3">
          {data.brands.map((b, i) => (
            <div key={b.brand_id} className="flex items-center gap-4">
              <div className="text-accent font-display text-xl w-10">
                {i + 1}
              </div>
              <div className="flex-1">
                <div className="flex justify-between mb-1">
                  <span className="font-medium">{b.brand}</span>
                  <span className="font-mono text-accent-secondary">
                    {formatCompact(b.total_views)}
                  </span>
                </div>
                <div className="h-2 bg-bg-elevated rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-accent to-accent-secondary rounded-full"
                    style={{ width: `${(b.total_views / maxViews) * 100}%` }}
                  />
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {data.cards.map((card) => (
          <div key={card.brand_id} className="card">
            <div className="text-xs uppercase tracking-wider text-text-muted">
              Brand
            </div>
            <div className="text-2xl font-display mt-1 mb-4">{card.brand}</div>
            <div className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <div className="text-text-muted">Subscribers</div>
                <div className="font-mono text-accent mt-1">
                  {formatCompact(card.total_subscribers)}
                </div>
              </div>
              <div>
                <div className="text-text-muted">Total Views</div>
                <div className="font-mono text-accent-secondary mt-1">
                  {formatCompact(card.total_views)}
                </div>
              </div>
              <div className="col-span-2">
                <div className="text-text-muted">Channels Tracked</div>
                <div className="font-mono mt-1">{card.channels_tracked}</div>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
