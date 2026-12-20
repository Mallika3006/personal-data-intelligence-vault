import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";
import { ToastProvider } from "../context/ToastContext";
import * as endpoints from "../api/endpoints";
import type {
  AnalyticsActivity,
  AnalyticsOverview,
  CategoryItem,
  CollectionItem,
  Conversation,
  DocumentItem,
  SearchResponse,
  User,
} from "../types/api";

vi.mock("../api/endpoints", () => ({
  authApi: {
    register: vi.fn(),
    login: vi.fn(),
    logout: vi.fn(),
    logoutAll: vi.fn(),
    me: vi.fn(),
  },
  usersApi: {
    updateProfile: vi.fn(),
    changePassword: vi.fn(),
    listSessions: vi.fn(),
    revokeSession: vi.fn(),
    listAuditLogs: vi.fn(),
  },
  documentsApi: {
    upload: vi.fn(),
    list: vi.fn(),
    get: vi.fn(),
    getStatus: vi.fn(),
    getChunks: vi.fn(),
    update: vi.fn(),
    reprocess: vi.fn(),
    summarize: vi.fn(),
    categorize: vi.fn(),
    download: vi.fn(),
    remove: vi.fn(),
  },
  searchApi: {
    search: vi.fn(),
  },
  chatApi: {
    ask: vi.fn(),
    listConversations: vi.fn(),
    createConversation: vi.fn(),
    getConversation: vi.fn(),
    updateConversation: vi.fn(),
    deleteConversation: vi.fn(),
  },
  collectionsApi: {
    list: vi.fn(),
    create: vi.fn(),
    get: vi.fn(),
    update: vi.fn(),
    remove: vi.fn(),
    addDocument: vi.fn(),
    removeDocument: vi.fn(),
  },
  categoriesApi: {
    list: vi.fn(),
    create: vi.fn(),
    update: vi.fn(),
    remove: vi.fn(),
  },
  analyticsApi: {
    overview: vi.fn(),
    activity: vi.fn(),
    topDocuments: vi.fn(),
  },
}));

const MOCK_USER: User = {
  id: "user-1",
  email: "architect@vault.test",
  full_name: "Lead Architect",
  role: "member",
  is_active: true,
  preferences: { default_search_mode: "hybrid", default_top_k: 6 },
  last_login_at: "2026-01-02T10:00:00Z",
  created_at: "2026-01-01T10:00:00Z",
  updated_at: "2026-01-02T10:00:00Z",
};

const MOCK_DOC: DocumentItem = {
  id: "doc-1",
  title: "Architecture Spec",
  original_filename: "architecture_spec.pdf",
  file_extension: "pdf",
  mime_type: "application/pdf",
  file_size_bytes: 20480,
  sha256_checksum: "abc123",
  page_count: 12,
  word_count: 4200,
  chunk_count: 9,
  processing_status: "completed",
  processing_error: null,
  category: "Technical & Engineering",
  category_source: "auto",
  tags: ["architecture", "rag"],
  summary: "System architecture for modular monolith.",
  summary_updated_at: "2026-01-02T11:00:00Z",
  extracted_text_preview: "Modular monolith architecture...",
  created_at: "2026-01-02T10:30:00Z",
  updated_at: "2026-01-02T11:00:00Z",
};

const MOCK_OVERVIEW: AnalyticsOverview = {
  total_documents: 3,
  total_storage_bytes: 65536,
  total_chunks: 24,
  total_words: 9800,
  total_collections: 1,
  total_conversations: 2,
  total_ai_queries: 7,
  completed_documents: 3,
  processing_documents: 0,
  failed_documents: 0,
  status_breakdown: [{ label: "completed", count: 3 }],
  extension_breakdown: [{ label: "pdf", count: 3 }],
  category_breakdown: [{ label: "Technical & Engineering", count: 3 }],
};

const MOCK_ACTIVITY: AnalyticsActivity = {
  days: 30,
  series: [
    { date: "2026-01-01", uploads: 1, ai_queries: 2, failed_jobs: 0 },
    { date: "2026-01-02", uploads: 2, ai_queries: 5, failed_jobs: 0 },
  ],
};

function renderWithRoute(route: string) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <ToastProvider>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>
  );
}

