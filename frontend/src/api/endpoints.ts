import { apiClient } from "./client";
import type {
  AnalyticsActivity,
  AnalyticsOverview,
  AuditLogListResponse,
  AuthResponse,
  CategoryItem,
  CategoryListResponse,
  ChatTurnResponse,
  CollectionDetail,
  CollectionItem,
  CollectionListResponse,
  Conversation,
  ConversationDetail,
  ConversationListResponse,
  ConversationScopeType,
  DocumentCategorizeResponse,
  DocumentChunkListResponse,
  DocumentItem,
  DocumentListResponse,
  DocumentStatusResponse,
  DocumentSummaryResponse,
  DocumentUploadResponse,
  ProcessingJob,
  SearchMode,
  SearchResponse,
  SessionItem,
  TokenPair,
  TopCitedDocument,
  User,
} from "../types/api";

export const authApi = {
  async register(payload: { email: string; password: string; full_name: string }): Promise<AuthResponse> {
    const { data } = await apiClient.post<AuthResponse>("/auth/register", payload);
    return data;
  },
  async login(payload: { email: string; password: string }): Promise<AuthResponse> {
    const { data } = await apiClient.post<AuthResponse>("/auth/login", payload);
    return data;
  },
  async refresh(refreshToken: string): Promise<TokenPair> {
    const { data } = await apiClient.post<TokenPair>("/auth/refresh", {
      refresh_token: refreshToken,
    });
    return data;
  },
  async logout(refreshToken: string): Promise<void> {
    await apiClient.post("/auth/logout", { refresh_token: refreshToken });
  },
  async logoutAll(): Promise<{ message: string }> {
    const { data } = await apiClient.post<{ message: string }>("/auth/logout-all");
    return data;
  },
  async me(): Promise<User> {
    const { data } = await apiClient.get<User>("/auth/me");
    return data;
  },
  async requestPasswordReset(email: string): Promise<{ message: string; debug_reset_token?: string | null }> {
    const { data } = await apiClient.post<{ message: string; debug_reset_token?: string | null }>(
      "/auth/password-reset/request",
      { email }
    );
    return data;
  },
  async confirmPasswordReset(payload: { token: string; new_password: string }): Promise<{ message: string }> {
    const { data } = await apiClient.post<{ message: string }>("/auth/password-reset/confirm", payload);
    return data;
  },
};

export const usersApi = {
  async updateProfile(payload: { full_name?: string; preferences?: Record<string, unknown> }): Promise<User> {
    const { data } = await apiClient.patch<User>("/users/me", payload);
    return data;
  },
  async changePassword(payload: { current_password: string; new_password: string }): Promise<{ message: string }> {
    const { data } = await apiClient.post<{ message: string }>("/users/me/change-password", payload);
    return data;
  },
  async listSessions(): Promise<SessionItem[]> {
    const { data } = await apiClient.get<SessionItem[]>("/users/me/sessions");
    return data;
  },
  async revokeSession(sessionId: string): Promise<void> {
    await apiClient.delete(`/users/me/sessions/${sessionId}`);
  },
  async listAuditLogs(limit = 20, offset = 0): Promise<AuditLogListResponse> {
    const { data } = await apiClient.get<AuditLogListResponse>("/users/me/audit-logs", {
      params: { limit, offset },
    });
    return data;
  },
};

