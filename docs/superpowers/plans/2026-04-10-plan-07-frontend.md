# Plan 07 — Next.js 14 Dashboard Frontend

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development

**Goal:** Build the complete Next.js 14 App Router dashboard with 5 pages (Overview, Topics, Brands, Channels, Trends), a dark editorial design system, Recharts visualizations, global filter state via Zustand, react-query data fetching, and a Docker build that serves the static export via nginx.

**Architecture:** Next.js 14 App Router in **Static Export mode** (`output: 'export'`) — build produces a folder of HTML/JS/CSS that nginx serves. TypeScript strict mode. Tailwind CSS with custom palette. All data fetched from the backend via a single typed `src/lib/api.ts` module wrapped in react-query hooks. Zustand holds the global filter state (tier, brand, topic, language). Charts built with Recharts, styled to match the dark editorial aesthetic.

**Tech Stack:** Next.js 14.2, React 18, TypeScript 5, Tailwind CSS 3.4, Recharts 2.13, @tanstack/react-query 5.59, Zustand 5.0, Google Fonts (Syne + DM Sans).

---

## Prerequisites

Plans 1-6 complete. Backend has 9 API endpoints serving real data. Branch `plan-07-frontend`.

**Simplified test strategy for frontend:** Rather than setting up vitest + React Testing Library + jsdom (which adds significant overhead), frontend correctness is verified by:
1. TypeScript strict mode catching type errors at compile time
2. `npm run build` succeeding (Next.js can statically render all 5 pages)
3. Manual smoke test in docker-compose (open each page, verify data loads)

## File Structure

```
frontend/
├── package.json
├── tsconfig.json
├── next.config.js              # output: 'export'
├── tailwind.config.ts
├── postcss.config.mjs
├── Dockerfile                  # multi-stage: node build → nginx serve
├── nginx.conf                  # SPA fallback
├── .dockerignore
├── .eslintrc.json
├── src/
│   ├── app/
│   │   ├── layout.tsx          # sidebar shell, fonts, react-query provider
│   │   ├── globals.css         # Tailwind + font imports + design tokens
│   │   ├── page.tsx            # Overview (index)
│   │   ├── topics/page.tsx
│   │   ├── brands/page.tsx
│   │   ├── channels/page.tsx
│   │   └── trends/page.tsx
│   ├── components/
│   │   ├── Sidebar.tsx
│   │   ├── FilterBar.tsx
│   │   ├── KpiCard.tsx
│   │   ├── MonthlyAreaChart.tsx
│   │   ├── TopicDonut.tsx
│   │   ├── BrandBarChart.tsx
│   │   ├── ChannelsTable.tsx
│   │   ├── ChannelDrawer.tsx
│   │   ├── TrendsLineChart.tsx
│   │   ├── LoadingState.tsx
│   │   └── EmptyState.tsx
│   ├── lib/
│   │   ├── api.ts              # typed fetchers
│   │   ├── format.ts           # compact number formatter
│   │   ├── store.ts            # Zustand filter state
│   │   └── queryClient.tsx     # QueryClient provider wrapper
│   └── types/
│       └── api.ts              # TypeScript types mirroring backend Pydantic models
```

---

## Task 1: Project scaffold

### Step 1: Create `frontend/package.json`

```json
{
  "name": "india-youtube-analytics-frontend",
  "version": "0.1.0",
  "private": true,
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start",
    "lint": "next lint",
    "typecheck": "tsc --noEmit"
  },
  "dependencies": {
    "next": "14.2.15",
    "react": "18.3.1",
    "react-dom": "18.3.1",
    "recharts": "2.13.0",
    "@tanstack/react-query": "5.59.16",
    "zustand": "5.0.1",
    "clsx": "2.1.1"
  },
  "devDependencies": {
    "@types/node": "20.16.11",
    "@types/react": "18.3.11",
    "@types/react-dom": "18.3.1",
    "typescript": "5.6.3",
    "tailwindcss": "3.4.14",
    "postcss": "8.4.47",
    "autoprefixer": "10.4.20",
    "eslint": "8.57.1",
    "eslint-config-next": "14.2.15"
  }
}
```

### Step 2: Create `frontend/tsconfig.json`

```json
{
  "compilerOptions": {
    "target": "ES2022",
    "lib": ["dom", "dom.iterable", "esnext"],
    "allowJs": false,
    "skipLibCheck": true,
    "strict": true,
    "noEmit": true,
    "esModuleInterop": true,
    "module": "esnext",
    "moduleResolution": "bundler",
    "resolveJsonModule": true,
    "isolatedModules": true,
    "jsx": "preserve",
    "incremental": true,
    "plugins": [{ "name": "next" }],
    "paths": {
      "@/*": ["./src/*"]
    }
  },
  "include": ["next-env.d.ts", "**/*.ts", "**/*.tsx", ".next/types/**/*.ts"],
  "exclude": ["node_modules", ".next", "out"]
}
```

