// Types matching backend/src/schemas.py

export interface MonthlyViewsPoint {
  month: string;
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
