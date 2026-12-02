/**
 * Typed models for the FastAPI backend (`/api`). They mirror the captured responses in
 * `src/mocks/*.json`. Label-like values (sentiment, confidence, agreement, stage keys) are
 * CODES that the UI localises; free text (claims, notes, comments) is shown as is.
 */

export type OutputLanguage = 'auto' | 'en' | 'hi' | 'hinglish';
export type ReportLanguage = Exclude<OutputLanguage, 'auto'>;

export const OUTPUT_LANGUAGES: readonly OutputLanguage[] = ['auto', 'en', 'hi', 'hinglish'];
export const REPORT_LANGUAGES: readonly ReportLanguage[] = ['en', 'hi', 'hinglish'];

export type Sentiment = 'positive' | 'negative' | 'mixed' | 'neutral' | 'insufficient';
/** Description evidence carries `claim` instead of an opinion. */
export type EvidenceSentiment = Sentiment | 'claim';
export type Confidence = 'high' | 'moderate' | 'limited';
export type Agreement = 'agree' | 'conflict' | 'partial' | 'reviewer_only' | 'community_only' | 'none';
export type EvidenceSource = 'transcript' | 'comment' | 'description';
export type StageState = 'done' | 'active' | 'pending' | 'failed';
export type JobState = 'queued' | 'running' | 'completed' | 'failed';
export type CommentSort = 'score' | 'likes' | 'recent';

/* ---------------------------------------------------------------- errors */

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown> | null;
  };
}

/* ---------------------------------------------------------------- meta */

export interface PublicConfig {
  mode: string;
  llm_provider: string;
  llm_configured: boolean;
  embedding_provider: string;
  youtube_configured: boolean;
  output_languages: OutputLanguage[];
  max_comments: number;
  max_url_length: number;
  max_question_length: number;
  samples_available: boolean;
}

export interface SampleVideo {
  video_id: string;
  title: string;
  channel: string;
  video_key: string;
  synthetic: boolean;
}

/* ---------------------------------------------------------------- jobs */

export interface AnalyzeRequest {
  url: string;
  language: OutputLanguage;
  refresh: boolean;
  product_hint?: string;
}

export interface StageInfo {
  key: string;
  label: string;
  state: StageState;
}

export interface JobError {
  code: string;
  message: string;
}

export interface JobStatus {
  job_id: string | null;
  video_id: string;
  job_type: string;
  status: JobState;
  stage: string | null;
  stage_label: string | null;
  progress: number;
  stages: StageInfo[];
  analysis_id: string | null;
  cached: boolean;
  error: JobError | null;
  warnings: string[];
}

/* ---------------------------------------------------------------- evidence */

export interface AspectSentiment {
  aspect: string;
  sentiment: EvidenceSentiment;
}

export interface EvidenceFlags {
  claimed_experience?: boolean;
  usage_days?: number | null;
  is_reply?: boolean;
  duplicate?: boolean;
  comment_type?: string;
  product_inferred?: boolean;
  auto_generated_captions?: boolean;
  description_fact?: boolean;
  kind?: string;
  sponsored_video?: boolean;
  has_affiliate_links?: boolean;
  [flag: string]: unknown;
}

export interface Evidence {
  key: string;
  source: EvidenceSource;
  text: string;
  translated_text: string | null;
  language: string | null;
  url: string | null;
  start_time: number | null;
  end_time: number | null;
  timestamp: string | null;
  like_count: number | null;
  reply_count: number | null;
  product_keys: string[];
  aspects: AspectSentiment[];
  cluster_key: string | null;
  flags: EvidenceFlags;
}

export interface EvidenceResponse {
  analysis_id: string;
  items: Evidence[];
}

/* ---------------------------------------------------------------- report */

export interface VideoInfo {
  id: string;
  title: string | null;
  channel: string | null;
  url: string | null;
  thumbnail_url: string | null;
  duration_seconds: number | null;
  published_at: string | null;
  view_count: number | null;
  like_count: number | null;
  comment_count: number | null;
  has_paid_product_placement: boolean | null;
}

export interface Product {
  key: string;
  name: string;
  brand: string | null;
  model: string | null;
  category: string | null;
  confidence: number;
  /** `detected`, or `user` when the name came from `product_hint`. */
  source: string;
}

export interface Claim {
  text: string;
  evidence_ids: string[];
  aspect: string | null;
  source_type?: string;
}

export interface CommunityCounts {
  positive: number;
  negative: number;
  neutral: number;
  mixed: number;
  independent: number;
  opinionated?: number;
  positive_share?: number;
  negative_share?: number;
  duplicates_excluded?: number;
}

export interface ReviewerCounts {
  mentions: number;
  positive: number;
  negative: number;
  neutral: number;
  mixed: number;
  net_score: number;
}

export interface AspectEvidenceKeys {
  positive?: string[];
  negative?: string[];
  neutral?: string[];
  mixed?: string[];
  reviewer?: string[];
  reviewer_positive?: string[];
  reviewer_negative?: string[];
  description?: string[];
}

export interface AspectRow {
  aspect: string;
  display: string;
  product_key: string | null;
  origin: string;
  sentiment: Sentiment;
  community_sentiment: Sentiment;
  community: CommunityCounts;
  reviewer_stance: Sentiment | null;
  reviewer: ReviewerCounts | null;
  agreement: Agreement;
  confidence: Confidence;
  confidence_basis: Record<string, unknown>;
  evidence_ids: string[];
  evidence_keys: AspectEvidenceKeys;
  note: string | null;
}

