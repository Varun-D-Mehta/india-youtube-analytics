'use client';

import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import type { TopicOut } from '@/types/api';
import { formatCompact } from '@/lib/format';

const COLORS = [
  '#FF6B35', '#4FC3F7', '#FFB74D', '#81C784',
  '#BA68C8', '#F06292', '#64B5F6', '#A1887F',
  '#FFD54F', '#4DB6AC', '#E57373',
];

export function TopicDonut({ topics }: { topics: TopicOut[] }) {
  const data = topics.slice(0, 11).map((t) => ({
    name: t.topic,
    value: t.total_views,
  }));

  return (
    <div className="card h-80">
      <h3 className="text-sm uppercase tracking-wider text-text-muted mb-4">
        Views by Topic
      </h3>
      <ResponsiveContainer width="100%" height="85%">
        <PieChart>
          <Pie
            data={data}
            cx="50%"
            cy="50%"
            innerRadius={50}
            outerRadius={90}
            paddingAngle={2}
            dataKey="value"
          >
            {data.map((_, i) => (
              <Cell key={i} fill={COLORS[i % COLORS.length]} />
            ))}
          </Pie>
          <Tooltip
            contentStyle={{
              backgroundColor: '#141414',
              border: '1px solid #2A2A2A',
              borderRadius: '8px',
            }}
            formatter={(v: number) => formatCompact(v)}
          />
          <Legend
            verticalAlign="bottom"
            wrapperStyle={{ color: '#A1A1A1', fontSize: '12px' }}
          />
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}
