import { FormEvent, useCallback, useEffect, useState } from "react";
import { KeyRound, LogOut, Pencil, Plus, Sliders, Tag, Trash2 } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { authApi, categoriesApi, usersApi } from "../api/endpoints";
import { Card, EmptyState, ErrorState, LoadingState, Modal } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import type { CategoryItem, SearchMode } from "../types/api";
import { extractApiError } from "../utils/format";

export function SettingsPage() {
  const { user, setUser, logout } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();

  // Preferences
  const initialMode = (user?.preferences?.default_search_mode as SearchMode) || "hybrid";
  const initialTopK = Number(user?.preferences?.default_top_k ?? 6);
  const initialSummaryStyle =
    (user?.preferences?.default_summary_style as "short" | "detailed" | "structured") || "short";

  const [defaultSearchMode, setDefaultSearchMode] = useState<SearchMode>(initialMode);
  const [defaultTopK, setDefaultTopK] = useState<number>(initialTopK);
  const [defaultSummaryStyle, setDefaultSummaryStyle] = useState<"short" | "detailed" | "structured">(
    initialSummaryStyle
  );
  const [savingPrefs, setSavingPrefs] = useState(false);

  useEffect(() => {
    if (!user?.preferences) return;
    if (user.preferences.default_search_mode) {
      setDefaultSearchMode(user.preferences.default_search_mode as SearchMode);
    }
    if (user.preferences.default_top_k != null) {
      setDefaultTopK(Number(user.preferences.default_top_k));
    }
    if (user.preferences.default_summary_style) {
      setDefaultSummaryStyle(
        user.preferences.default_summary_style as "short" | "detailed" | "structured"
      );
    }
  }, [user]);

  // Password change
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [changingPassword, setChangingPassword] = useState(false);
  const [loggingOutAll, setLoggingOutAll] = useState(false);

  // Custom Categories
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [defaultCategories, setDefaultCategories] = useState<string[]>([]);
  const [catLoading, setCatLoading] = useState(true);
  const [catError, setCatError] = useState<string | null>(null);
  const [newCatName, setNewCatName] = useState("");
  const [newCatDesc, setNewCatDesc] = useState("");
  const [newCatColor, setNewCatColor] = useState("#4f46e5");
  const [creatingCat, setCreatingCat] = useState(false);

  const [editingCat, setEditingCat] = useState<CategoryItem | null>(null);
  const [editCatName, setEditCatName] = useState("");
  const [editCatDesc, setEditCatDesc] = useState("");
  const [editCatColor, setEditCatColor] = useState("#4f46e5");
  const [savingEditCat, setSavingEditCat] = useState(false);

  const loadCategories = useCallback(async () => {
    setCatLoading(true);
    setCatError(null);
    try {
      const resp = await categoriesApi.list();
      setCategories(resp.items);
      setDefaultCategories(resp.default_categories);
    } catch (err) {
      setCatError(extractApiError(err, "Failed to load categories"));
    } finally {
      setCatLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCategories();
  }, [loadCategories]);

  const handleSavePreferences = async (e: FormEvent) => {
    e.preventDefault();
    setSavingPrefs(true);
    try {
      const updated = await usersApi.updateProfile({
        preferences: {
          ...(user?.preferences || {}),
          default_search_mode: defaultSearchMode,
          default_top_k: defaultTopK,
          default_summary_style: defaultSummaryStyle,
        },
      });
      setUser(updated);
      showToast("success", "Preferences saved", "Default search and AI assistant settings updated.");
    } catch (err) {
      showToast("error", "Save failed", extractApiError(err));
    } finally {
      setSavingPrefs(false);
    }
  };

  const handleChangePassword = async (e: FormEvent) => {
    e.preventDefault();
    if (newPassword.length < 8) {
      showToast("error", "Weak password", "New password must be at least 8 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      showToast("error", "Mismatch", "New password and confirmation do not match.");
      return;
    }
    setChangingPassword(true);
    try {
      const res = await usersApi.changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      showToast("success", "Password changed", res.message);
    } catch (err) {
      showToast("error", "Password update failed", extractApiError(err));
    } finally {
      setChangingPassword(false);
    }
  };

  const handleLogoutAll = async () => {
    setLoggingOutAll(true);
    try {
      await authApi.logoutAll();
      await logout();
      showToast("info", "Signed out everywhere", "All refresh tokens have been revoked.");
      navigate("/login");
    } catch (err) {
      showToast("error", "Failed to revoke all sessions", extractApiError(err));
    } finally {
      setLoggingOutAll(false);
    }
  };

  const handleCreateCategory = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = newCatName.trim();
    if (!trimmed) return;
    setCreatingCat(true);
    try {
      const created = await categoriesApi.create({
        name: trimmed,
        description: newCatDesc.trim() || undefined,
        color: newCatColor,
      });
      setCategories((prev) => [...prev, created]);
      setNewCatName("");
      setNewCatDesc("");
      showToast("success", "Category created", `"${created.name}" is ready for classification.`);
    } catch (err) {
      showToast("error", "Category error", extractApiError(err));
    } finally {
      setCreatingCat(false);
    }
  };

  const handleUpdateCategory = async (e: FormEvent) => {
    e.preventDefault();
    if (!editingCat || !editCatName.trim()) return;
    setSavingEditCat(true);
    try {
      const updated = await categoriesApi.update(editingCat.id, {
        name: editCatName.trim(),
        description: editCatDesc.trim() || undefined,
        color: editCatColor,
      });
      setCategories((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      setEditingCat(null);
      showToast("success", "Category updated", `"${updated.name}" saved.`);
    } catch (err) {
      showToast("error", "Update failed", extractApiError(err));
    } finally {
      setSavingEditCat(false);
    }
  };

  const handleDeleteCategory = async (cat: CategoryItem) => {
    try {
      await categoriesApi.remove(cat.id);
      setCategories((prev) => prev.filter((item) => item.id !== cat.id));
      showToast("success", "Category deleted", `"${cat.name}" removed.`);
    } catch (err) {
      showToast("error", "Delete failed", extractApiError(err));
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Settings</h1>
        <p className="mt-1 text-sm text-slate-500">
          Configure retrieval defaults, manage custom document categories, and rotate credentials.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* AI & Retrieval Preferences */}
        <Card className="p-5">
          <div className="mb-4 flex items-center gap-2">
            <Sliders className="h-4 w-4 text-indigo-600" />
            <h2 className="text-base font-semibold text-slate-900">AI & Retrieval Preferences</h2>
          </div>
          <form onSubmit={(e) => void handleSavePreferences(e)} className="space-y-4">
            <div>
              <label
                htmlFor="pref-search-mode"
                className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-600"
              >
                Default Search Mode
              </label>
              <select
                id="pref-search-mode"
                value={defaultSearchMode}
                onChange={(e) => setDefaultSearchMode(e.target.value as SearchMode)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
              >
                <option value="hybrid">Hybrid (Semantic + Keyword)</option>
                <option value="semantic">Semantic Vector Only</option>
                <option value="keyword">Keyword Full-Text Only</option>
              </select>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="pref-top-k"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Context Top-K Chunks ({defaultTopK})
                </label>
                <input
                  id="pref-top-k"
                  type="range"
                  min={3}
                  max={15}
                  value={defaultTopK}
                  onChange={(e) => setDefaultTopK(Number(e.target.value))}
                  className="w-full accent-indigo-600"
                />
              </div>

              <div>
                <label
                  htmlFor="pref-summary-style"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Default Summary Style
                </label>
                <select
                  id="pref-summary-style"
                  value={defaultSummaryStyle}
                  onChange={(e) =>
                    setDefaultSummaryStyle(
                      e.target.value as "short" | "detailed" | "structured"
                    )
                  }
                  className="w-full rounded-xl border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
                >
                  <option value="short">Short Executive</option>
                  <option value="detailed">Detailed Narrative</option>
                  <option value="structured">Structured Takeaways</option>
                </select>
              </div>
            </div>

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={savingPrefs}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
              >
                {savingPrefs ? "Saving..." : "Save Preferences"}
              </button>
            </div>
          </form>
        </Card>

        {/* Password & Security */}
        <Card className="p-5">
          <div className="mb-4 flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-rose-600" />
            <h2 className="text-base font-semibold text-slate-900">Password & Session Control</h2>
          </div>
          <form onSubmit={(e) => void handleChangePassword(e)} className="space-y-3">
            <div>
              <label
                htmlFor="current-password"
                className="mb-1 block text-xs font-semibold text-slate-600"
              >
                Current Password
              </label>
              <input
                id="current-password"
                type="password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="new-password"
                  className="mb-1 block text-xs font-semibold text-slate-600"
                >
                  New Password
                </label>
                <input
                  id="new-password"
                  type="password"
                  required
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <div>
                <label
                  htmlFor="confirm-password"
                  className="mb-1 block text-xs font-semibold text-slate-600"
                >
                  Confirm New Password
                </label>
                <input
                  id="confirm-password"
                  type="password"
                  required
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
              <button
                type="button"
                onClick={() => void handleLogoutAll()}
                disabled={loggingOutAll}
                className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
              >
                <LogOut className="h-3.5 w-3.5" />
                {loggingOutAll ? "Revoking..." : "Sign Out All Devices"}
              </button>
              <button
                type="submit"
                disabled={changingPassword}
                className="rounded-xl bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {changingPassword ? "Updating..." : "Update Password"}
              </button>
            </div>
          </form>
        </Card>
      </div>

      {/* Custom Categories */}
      <Card className="p-5">
        <div className="mb-4 flex items-center gap-2">
          <Tag className="h-4 w-4 text-indigo-600" />
          <div>
            <h2 className="text-base font-semibold text-slate-900">Document Categories</h2>
            <p className="text-xs text-slate-500">
              Built-in taxonomy plus custom user categories used during automatic classification.
            </p>
          </div>
        </div>

        {defaultCategories.length > 0 && (
          <div className="mb-5">
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Built-in Categories
            </p>
            <div className="flex flex-wrap gap-2">
              {defaultCategories.map((cat) => (
                <span
                  key={cat}
                  className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-700"
                >
                  {cat}
                </span>
              ))}
            </div>
          </div>
        )}

        <form
          onSubmit={(e) => void handleCreateCategory(e)}
          className="mb-6 grid gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:grid-cols-12"
        >
          <input
            type="text"
            placeholder="Custom category name (e.g., Tax Filings)"
            value={newCatName}
            onChange={(e) => setNewCatName(e.target.value)}
            required
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none sm:col-span-4"
          />
          <input
            type="text"
            placeholder="Optional description"
            value={newCatDesc}
            onChange={(e) => setNewCatDesc(e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none sm:col-span-5"
          />
          <input
            type="color"
            aria-label="Category color"
            value={newCatColor}
            onChange={(e) => setNewCatColor(e.target.value)}
            className="h-10 w-full cursor-pointer rounded-xl border border-slate-300 bg-white p-1 sm:col-span-1"
          />
          <button
            type="submit"
            disabled={creatingCat}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-indigo-600 px-3 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60 sm:col-span-2"
          >
            <Plus className="h-4 w-4" />
            Add
          </button>
        </form>

        {catLoading ? (
          <LoadingState label="Loading custom categories..." />
        ) : catError ? (
          <ErrorState message={catError} onRetry={() => void loadCategories()} />
        ) : categories.length === 0 ? (
          <EmptyState
            title="No custom categories created"
            description="Add a custom category above to extend automatic document classification."
          />
        ) : (
          <div className="divide-y divide-slate-100">
            {categories.map((cat) => (
              <div
                key={cat.id}
                className="flex flex-wrap items-center justify-between gap-3 py-3"
              >
                <div className="flex items-center gap-3">
                  <span
                    className="h-3.5 w-3.5 rounded-full border border-slate-200"
                    style={{ backgroundColor: cat.color || "#4f46e5" }}
                  />
                  <div>
                    <p className="text-sm font-semibold text-slate-900">
                      {cat.name}{" "}
                      <span className="ml-2 text-xs font-normal text-slate-500">
                        ({cat.document_count} docs)
                      </span>
                    </p>
                    {cat.description && (
                      <p className="text-xs text-slate-500">{cat.description}</p>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setEditingCat(cat);
                      setEditCatName(cat.name);
                      setEditCatDesc(cat.description || "");
                      setEditCatColor(cat.color || "#4f46e5");
                    }}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Pencil className="h-3 w-3" />
                    Edit
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDeleteCategory(cat)}
                    className="inline-flex items-center gap-1 rounded-lg border border-rose-200 px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50"
                  >
                    <Trash2 className="h-3 w-3" />
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Modal
        open={Boolean(editingCat)}
        title="Edit Custom Category"
        onClose={() => setEditingCat(null)}
      >
        <form onSubmit={(e) => void handleUpdateCategory(e)} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-600">Name</label>
            <input
              type="text"
              value={editCatName}
              onChange={(e) => setEditCatName(e.target.value)}
              required
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-600">Description</label>
            <input
              type="text"
              value={editCatDesc}
              onChange={(e) => setEditCatDesc(e.target.value)}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-600">Color</label>
            <input
              type="color"
              value={editCatColor}
              onChange={(e) => setEditCatColor(e.target.value)}
              className="h-10 w-20 cursor-pointer rounded-xl border border-slate-300 p-1"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setEditingCat(null)}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={savingEditCat}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              {savingEditCat ? "Saving..." : "Save Changes"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