export interface ComparisonCell {
  community_sentiment: Sentiment;
  reviewer_stance: Sentiment | null;
  positive: number;
  negative: number;
  independent: number;
  confidence: Confidence;
  evidence_ids: string[];
}

export interface ComparisonRow {
  aspect: string;
  display: string;
  products: Record<string, ComparisonCell>;
}

export interface ConflictSide {
  /** `reviewer`, `community` or `description`. */
  label: string;
  sentiment: EvidenceSentiment;
  count?: number;
  share?: number;
  description_mentions?: number;
  evidence_keys?: string[];
}

export interface Conflict {
  aspect: string;
  display: string;
  product_key: string | null;
  /** `reviewer_vs_community`, `community_split` or `claim_vs_experience`. */
  type: string;
  severity: number;
  text: string;
  evidence_ids: string[];
  side_a: ConflictSide;
  side_b: ConflictSide;
}

export interface Chapter {
  start_seconds: number;
  title: string;
}

export interface DescriptionFlags {
  links?: number;
  affiliate_links?: number;
  store_links?: number;
  chapters?: Chapter[];
  specs?: string[];
  prices?: string[];
  hashtags?: string[];
  is_sponsored?: boolean;
  sponsor_indicators?: string[];
  has_affiliate_links?: boolean;
  review_unit_provided?: boolean;
}

export interface ProductFact {
  evidence_id: string;
  text: string;
  aspects: string[];
}

export interface ProductInformation {
  facts: ProductFact[];
  flags: DescriptionFlags;
  has_paid_product_placement: boolean | null;
}

export interface TranscriptMoment {
  evidence_id: string;
  timestamp: string | null;
  start_time: number | null;
  url: string | null;
  text: string;
  aspects: AspectSentiment[];
}

export interface Statistics {
  comments_fetched: number | null;
  top_level_comments: number | null;
  replies: number | null;
  comments_reported_by_youtube: number | null;
  relevant_comments: number | null;
  spam_filtered: number | null;
  duplicates: number | null;
  injection_flagged: number | null;
  claimed_experience_comments: number | null;
  languages: Record<string, number> | null;
  relevant_languages: Record<string, number> | null;
  comment_types: Record<string, number> | null;
  transcript_available: boolean | null;
  transcript_provider: string | null;
  transcript_language: string | null;
  transcript_auto_generated: boolean | null;
  clusters: number | null;
  aspects: number | null;
  content_language: string | null;
}

export interface Cluster {
  key: string;
  aspect: string;
  display: string;
  product_key: string | null;
  sentiment: string;
  size: number;
  independent_count: number;
  representative_id: string | null;
  member_ids: string[];
  languages: Record<string, number>;
}

export interface Limitation {
  code: string;
  message: string;
}

export interface GenerationValidation {
  kept?: number;
  dropped_count?: number;
  fixed_source_types?: number;
}

export interface Generation {
  /** `extractive`, `llm` or `llm+extractive`. */
  method: string;
  provider: string | null;
  model: string | null;
  prompt_version?: string;
  fallback_sections?: string[];
  note?: string | null;
  generation_ms?: number;
  validation?: GenerationValidation;
  translated_evidence?: number;
}

export interface Report {
  schema_version: number;
  language: ReportLanguage;
  disclaimer: string;
  video: VideoInfo;
  products: Product[];
  needs_product_confirmation: boolean;
  category: string | null;
  quick_summary: Claim[];
  key_positives: Claim[];
  key_negatives: Claim[];
  aspects: AspectRow[];
  comparison: ComparisonRow[] | null;
  reviewer_perspective: Claim[];
  community_perspective: Claim[];
  common_experiences: Claim[];
  conflicts: Conflict[];
  product_information: ProductInformation;
  useful_comments: string[];
  transcript_moments: TranscriptMoment[];
  statistics: Statistics;
  clusters: Cluster[];
  limitations: Limitation[];
  evidence: Record<string, Evidence>;
  generation: Generation;
}

export interface SummaryResponse {
  analysis_id: string;
  language: ReportLanguage;
  method: string;
  created_at?: string | null;
  report: Report;
}

/* ---------------------------------------------------------------- chat */

export interface ChatIntent {
  aspects: string[];
  sentiment: string | null;
  source: string | null;
  products: string[];
}

export interface ChatResponse {
  answer: string;
  language: string;
  method: string;
  insufficient_evidence: boolean;
  evidence: Evidence[];
  intent: ChatIntent;
}

/* ---------------------------------------------------------------- comments */

export interface CommentAspectScore {
  label: string;
  score: number;
}

export interface CommentItem {
  comment_id: string;
  text: string;
  like_count: number | null;
  reply_count: number | null;
  published_at: string | null;
  is_reply: boolean;
  parent_id: string | null;
  url: string | null;
  language: string | null;
  comment_type: string | null;
  is_relevant: boolean;
  is_spam: boolean;
  is_duplicate: boolean;
  score: number | null;
  rank: number | null;
  experience: string | null;
  usage_duration_days: number | null;
  overall_sentiment: string | null;
  aspects: Record<string, CommentAspectScore>;
  signals: string[];
  product_keys: string[];
  evidence_key: string | null;
}

export interface CommentsPage {
  analysis_id: string;
  total: number;
  items: CommentItem[];
}

export interface CommentsQuery {
  aspect?: string;
  sentiment?: string;
  sort?: CommentSort;
  limit?: number;
  offset?: number;
  analysisId?: string;
}