### Step 3: Create `frontend/next.config.js`

```javascript
/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'export',
  images: {
    unoptimized: true,
  },
  trailingSlash: true,
  env: {
    NEXT_PUBLIC_API_BASE_URL: process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000',
  },
};

module.exports = nextConfig;
```

### Step 4: Create `frontend/tailwind.config.ts`

```typescript
import type { Config } from 'tailwindcss';

const config: Config = {
  content: [
    './src/app/**/*.{ts,tsx}',
    './src/components/**/*.{ts,tsx}',
  ],
  theme: {
    extend: {
      colors: {
        bg: {
          DEFAULT: '#0A0A0A',
          raised: '#141414',
          elevated: '#1C1C1C',
        },
        accent: {
          DEFAULT: '#FF6B35',
          secondary: '#4FC3F7',
        },
        text: {
          DEFAULT: '#F5F5F5',
          muted: '#A1A1A1',
          dim: '#6B6B6B',
        },
        border: {
          DEFAULT: '#2A2A2A',
        },
      },
      fontFamily: {
        display: ['Syne', 'sans-serif'],
        sans: ['"DM Sans"', 'system-ui', 'sans-serif'],
      },
      fontSize: {
        'kpi': ['3.5rem', { lineHeight: '1', fontWeight: '700' }],
      },
    },
  },
  plugins: [],
};

export default config;
```

### Step 5: Create `frontend/postcss.config.mjs`

```javascript
export default {
  plugins: {
    tailwindcss: {},
    autoprefixer: {},
  },
};
```

### Step 6: Create `frontend/.eslintrc.json`

```json
{
  "extends": "next/core-web-vitals"
}
```

### Step 7: Create `frontend/.dockerignore`

```
node_modules
.next
out
.git
Dockerfile
.dockerignore
README.md
```

### Step 8: Commit

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics
git add frontend/package.json frontend/tsconfig.json frontend/next.config.js frontend/tailwind.config.ts frontend/postcss.config.mjs frontend/.eslintrc.json frontend/.dockerignore
git commit -m "chore(frontend): scaffold Next.js 14 + TypeScript + Tailwind project"
```

---

## Task 2: API types + client + react-query setup

### Step 1: Create `frontend/src/types/api.ts`

These TypeScript types mirror the backend's Pydantic response models from Plan 6's `schemas.py`.

```typescript
// Types matching backend/src/schemas.py

export interface MonthlyViewsPoint {
  month: string; // ISO date
  views: number;
  viewers_est: number;
}

export interface TopicOut {
  topic_id: number;
  topic: string;
  total_views: number;
  share: number;
}

export interface BrandOut {
  brand_id: number;
  brand: string;
  total_views: number;
}

export interface LanguageOut {
  language_id: number;
  code: string;
  name: string;
}

export interface KpiOverview {
  total_views: number;
  unique_viewers_est: number;
  top_topic: string | null;
  top_brand: string | null;
  peak_month: string | null;
}

export interface TrendingVideoOut {
  video_id: string;
  title: string;
  channel_title: string;
  category_id: string;
  views: number;
  rank: number;
}

export interface OverviewOut {
  kpis: KpiOverview;
  monthly: MonthlyViewsPoint[];
  topic_share: TopicOut[];
  top_brands: BrandOut[];
  trending_today: TrendingVideoOut[];
}

export interface TopicMonthlySeries {
  topic_id: number;
  topic: string;
  monthly: MonthlyViewsPoint[];
}

export interface TopicListOut {
  topics: TopicOut[];
  series: TopicMonthlySeries[];
}

export interface BrandMonthlySeries {
  brand_id: number;
  brand: string;
  monthly: MonthlyViewsPoint[];
}

export interface BrandCardOut {
  brand_id: number;
  brand: string;
  total_subscribers: number;
  total_views: number;
  channels_tracked: number;
}

export interface BrandListOut {
  brands: BrandOut[];
  series: BrandMonthlySeries[];
  cards: BrandCardOut[];
}

export interface ChannelOut {
  channel_id: string;
  name: string;
  tier: number;
  source: string;
  subscribers: number | null;
  total_views: number | null;
  video_count: number | null;
  brands: string[];
  topics: string[];
  languages: string[];
  last_collected_at: string | null;
}

