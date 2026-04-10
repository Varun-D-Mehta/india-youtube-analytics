'use client';

import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { MonthlyViewsPoint } from '@/types/api';
import { formatCompact, formatMonth } from '@/lib/format';

export function MonthlyAreaChart({ data }: { data: MonthlyViewsPoint[] }) {
  const chartData = data.map((p) => ({
    month: formatMonth(p.month),
    views: p.views,
    viewers: p.viewers_est,
  }));

  return (
    <div className="card h-80">
      <h3 className="text-sm uppercase tracking-wider text-text-muted mb-4">
        Monthly Views (Last 12 Months)
      </h3>
      <ResponsiveContainer width="100%" height="85%">
        <AreaChart data={chartData}>
          <defs>
            <linearGradient id="viewsGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#FF6B35" stopOpacity={0.5} />
              <stop offset="100%" stopColor="#FF6B35" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke="#2A2A2A" strokeDasharray="3 3" />
          <XAxis dataKey="month" stroke="#A1A1A1" fontSize={12} />
          <YAxis
            stroke="#A1A1A1"
            fontSize={12}
            tickFormatter={(v) => formatCompact(v)}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: '#141414',
              border: '1px solid #2A2A2A',
              borderRadius: '8px',
            }}
            labelStyle={{ color: '#F5F5F5' }}
            formatter={(v: number) => formatCompact(v)}
          />
          <Area
            type="monotone"
            dataKey="views"
            stroke="#FF6B35"
            strokeWidth={2}
            fill="url(#viewsGradient)"
            name="Views"
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
