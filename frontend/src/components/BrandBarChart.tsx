'use client';

import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { BrandOut } from '@/types/api';
import { formatCompact } from '@/lib/format';

export function BrandBarChart({ brands }: { brands: BrandOut[] }) {
  const data = brands.slice(0, 8).map((b) => ({
    name: b.brand,
    views: b.total_views,
  }));

  return (
    <div className="card h-80">
      <h3 className="text-sm uppercase tracking-wider text-text-muted mb-4">
        Top Brands
      </h3>
      <ResponsiveContainer width="100%" height="85%">
        <BarChart data={data} layout="vertical" margin={{ left: 60 }}>
          <CartesianGrid stroke="#2A2A2A" strokeDasharray="3 3" horizontal={false} />
          <XAxis
            type="number"
            stroke="#A1A1A1"
            fontSize={11}
            tickFormatter={(v) => formatCompact(v)}
          />
          <YAxis
            type="category"
            dataKey="name"
            stroke="#A1A1A1"
            fontSize={11}
            width={80}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: '#141414',
              border: '1px solid #2A2A2A',
              borderRadius: '8px',
            }}
            formatter={(v: number) => formatCompact(v)}
          />
          <Bar dataKey="views" fill="#4FC3F7" radius={[0, 4, 4, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