export const documentsApi = {
  async upload(
    files: File[],
    options?: {
      title?: string;
      collectionId?: string;
      onProgress?: (pct: number) => void;
    }
  ): Promise<DocumentUploadResponse> {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    if (options?.title && files.length === 1) {
      form.append("title", options.title);
    }
    if (options?.collectionId) {
      form.append("collection_id", options.collectionId);
    }
    const { data } = await apiClient.post<DocumentUploadResponse>("/documents/upload", form, {
      onUploadProgress: (event) => {
        if (options?.onProgress && event.total) {
          options.onProgress(Math.round((event.loaded / event.total) * 100));
        }
      },
    });
    return data;
  },
  async list(params?: {
    q?: string;
    status?: string;
    category?: string;
    file_extension?: string;
    collection_id?: string;
    sort_by?: string;
    sort_order?: string;
    limit?: number;
    offset?: number;
  }): Promise<DocumentListResponse> {
    const { data } = await apiClient.get<DocumentListResponse>("/documents", { params });
    return data;
  },
  async get(documentId: string): Promise<DocumentItem> {
    const { data } = await apiClient.get<DocumentItem>(`/documents/${documentId}`);
    return data;
  },
  async getStatus(documentId: string): Promise<DocumentStatusResponse> {
    const { data } = await apiClient.get<DocumentStatusResponse>(`/documents/${documentId}/status`);
    return data;
  },
  async getChunks(documentId: string, limit = 20, offset = 0): Promise<DocumentChunkListResponse> {
    const { data } = await apiClient.get<DocumentChunkListResponse>(
      `/documents/${documentId}/chunks`,
      { params: { limit, offset } }
    );
    return data;
  },
  async update(
    documentId: string,
    payload: { title?: string; category?: string; tags?: string[] }
  ): Promise<DocumentItem> {
    const { data } = await apiClient.patch<DocumentItem>(`/documents/${documentId}`, payload);
    return data;
  },
  async reprocess(documentId: string): Promise<ProcessingJob> {
    const { data } = await apiClient.post<ProcessingJob>(`/documents/${documentId}/reprocess`);
    return data;
  },
  async summarize(
    documentId: string,
    summaryType: "all" | "short" | "detailed" | "structured" = "all"
  ): Promise<DocumentSummaryResponse> {
    const { data } = await apiClient.post<DocumentSummaryResponse>(
      `/documents/${documentId}/summarize`,
      { summary_type: summaryType }
    );
    return data;
  },
  async categorize(documentId: string): Promise<DocumentCategorizeResponse> {
    const { data } = await apiClient.post<DocumentCategorizeResponse>(
      `/documents/${documentId}/categorize`
    );
    return data;
  },
  async download(documentId: string, filename: string): Promise<void> {
    const response = await apiClient.get<Blob>(`/documents/${documentId}/download`, {
      responseType: "blob",
    });
    const url = window.URL.createObjectURL(response.data);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },
  async remove(documentId: string): Promise<void> {
    await apiClient.delete(`/documents/${documentId}`);
  },
};

export const searchApi = {
  async search(payload: {
    query: string;
    mode: SearchMode;
    top_k?: number;
    collection_id?: string | null;
    category?: string | null;
    file_extension?: string | null;
  }): Promise<SearchResponse> {
    const body = {
      query: payload.query,
      mode: payload.mode,
      top_k: payload.top_k ?? 10,
      ...(payload.collection_id ? { collection_id: payload.collection_id } : {}),
      ...(payload.category ? { category: payload.category } : {}),
      ...(payload.file_extension ? { file_extension: payload.file_extension } : {}),
    };
    const { data } = await apiClient.post<SearchResponse>("/search", body);
    return data;
  },
};