describe("Personal Data Intelligence Vault Frontend", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();

    vi.mocked(endpoints.authApi.me).mockResolvedValue(MOCK_USER);
    vi.mocked(endpoints.analyticsApi.overview).mockResolvedValue(MOCK_OVERVIEW);
    vi.mocked(endpoints.analyticsApi.activity).mockResolvedValue(MOCK_ACTIVITY);
    vi.mocked(endpoints.analyticsApi.topDocuments).mockResolvedValue({ items: [] });
    vi.mocked(endpoints.documentsApi.list).mockResolvedValue({
      items: [MOCK_DOC],
      total: 1,
      limit: 15,
      offset: 0,
    });
    vi.mocked(endpoints.chatApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      limit: 5,
      offset: 0,
    });
    vi.mocked(endpoints.collectionsApi.list).mockResolvedValue({
      items: [],
      total: 0,
      limit: 100,
      offset: 0,
    });
    vi.mocked(endpoints.categoriesApi.list).mockResolvedValue({
      items: [],
      default_categories: ["Technical & Engineering", "Finance"],
      total: 0,
    });
  });

  it("redirects unauthenticated visitors from protected routes to login", async () => {
    renderWithRoute("/");
    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: /personal data intelligence vault/i })
      ).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /sign in/i })).toBeInTheDocument();
  });

  it("authenticates user on login and displays live dashboard KPIs", async () => {
    vi.mocked(endpoints.authApi.login).mockResolvedValue({
      user: MOCK_USER,
      tokens: {
        access_token: "access-token-1",
        refresh_token: "refresh-token-1",
        token_type: "bearer",
        expires_in: 900,
      },
    });

    const user = userEvent.setup();
    renderWithRoute("/login");

    await user.type(screen.getByLabelText(/email address/i), "architect@vault.test");
    await user.type(screen.getByLabelText(/password/i), "StrongPass123!");
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => {
      expect(screen.getByText(/Architecture Spec/i)).toBeInTheDocument();
    });
    expect(endpoints.authApi.login).toHaveBeenCalledWith({
      email: "architect@vault.test",
      password: "StrongPass123!",
    });
    expect(endpoints.analyticsApi.overview).toHaveBeenCalled();
  });

  it("lists documents and supports renaming a document", async () => {
    window.localStorage.setItem("pdiv_access_token", "valid-token");
    vi.mocked(endpoints.documentsApi.update).mockResolvedValue({
      ...MOCK_DOC,
      title: "Updated Spec v2",
    });
    vi.mocked(endpoints.documentsApi.list)
      .mockResolvedValueOnce({
        items: [MOCK_DOC],
        total: 1,
        limit: 15,
        offset: 0,
      })
      .mockResolvedValue({
        items: [{ ...MOCK_DOC, title: "Updated Spec v2" }],
        total: 1,
        limit: 15,
        offset: 0,
      });

    const user = userEvent.setup();
    renderWithRoute("/documents");

    await waitFor(() => {
      expect(screen.getByText("Architecture Spec")).toBeInTheDocument();
    });

    const renameButton = screen.getByTitle("Rename");
    await user.click(renameButton);

    const dialogInput = screen.getByDisplayValue("Architecture Spec");
    await user.clear(dialogInput);
    await user.type(dialogInput, "Updated Spec v2");
    await user.click(screen.getByRole("button", { name: /save title/i }));

    await waitFor(() => {
      expect(endpoints.documentsApi.update).toHaveBeenCalledWith("doc-1", {
        title: "Updated Spec v2",
      });
    });
    await waitFor(() => {
      expect(screen.getByText("Updated Spec v2")).toBeInTheDocument();
    });
  });

  it("runs hybrid search and renders ranked snippet cards", async () => {
    window.localStorage.setItem("pdiv_access_token", "valid-token");
    const mockSearch: SearchResponse = {
      query: "modular monolith",
      mode: "hybrid",
      total: 1,
      results: [
        {
          chunk_id: "chunk-1",
          document_id: "doc-1",
          document_title: "Architecture Spec",
          file_extension: "pdf",
          category: "Technical & Engineering",
          chunk_index: 0,
          page_number: 2,
          page_end: 2,
          section_title: "Architecture",
          snippet: "The platform follows a modular monolith layout with FastAPI and pgvector.",
          content: "The platform follows a modular monolith layout with FastAPI and pgvector.",
          similarity_score: 0.91,
          vector_score: 0.89,
          keyword_score: 0.95,
        },
      ],
    };
    vi.mocked(endpoints.searchApi.search).mockResolvedValue(mockSearch);

    const user = userEvent.setup();
    renderWithRoute("/search");

    const input = await screen.findByPlaceholderText(/ask a conceptual question/i);
    await user.type(input, "modular monolith");
    await user.click(screen.getByRole("button", { name: /^search$/i }));

    await waitFor(() => {
      expect(endpoints.searchApi.search).toHaveBeenCalledWith(
        expect.objectContaining({
          query: "modular monolith",
          mode: "hybrid",
        })
      );
    });
    expect(
      screen.getByText(
        (_content, element) =>
          element?.tagName.toLowerCase() === "p" &&
          /modular monolith layout with FastAPI and pgvector/i.test(element.textContent || "")
      )
    ).toBeInTheDocument();
  });

  it("submits AI assistant questions and renders grounded source citations", async () => {
    window.localStorage.setItem("pdiv_access_token", "valid-token");
    const conv: Conversation = {
      id: "conv-1",
      title: "Architecture question",
      scope_type: "all",
      document_id: null,
      collection_id: null,
      scoped_document_ids: [],
      message_count: 2,
      last_message_preview: "FastAPI + PostgreSQL",
      created_at: "2026-01-02T12:00:00Z",
      updated_at: "2026-01-02T12:00:00Z",
    };
    const userMsg = {
      id: "msg-u",
      conversation_id: "conv-1",
      role: "user" as const,
      content: "What database is used?",
      model_name: null,
      prompt_tokens: null,
      completion_tokens: null,
      latency_ms: null,
      insufficient_evidence: false,
      sources: [],
      created_at: "2026-01-02T12:00:00Z",
    };
    const assistantMsg = {
      id: "msg-a",
      conversation_id: "conv-1",
      role: "assistant" as const,
      content: "PostgreSQL with pgvector is used for vector storage [1].",
      model_name: "gpt-4o-mini",
      prompt_tokens: 100,
      completion_tokens: 24,
      latency_ms: 420,
      insufficient_evidence: false,
      sources: [
        {
          id: "src-1",
          document_id: "doc-1",
          chunk_id: "chunk-1",
          citation_index: 1,
          document_title: "Architecture Spec",
          page_number: 4,
          page_end: 4,
          snippet: "PostgreSQL + pgvector stores 384-d BGE embeddings.",
          vector_score: 0.92,
          keyword_score: 0.85,
          rerank_score: 0.9,
          created_at: "2026-01-02T12:00:00Z",
        },
      ],
      created_at: "2026-01-02T12:00:01Z",
    };
    vi.mocked(endpoints.chatApi.ask).mockResolvedValue({
      conversation: conv,
      user_message: userMsg,
      assistant_message: assistantMsg,
    });
    vi.mocked(endpoints.chatApi.getConversation).mockResolvedValue({
      ...conv,
      messages: [userMsg, assistantMsg],
    });

    const user = userEvent.setup();
    renderWithRoute("/assistant");

    const promptInput = await screen.findByPlaceholderText(
      /ask a question or follow up on the answer above/i
    );
    await user.type(promptInput, "What database is used?");
    await user.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/PostgreSQL with pgvector is used for vector storage/i)
      ).toBeInTheDocument();
    });
    expect(screen.getByText(/Sources \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText("Architecture Spec")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /sources \(1\)/i }));
    expect(screen.queryByText("Architecture Spec")).not.toBeInTheDocument();
  });

  it("manages custom categories on settings page", async () => {
    window.localStorage.setItem("pdiv_access_token", "valid-token");
    const createdCategory: CategoryItem = {
      id: "cat-1",
      name: "Compliance Audits",
      description: "SOC2 & ISO evidence",
      color: "#4f46e5",
      document_count: 0,
      created_at: "2026-01-02T12:00:00Z",
      updated_at: "2026-01-02T12:00:00Z",
    };
    vi.mocked(endpoints.categoriesApi.create).mockResolvedValue(createdCategory);

    const user = userEvent.setup();
    renderWithRoute("/settings");

    await waitFor(() => {
      expect(screen.getByText("Document Categories")).toBeInTheDocument();
    });

    await user.type(
      screen.getByPlaceholderText(/custom category name/i),
      "Compliance Audits"
    );
    await user.click(screen.getByRole("button", { name: /^add$/i }));

    await waitFor(() => {
      expect(endpoints.categoriesApi.create).toHaveBeenCalledWith(
        expect.objectContaining({ name: "Compliance Audits" })
      );
    });
    expect(screen.getAllByText(/Compliance Audits/).length).toBeGreaterThanOrEqual(1);
  });

  it("creates collections on collections page", async () => {
    window.localStorage.setItem("pdiv_access_token", "valid-token");
    const col: CollectionItem = {
      id: "col-1",
      name: "Q1 Architecture",
      description: "Core design docs",
      color: "#4f46e5",
      document_count: 0,
      total_size_bytes: 0,
      created_at: "2026-01-02T12:00:00Z",
      updated_at: "2026-01-02T12:00:00Z",
    };
    vi.mocked(endpoints.collectionsApi.create).mockResolvedValue(col);
    vi.mocked(endpoints.collectionsApi.get).mockResolvedValue({ ...col, documents: [] });

    const user = userEvent.setup();
    renderWithRoute("/collections");

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /^collections$/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /new collection/i }));
    const modalHeading = screen.getByText("Create Collection");
    const modalContainer = modalHeading.closest("div")?.parentElement as HTMLElement;
    await user.type(
      within(modalContainer).getByPlaceholderText(/q4 financial reports/i),
      "Q1 Architecture"
    );
    await user.click(within(modalContainer).getByRole("button", { name: /^create$/i }));

    await waitFor(() => {
      expect(endpoints.collectionsApi.create).toHaveBeenCalled();
    });
    expect(screen.getAllByText("Q1 Architecture").length).toBeGreaterThanOrEqual(1);
  });

  it("renders analytics overview and activity chart", async () => {
    window.localStorage.setItem("pdiv_access_token", "valid-token");
    renderWithRoute("/analytics");
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /vault analytics/i })).toBeInTheDocument();
    });
    expect(screen.getByText(/Uploads & AI Query Activity/i)).toBeInTheDocument();
  });
});
