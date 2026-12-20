export interface User {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  preferences: Record<string, unknown>;
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface AuthResponse {
  user: User;
  tokens: TokenPair;
}

export interface StructuredSummary {
  executive_summary: string;
  key_points: string[];
  action_items: string[];
  entities: string[];
  topics: string[];
}

export type ProcessingStatus = "pending" | "processing" | "completed" | "failed";

export interface DocumentItem {
  id: string;
  title: string;
  original_filename: string;
  file_extension: "pdf" | "docx" | "txt" | "md" | string;
  mime_type: string;
  file_size_bytes: number;
  sha256_checksum: string;
  page_count: number | null;
  word_count: number | null;
  chunk_count: number;
  processing_status: ProcessingStatus;
  processing_error: string | null;
  category: string | NoneOrString;
  category_source?: string | null;
  tags: string[];
  summary: string | null;
  detailed_summary?: string | null;
  structured_summary?: StructuredSummary | null;
  summary_updated_at: string | null;
  extracted_text_preview: string | null;
  created_at: string;
  updated_at: string;
}

type NoneOrString = string | null;

export interface DocumentUploadError {
  filename: string;
  code: string;
  message: string;
}

export interface DocumentUploadResponse {
  documents: DocumentItem[];
  errors: DocumentUploadError[];
}

export interface DocumentListResponse {
  items: DocumentItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface ProcessingJob {
  id: string;
  document_id: string;
  celery_task_id: string | null;
  job_type: string;
  status: string;
  current_stage: string | null;
  progress_pct: number;
  attempt_count: number;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentStatusResponse {
  document_id: string;
  processing_status: ProcessingStatus;
  processing_error: string | null;
  page_count: number | null;
  word_count: number | null;
  chunk_count: number;
  latest_job: ProcessingJob | null;
}

export interface DocumentChunk {
  id: string;
  document_id: string;
  chunk_index: number;
  page_number: number | null;
  page_end: number | null;
  section_title: string | null;
  content: string;
  token_count: number;
  char_count: number;
  created_at: string;
}

export interface DocumentChunkListResponse {
  items: DocumentChunk[];
  total: number;
  limit: number;
  offset: number;
}

export interface DocumentSummaryResponse {
  document_id: string;
  short_summary: string | null;
  detailed_summary: string | null;
  structured_summary: StructuredSummary | null;
  summary_updated_at: string | null;
  model_name: string | null;
}

export interface DocumentCategorizeResponse {
  document_id: string;
  category: string;
  category_source: string;
  tags: string[];
  model_name: string | null;
}

export type SearchMode = "hybrid" | "semantic" | "keyword";

export interface SearchResultItem {
  chunk_id: string;
  document_id: string;
  document_title: string;
  file_extension: string;
  category: string | null;
  chunk_index: number;
  page_number: number | null;
  page_end: number | null;
  section_title: string | null;
  snippet: string;
  content: string;
  similarity_score: number;
  vector_score: number | null;
  keyword_score: number | null;
}

export interface SearchResponse {
  query: string;
  mode: SearchMode;
  total: number;
  results: SearchResultItem[];
}

export type ConversationScopeType = "all" | "document" | "collection" | "documents" | "detached";

export interface MessageSource {
  id: string;
  document_id: string | null;
  chunk_id: string | null;
  citation_index: number;
  document_title: string;
  page_number: number | null;
  page_end: number | null;
  snippet: string;
  vector_score: number | null;
  keyword_score: number | null;
  rerank_score: number | null;
  created_at: string;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  model_name: string | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  latency_ms: number | null;
  insufficient_evidence: boolean;
  sources: MessageSource[];
  created_at: string;
}

export interface Conversation {
  id: string;
  title: string;
  scope_type: ConversationScopeType;
  document_id: string | null;
  collection_id: string | null;
  scoped_document_ids: string[];
  message_count: number;
  last_message_preview: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail extends Conversation {
  messages: ChatMessage[];
}

export interface ConversationListResponse {
  items: Conversation[];
  total: number;
  limit: number;
  offset: number;
}

export interface ChatTurnResponse {
  conversation: Conversation;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
}

export interface CollectionItem {
  id: string;
  name: string;
  description: string | null;
  color: string | null;
  document_count: number;
  total_size_bytes: number;
  created_at: string;
  updated_at: string;
}

export interface CollectionDetail extends CollectionItem {
  documents: DocumentItem[];
}

export interface CollectionListResponse {
  items: CollectionItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface CategoryItem {
  id: string;
  name: string;
  description: string | null;
  color: string | null;
  document_count: number;
  created_at: string;
  updated_at: string;
}

export interface CategoryListResponse {
  items: CategoryItem[];
  default_categories: string[];
  total: number;
}

export interface LabelCountItem {
  label: string;
  count: number;
}

export interface AnalyticsOverview {
  total_documents: number;
  total_storage_bytes: number;
  total_chunks: number;
  total_words: number;
  total_collections: number;
  total_conversations: number;
  total_ai_queries: number;
  completed_documents: number;
  processing_documents: number;
  failed_documents: number;
  status_breakdown: LabelCountItem[];
  extension_breakdown: LabelCountItem[];
  category_breakdown: LabelCountItem[];
}

export interface DailyActivityPoint {
  date: string;
  uploads: number;
  ai_queries: number;
  failed_jobs: number;
}

export interface AnalyticsActivity {
  days: number;
  series: DailyActivityPoint[];
}

export interface TopCitedDocument {
  document_id: string;
  document_title: string;
  file_extension: string;
  category: string | null;
  citation_count: number;
}

export interface SessionItem {
  id: string;
  family_id: string;
  user_agent: string | null;
  ip_address: string | null;
  expires_at: string;
  created_at: string;
}

export interface AuditLogItem {
  id: string;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  status: string;
  ip_address: string | null;
  user_agent: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface AuditLogListResponse {
  items: AuditLogItem[];
  total: number;
  limit: number;
  offset: number;
}
