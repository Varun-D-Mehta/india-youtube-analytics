'use client';

import { useQuery } from '@tanstack/react-query';
import { fetchTopics } from '@/lib/api';
import { LoadingState } from '@/components/LoadingState';
import { EmptyState } from '@/components/EmptyState';
import { formatCompact } from '@/lib/format';

export default function TopicsPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['topics'],
    queryFn: fetchTopics,
  });

  if (isLoading) return <LoadingState label="Loading topics…" />;
  if (error) return <EmptyState title="Error loading topics" description={String((error as Error).message)} />;
  if (!data || data.topics.length === 0) {
    return (
      <EmptyState
        title="No topic data yet"
        description="Topics appear here once channels have been tagged by the LLM pipeline."
      />
    );
  }

  return (
    <div className="space-y-8 max-w-7xl">
      <header>
        <h1 className="text-4xl font-display">Topics</h1>
        <p className="text-text-muted mt-2">
          Monthly views broken down by content topic.
        </p>
      </header>

      <div className="card">
        <table className="w-full">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wider text-text-muted border-b border-border">
              <th className="pb-3">Topic</th>
              <th className="pb-3 text-right">Total Views</th>
              <th className="pb-3 text-right">Share</th>
            </tr>
          </thead>
          <tbody>
            {data.topics.map((t) => (
              <tr key={t.topic_id} className="border-b border-border last:border-0">
                <td className="py-3 font-medium">{t.topic}</td>
                <td className="py-3 text-right font-mono text-accent">
                  {formatCompact(t.total_views)}
                </td>
                <td className="py-3 text-right text-text-muted">
                  {(t.share * 100).toFixed(1)}%
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