export interface ChannelListOut {
  channels: ChannelOut[];
  total: number;
  offset: number;
  limit: number;
}

export interface RecentVideoOut {
  video_id: string;
  title: string;
  published_at: string;
  duration_seconds: number | null;
  latest_views: number | null;
  latest_likes: number | null;
  latest_comments: number | null;
}

export interface ChannelDetailOut {
  channel: ChannelOut;
  recent_videos: RecentVideoOut[];
}

export interface TrendingListOut {
  snapshot_date: string;
  videos: TrendingVideoOut[];
}

export interface TrendsKeywordPoint {
  week_start: string;
  interest: number;
}

export interface TrendsKeywordSeriesOut {
  keyword: string;
  points: TrendsKeywordPoint[];
}

export interface TrendsListOut {
  series: TrendsKeywordSeriesOut[];
}

export interface RunOut {
  run_id: number;
  started_at: string;
  finished_at: string | null;
  tier: number | null;
  status: string;
  step_results: Record<string, unknown>;
  quota_used: number | null;
  error: string | null;
}

export interface RunsListOut {
  runs: RunOut[];
}

export interface TagsOut {
  brands: BrandOut[];
  topics: TopicOut[];
  languages: { language_id: number; code: string; name: string }[];
}

export interface ChannelFilters {
  tier?: number;
  brand_id?: number;
  topic_id?: number;
  language_id?: number;
  search?: string;
  offset?: number;
  limit?: number;
}
```

### Step 2: Create `frontend/src/lib/api.ts`

```typescript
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
```

### Step 3: Create `frontend/src/lib/format.ts`

```typescript
export function formatCompact(n: number | null | undefined): string {
  if (n === null || n === undefined) return '—';
  const abs = Math.abs(n);
  if (abs >= 1e9) return `${(n / 1e9).toFixed(1)}B`;
  if (abs >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `${(n / 1e3).toFixed(1)}K`;
  return n.toLocaleString('en-IN');
}

export function formatMonth(iso: string): string {
  const date = new Date(iso);
  return date.toLocaleString('en-US', { month: 'short', year: 'numeric' });
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleDateString('en-IN');
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return '—';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  if (h > 0) return `${h}:${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  return `${m}:${s.toString().padStart(2, '0')}`;
}
```

### Step 4: Create `frontend/src/lib/store.ts`

```typescript
import { create } from 'zustand';

export interface FilterState {
  tier: number | undefined;
  brandId: number | undefined;
  topicId: number | undefined;
  languageId: number | undefined;
  search: string;

  setTier: (tier: number | undefined) => void;
  setBrandId: (id: number | undefined) => void;
  setTopicId: (id: number | undefined) => void;
  setLanguageId: (id: number | undefined) => void;
  setSearch: (s: string) => void;
  reset: () => void;
}

export const useFilterStore = create<FilterState>((set) => ({
  tier: undefined,
  brandId: undefined,
  topicId: undefined,
  languageId: undefined,
  search: '',

  setTier: (tier) => set({ tier }),
  setBrandId: (brandId) => set({ brandId }),
  setTopicId: (topicId) => set({ topicId }),
  setLanguageId: (languageId) => set({ languageId }),
  setSearch: (search) => set({ search }),
  reset: () =>
    set({
      tier: undefined,
      brandId: undefined,
      topicId: undefined,
      languageId: undefined,
      search: '',
    }),
}));
```

### Step 5: Create `frontend/src/lib/queryClient.tsx`

```typescript
'use client';

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';

export function QueryProvider({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 60 * 1000,
            refetchOnWindowFocus: false,
            retry: 1,
          },
        },
      })
  );

  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
```

### Step 6: Commit

```bash
git add frontend/src/types frontend/src/lib
git commit -m "feat(frontend): add typed API client, format utils, Zustand store, react-query provider"
```

---

## Task 3: Design system + layout + shared components

### Step 1: Create `frontend/src/app/globals.css`

```css
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Syne:wght@500;700;800&display=swap');
@tailwind base;
@tailwind components;
@tailwind utilities;

@layer base {
  html {
    background-color: #0A0A0A;
    color: #F5F5F5;
    font-family: 'DM Sans', system-ui, sans-serif;
  }

  body {
    min-height: 100vh;
    background-color: #0A0A0A;
  }

  h1, h2, h3, h4 {
    font-family: 'Syne', sans-serif;
    font-weight: 700;
    letter-spacing: -0.02em;
  }

  ::selection {
    background-color: #FF6B35;
    color: #0A0A0A;
  }
}

@layer components {
  .card {
    @apply bg-bg-raised border border-border rounded-lg p-6;
  }
  .card-elevated {
    @apply bg-bg-elevated border border-border rounded-lg p-6;
  }
}
```

### Step 2: Create `frontend/src/components/Sidebar.tsx`

```typescript
'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import clsx from 'clsx';

const NAV = [
  { href: '/', label: 'Overview', icon: '◉' },
  { href: '/topics', label: 'Topics', icon: '◊' },
  { href: '/brands', label: 'Brands', icon: '◆' },
  { href: '/channels', label: 'Channels', icon: '▤' },
  { href: '/trends', label: 'Trends', icon: '⟁' },
];

export function Sidebar() {
  const pathname = usePathname();

  return (
    <nav className="w-64 h-screen bg-bg-raised border-r border-border flex flex-col fixed left-0 top-0">
      <div className="p-6 border-b border-border">
        <h1 className="text-xl font-display leading-tight">
          India YouTube<br />
          <span className="text-accent">Analytics</span>
        </h1>
        <p className="text-xs text-text-muted mt-2">1,250 channels tracked</p>
      </div>

      <ul className="flex-1 py-4">
        {NAV.map((item) => {
          const active = pathname === item.href;
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                className={clsx(
                  'flex items-center gap-3 px-6 py-3 text-sm transition-colors',
                  active
                    ? 'text-accent border-l-2 border-accent bg-bg-elevated'
                    : 'text-text-muted hover:text-text hover:bg-bg-elevated'
                )}
              >
                <span className="text-lg">{item.icon}</span>
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>

      <div className="p-6 border-t border-border text-xs text-text-dim">
        v0.1.0
      </div>
    </nav>
  );
}
```

### Step 3: Create `frontend/src/components/KpiCard.tsx`

```typescript
export function KpiCard({
  label,
  value,
  sub,
}: {
  label: string;
  value: string;
  sub?: string;
}) {
  return (
    <div className="card flex flex-col gap-2">
      <div className="text-xs uppercase tracking-wider text-text-muted">{label}</div>
      <div className="text-kpi font-display text-text">{value}</div>
      {sub && <div className="text-sm text-text-muted">{sub}</div>}
    </div>
  );
}
```

### Step 4: Create `frontend/src/components/LoadingState.tsx`

```typescript
export function LoadingState({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="card flex items-center justify-center py-12">
      <div className="text-text-muted text-sm">{label}</div>
    </div>
  );
}
```

### Step 5: Create `frontend/src/components/EmptyState.tsx`

```typescript
export function EmptyState({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="card flex flex-col items-center justify-center py-16 text-center">
      <div className="text-4xl mb-4 text-text-dim">∅</div>
      <h3 className="text-lg font-display text-text mb-2">{title}</h3>
      <p className="text-sm text-text-muted max-w-md">{description}</p>
    </div>
  );
}
```

### Step 6: Create `frontend/src/app/layout.tsx`

```typescript
import './globals.css';
import type { Metadata } from 'next';
import { Sidebar } from '@/components/Sidebar';
import { QueryProvider } from '@/lib/queryClient';

export const metadata: Metadata = {
  title: 'India YouTube Analytics',
  description: 'Analytics dashboard tracking India\'s YouTube ecosystem',
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="font-sans antialiased">
        <QueryProvider>
          <div className="flex min-h-screen">
            <Sidebar />
            <main className="flex-1 ml-64 p-8">{children}</main>
          </div>
        </QueryProvider>
      </body>
    </html>
  );
}
```

### Step 7: Commit

```bash
git add frontend/src/app/globals.css frontend/src/app/layout.tsx frontend/src/components/Sidebar.tsx frontend/src/components/KpiCard.tsx frontend/src/components/LoadingState.tsx frontend/src/components/EmptyState.tsx
git commit -m "feat(frontend): add layout shell, sidebar, and shared components"
```

---

## Task 4: Overview page with chart components

### Step 1: Create `frontend/src/components/MonthlyAreaChart.tsx`

```typescript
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
```

### Step 2: Create `frontend/src/components/TopicDonut.tsx`

```typescript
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
```

### Step 3: Create `frontend/src/components/BrandBarChart.tsx`

```typescript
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
```

### Step 4: Create `frontend/src/app/page.tsx`

```typescript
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
          India's YouTube ecosystem at a glance.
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
```

### Step 5: Commit

```bash
git add frontend/src/components/MonthlyAreaChart.tsx frontend/src/components/TopicDonut.tsx frontend/src/components/BrandBarChart.tsx frontend/src/app/page.tsx
git commit -m "feat(frontend): add overview page with KPIs, charts, and trending list"
```

---

## Task 5: Topics, Brands, Channels, Trends pages

These four pages share a pattern: react-query fetch → loading/error → render. Build them as one commit.

### Step 1: Create `frontend/src/app/topics/page.tsx`

```typescript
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
```

### Step 2: Create `frontend/src/app/brands/page.tsx`

```typescript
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
          Leading networks, labels, and studios in India's YouTube market.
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
```

### Step 3: Create `frontend/src/app/channels/page.tsx`

```typescript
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
```

### Step 4: Create `frontend/src/app/trends/page.tsx`

```typescript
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

  // Pivot: each data point is a week_start, each keyword is a series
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
```

### Step 5: Commit

```bash
git add frontend/src/app/topics frontend/src/app/brands frontend/src/app/channels frontend/src/app/trends
git commit -m "feat(frontend): add topics, brands, channels, trends pages"
```

---

## Task 6: Dockerfile + nginx config

### Step 1: Create `frontend/nginx.conf`

```nginx
server {
    listen 3000;
    server_name _;

    root /usr/share/nginx/html;
    index index.html;

    # Gzip
    gzip on;
    gzip_types text/css application/javascript application/json;

    # SPA fallback — try file, then fall back to the requested path's index.html,
    # then the root index.html (Next.js static export uses trailingSlash=true)
    location / {
        try_files $uri $uri.html $uri/ /index.html;
    }

    # Cache static assets
    location /_next/static/ {
        expires 1y;
        add_header Cache-Control "public, immutable";
    }
}
```

### Step 2: Create `frontend/Dockerfile`

```dockerfile
FROM node:20-alpine AS builder

WORKDIR /app

# Install deps
COPY package*.json ./
RUN npm ci

# Build
COPY . .
ARG NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_BASE_URL=$NEXT_PUBLIC_API_BASE_URL
RUN npm run build

# Runtime stage
FROM nginx:alpine

COPY --from=builder /app/out /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 3000

# Use non-root nginx user
RUN touch /var/run/nginx.pid && \
    chown -R nginx:nginx /var/cache/nginx /var/run/nginx.pid /usr/share/nginx/html
USER nginx

CMD ["nginx", "-g", "daemon off;"]
```

### Step 3: Update `docker-compose.yml` to add frontend service

Modify the existing `docker-compose.yml` at the root. After the `backend:` service block, add:

```yaml
  frontend:
    build:
      context: ./frontend
      dockerfile: Dockerfile
      args:
        NEXT_PUBLIC_API_BASE_URL: http://localhost:8000
    ports:
      - "3000:3000"
    depends_on:
      - backend
    cap_drop: [ALL]
    cap_add:
      - CHOWN
      - SETGID
      - SETUID
      - NET_BIND_SERVICE
    security_opt:
      - no-new-privileges:true
```

### Step 4: Commit

```bash
git add frontend/Dockerfile frontend/nginx.conf docker-compose.yml
git commit -m "chore(frontend): add Dockerfile, nginx config, and docker-compose service"
```

---

## Task 7: Build verification + real smoke test

### Step 1: Local build check (optional, requires npm installed)

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics/frontend
npm install 2>&1 | tail -10
npm run typecheck
npm run build 2>&1 | tail -20
```

Expected: TypeScript clean, Next.js build produces `out/` folder with `index.html` and per-page HTML.

If `npm` isn't available locally, skip this step — the Docker build in step 2 will catch any errors.

### Step 2: Docker build + real smoke test

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics
docker compose up --build -d 2>&1 | tail -20
sleep 20

docker compose ps
docker compose logs frontend 2>&1 | tail -20
docker compose logs backend 2>&1 | tail -10

curl -s http://localhost:8000/health
curl -s -I http://localhost:3000 | head -5
curl -s http://localhost:3000 | head -30
```

Expected: frontend and backend both running, backend /health returns ok, frontend returns HTML with `<div id="__next">` or similar Next.js output.

### Step 3: Check backend tests still pass (we didn't change backend)

```bash
cd backend
source .venv/bin/activate
python -m pytest tests/ 2>&1 | tail -3
ruff check src tests
```

Expected: 148 passing, ruff clean.

### Step 4: Tear down

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics
docker compose down
```

### Step 5: No commit — verification only

---

## Plan 07 Complete

Full-stack deployment:
- Backend: 9 API endpoints, 148 tests, APScheduler running all jobs
- Frontend: Next.js 14 static export, 5 dashboard pages, dark editorial design
- Both services dockerized, docker-compose brings up the whole stack

Open `http://localhost:3000` in a browser — you should see the Overview page populated with real data from the backend.