export const chatApi = {
  async listConversations(params?: {
    scope_type?: ConversationScopeType;
    q?: string;
    limit?: number;
    offset?: number;
  }): Promise<ConversationListResponse> {
    const { data } = await apiClient.get<ConversationListResponse>("/conversations", { params });
    return data;
  },
  async createConversation(payload: {
    title?: string;
    scope_type: "all" | "document" | "collection" | "documents";
    document_id?: string;
    collection_id?: string;
    document_ids?: string[];
  }): Promise<Conversation> {
    const { data } = await apiClient.post<Conversation>("/conversations", payload);
    return data;
  },
  async getConversation(conversationId: string): Promise<ConversationDetail> {
    const { data } = await apiClient.get<ConversationDetail>(`/conversations/${conversationId}`);
    return data;
  },
  async renameConversation(conversationId: string, title: string): Promise<Conversation> {
    const { data } = await apiClient.patch<Conversation>(`/conversations/${conversationId}`, {
      title,
    });
    return data;
  },
  async deleteConversation(conversationId: string): Promise<void> {
    await apiClient.delete(`/conversations/${conversationId}`);
  },
  async sendMessage(
    conversationId: string,
    question: string,
    topK?: number
  ): Promise<ChatTurnResponse> {
    const { data } = await apiClient.post<ChatTurnResponse>(
      `/conversations/${conversationId}/messages`,
      { question, ...(topK ? { top_k: topK } : {}) }
    );
    return data;
  },
  async ask(payload: {
    question: string;
    conversation_id?: string;
    scope_type?: "all" | "document" | "collection" | "documents";
    document_id?: string;
    collection_id?: string;
    document_ids?: string[];
    top_k?: number;
  }): Promise<ChatTurnResponse> {
    const { data } = await apiClient.post<ChatTurnResponse>("/chat/ask", payload);
    return data;
  },
};

export const collectionsApi = {
  async list(limit = 50, offset = 0): Promise<CollectionListResponse> {
    const { data } = await apiClient.get<CollectionListResponse>("/collections", {
      params: { limit, offset },
    });
    return data;
  },
  async get(collectionId: string): Promise<CollectionDetail> {
    const { data } = await apiClient.get<CollectionDetail>(`/collections/${collectionId}`);
    return data;
  },
  async create(payload: {
    name: string;
    description?: string;
    color?: string;
  }): Promise<CollectionItem> {
    const { data } = await apiClient.post<CollectionItem>("/collections", payload);
    return data;
  },
  async update(
    collectionId: string,
    payload: { name?: string; description?: string; color?: string }
  ): Promise<CollectionDetail> {
    const { data } = await apiClient.patch<CollectionDetail>(
      `/collections/${collectionId}`,
      payload
    );
    return data;
  },
  async remove(collectionId: string): Promise<void> {
    await apiClient.delete(`/collections/${collectionId}`);
  },
  async addDocuments(collectionId: string, documentIds: string[]): Promise<CollectionDetail> {
    const { data } = await apiClient.post<CollectionDetail>(
      `/collections/${collectionId}/documents`,
      { document_ids: documentIds }
    );
    return data;
  },
  async removeDocument(collectionId: string, documentId: string): Promise<void> {
    await apiClient.delete(`/collections/${collectionId}/documents/${documentId}`);
  },
};

export const categoriesApi = {
  async list(): Promise<CategoryListResponse> {
    const { data } = await apiClient.get<CategoryListResponse>("/categories");
    return data;
  },
  async create(payload: {
    name: string;
    description?: string;
    color?: string;
  }): Promise<CategoryItem> {
    const { data } = await apiClient.post<CategoryItem>("/categories", payload);
    return data;
  },
  async update(
    categoryId: string,
    payload: { name?: string; description?: string; color?: string }
  ): Promise<CategoryItem> {
    const { data } = await apiClient.patch<CategoryItem>(`/categories/${categoryId}`, payload);
    return data;
  },
  async remove(categoryId: string): Promise<void> {
    await apiClient.delete(`/categories/${categoryId}`);
  },
};

export const analyticsApi = {
  async overview(): Promise<AnalyticsOverview> {
    const { data } = await apiClient.get<AnalyticsOverview>("/analytics/overview");
    return data;
  },
  async activity(days = 30): Promise<AnalyticsActivity> {
    const { data } = await apiClient.get<AnalyticsActivity>("/analytics/activity", {
      params: { days },
    });
    return data;
  },
  async topDocuments(limit = 10): Promise<{ items: TopCitedDocument[] }> {
    const { data } = await apiClient.get<{ items: TopCitedDocument[] }>(
      "/analytics/top-documents",
      { params: { limit } }
    );
    return data;
  },
};
