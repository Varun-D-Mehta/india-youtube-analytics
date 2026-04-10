'use client';

import { useQuery } from '@tanstack/react-query';
import { fetchOverview } from '@/lib/api';
import { KpiCard } from '@/components/KpiCard';
import { MonthlyAreaChart } from '@/components/MonthlyAreaChart';
import { TopicDonut } from '@/components/TopicDonut';
import { BrandBarChart } from '@/components/BrandBarChart';
import { LoadingState } from '@/components/LoadingState';
import { EmptyState } from '@/components/EmptyState';
import { formatCompact, formatMonth } from '@/lib/format';

export default function OverviewPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['overview'],
    queryFn: fetchOverview,
  });

  if (isLoading) return <LoadingState label="Loading overview…" />;
  if (error) {
    return (
      <EmptyState
        title="Could not load overview"
        description={String((error as Error).message)}
      />
    );
  }
  if (!data) return null;

  return (
    <div className="space-y-8 max-w-7xl">
      <header>
        <h1 className="text-4xl font-display">Overview</h1>
        <p className="text-text-muted mt-2">
          India&apos;s YouTube ecosystem at a glance.
        </p>
      </header>

      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-4">
        <KpiCard
          label="Total Views"
          value={formatCompact(data.kpis.total_views)}
        />
        <KpiCard
          label="Unique Viewers (est.)"
          value={formatCompact(data.kpis.unique_viewers_est)}
          sub="70% of views"
        />
        <KpiCard
          label="Top Topic"
          value={data.kpis.top_topic || '—'}
        />
        <KpiCard
          label="Top Brand"
          value={data.kpis.top_brand || '—'}
        />
        <KpiCard
          label="Peak Month"
          value={data.kpis.peak_month ? formatMonth(data.kpis.peak_month) : '—'}
        />
      </div>

      <MonthlyAreaChart data={data.monthly} />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <TopicDonut topics={data.topic_share} />
        <BrandBarChart brands={data.top_brands} />
      </div>

      <div className="card">
        <h3 className="text-sm uppercase tracking-wider text-text-muted mb-4">
          Trending Today
        </h3>
        <div className="space-y-2">
          {data.trending_today.slice(0, 10).map((v) => (
            <div
              key={`${v.category_id}-${v.rank}`}
              className="flex items-center gap-4 py-2 border-b border-border last:border-0"
            >
              <div className="text-accent font-display text-lg w-8">
                {v.rank}
              </div>
              <div className="flex-1 min-w-0">
                <div className="text-sm truncate">{v.title}</div>
                <div className="text-xs text-text-muted">{v.channel_title}</div>
              </div>
              <div className="text-sm font-mono text-accent-secondary">
                {formatCompact(v.views)}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
