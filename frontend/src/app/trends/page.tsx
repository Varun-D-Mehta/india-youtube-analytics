'use client';

import { useQuery } from '@tanstack/react-query';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { fetchTrends } from '@/lib/api';
import { LoadingState } from '@/components/LoadingState';
import { EmptyState } from '@/components/EmptyState';
import { formatDate } from '@/lib/format';

const COLORS = ['#FF6B35', '#4FC3F7', '#FFB74D', '#81C784', '#BA68C8'];

export default function TrendsPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['trends'],
    queryFn: () => fetchTrends(),
  });

  if (isLoading) return <LoadingState label="Loading trends…" />;
  if (error) return <EmptyState title="Error loading trends" description={String((error as Error).message)} />;
  if (!data || data.series.length === 0) {
    return (
      <EmptyState
        title="No trend data yet"
        description="Google Trends signals appear here once the gtrends collector has run."
      />
    );
  }

  const allWeeks = Array.from(
    new Set(data.series.flatMap((s) => s.points.map((p) => p.week_start)))
  ).sort();
  const chartData = allWeeks.map((week) => {
    const row: Record<string, string | number> = { week: formatDate(week) };
    for (const series of data.series) {
      const point = series.points.find((p) => p.week_start === week);
      row[series.keyword] = point?.interest ?? 0;
    }
    return row;
  });

  return (
    <div className="space-y-8 max-w-7xl">
      <header>
        <h1 className="text-4xl font-display">Trends</h1>
        <p className="text-text-muted mt-2">
          Google Trends weekly interest for tracked keywords.
        </p>
      </header>

      <div className="card h-96">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={chartData}>
            <CartesianGrid stroke="#2A2A2A" strokeDasharray="3 3" />
            <XAxis dataKey="week" stroke="#A1A1A1" fontSize={11} />
            <YAxis stroke="#A1A1A1" fontSize={11} domain={[0, 100]} />
            <Tooltip
              contentStyle={{
                backgroundColor: '#141414',
                border: '1px solid #2A2A2A',
                borderRadius: '8px',
              }}
              labelStyle={{ color: '#F5F5F5' }}
            />
            <Legend wrapperStyle={{ color: '#A1A1A1', fontSize: '12px' }} />
            {data.series.map((s, i) => (
              <Line
                key={s.keyword}
                type="monotone"
                dataKey={s.keyword}
                stroke={COLORS[i % COLORS.length]}
                strokeWidth={2}
                dot={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
