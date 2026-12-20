import { FormEvent, useCallback, useEffect, useState } from "react";
import { Shield, Trash2, UserCheck } from "lucide-react";
import { usersApi } from "../api/endpoints";
import { Card, EmptyState, ErrorState, LoadingState } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import type { AuditLogItem, SessionItem } from "../types/api";
import { extractApiError, formatDateTime } from "../utils/format";

const AUDIT_PAGE_SIZE = 10;

export function ProfilePage() {
  const { user, setUser } = useAuth();
  const { showToast } = useToast();

  const [fullName, setFullName] = useState(user?.full_name || "");
  const [savingProfile, setSavingProfile] = useState(false);

  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [logTotal, setLogTotal] = useState(0);
  const [logOffset, setLogOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [revokingId, setRevokingId] = useState<string | null>(null);

  useEffect(() => {
    if (user) {
      setFullName(user.full_name);
    }
  }, [user]);

  const loadSecurityData = useCallback(async (offset: number) => {
    setLoading(true);
    setError(null);
    try {
      const [sessionItems, auditResp] = await Promise.all([
        usersApi.listSessions(),
        usersApi.listAuditLogs(AUDIT_PAGE_SIZE, offset),
      ]);
      setSessions(sessionItems);
      setLogs(auditResp.items);
      setLogTotal(auditResp.total);
    } catch (err) {
      setError(extractApiError(err, "Failed to load profile & audit data"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSecurityData(logOffset);
  }, [loadSecurityData, logOffset]);

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = fullName.trim();
    if (trimmed.length < 2) {
      showToast("error", "Invalid name", "Full name must be at least 2 characters.");
      return;
    }
    setSavingProfile(true);
    try {
      const updated = await usersApi.updateProfile({ full_name: trimmed });
      setUser(updated);
      showToast("success", "Profile updated", "Your display name has been saved.");
    } catch (err) {
      showToast("error", "Update failed", extractApiError(err));
    } finally {
      setSavingProfile(false);
    }
  };

  const handleRevokeSession = async (sessionId: string) => {
    setRevokingId(sessionId);
    try {
      await usersApi.revokeSession(sessionId);
      setSessions((prev) => prev.filter((item) => item.id !== sessionId));
      showToast("success", "Session revoked", "Refresh token family invalidated.");
    } catch (err) {
      showToast("error", "Revoke failed", extractApiError(err));
    } finally {
      setRevokingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Profile & Security Audit</h1>
        <p className="mt-1 text-sm text-slate-500">
          Manage your identity details, review active refresh sessions, and inspect account security events.
        </p>
      </div>

      {/* Account info & Profile form */}
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-2">
          <div className="mb-4 flex items-center gap-2">
            <UserCheck className="h-4 w-4 text-indigo-600" />
            <h2 className="text-base font-semibold text-slate-900">Personal Details</h2>
          </div>
          <form onSubmit={(e) => void handleSaveProfile(e)} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="profile-full-name"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Full Name
                </label>
                <input
                  id="profile-full-name"
                  type="text"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  required
                  className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-600">
                  Email Address
                </label>
                <input
                  type="email"
                  value={user?.email || ""}
                  disabled
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm text-slate-500"
                />
              </div>
            </div>
            <div className="flex justify-end">
              <button
                type="submit"
                disabled={savingProfile}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
              >
                {savingProfile ? "Saving..." : "Save Profile"}
              </button>
            </div>
          </form>
        </Card>

        <Card className="p-5">
          <div className="mb-3 flex items-center gap-2">
            <Shield className="h-4 w-4 text-emerald-600" />
            <h2 className="text-base font-semibold text-slate-900">Account Metadata</h2>
          </div>
          <dl className="space-y-3 text-sm">
            <div className="flex justify-between">
              <dt className="text-slate-500">Role</dt>
              <dd className="font-semibold capitalize text-slate-900">{user?.role || "member"}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Status</dt>
              <dd className="font-semibold text-emerald-700">
                {user?.is_active ? "Active" : "Inactive"}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Created</dt>
              <dd className="text-slate-700">
                {user?.created_at ? formatDateTime(user.created_at) : "—"}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Last Login</dt>
              <dd className="text-slate-700">
                {user?.last_login_at ? formatDateTime(user.last_login_at) : "—"}
              </dd>
            </div>
          </dl>
        </Card>
      </div>

      {loading ? (
        <LoadingState label="Loading sessions and audit logs..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadSecurityData(logOffset)} />
      ) : (
        <>
          {/* Active Sessions */}
          <Card className="p-5">
            <div className="mb-4">
              <h2 className="text-base font-semibold text-slate-900">Active Sessions</h2>
              <p className="text-xs text-slate-500">
                Active refresh token families bound to your account
              </p>
            </div>
            {sessions.length === 0 ? (
              <EmptyState
                title="No active refresh sessions"
                description="Sign in again to establish a persistent refresh session."
              />
            ) : (
              <div className="divide-y divide-slate-100">
                {sessions.map((session) => (
                  <div
                    key={session.id}
                    className="flex flex-wrap items-center justify-between gap-3 py-3"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-900">
                        {session.user_agent || "API / Browser Client"}
                      </p>
                      <p className="text-xs text-slate-500">
                        IP: {session.ip_address || "Unknown"} · Started{" "}
                        {formatDateTime(session.created_at)} · Expires{" "}
                        {formatDateTime(session.expires_at)}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleRevokeSession(session.id)}
                      disabled={revokingId === session.id}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      {revokingId === session.id ? "Revoking..." : "Revoke"}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {/* Security Audit Logs */}
          <Card className="p-5">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold text-slate-900">Security Audit Trail</h2>
                <p className="text-xs text-slate-500">
                  Showing {logs.length} of {logTotal} recorded events
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={logOffset === 0}
                  onClick={() => setLogOffset((o) => Math.max(0, o - AUDIT_PAGE_SIZE))}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={logOffset + AUDIT_PAGE_SIZE >= logTotal}
                  onClick={() => setLogOffset((o) => o + AUDIT_PAGE_SIZE)}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>

            {logs.length === 0 ? (
              <EmptyState
                title="No audit events yet"
                description="Authentication, document, and security operations appear here."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 uppercase text-slate-500">
                      <th className="py-2 pr-4 font-semibold">Action</th>
                      <th className="py-2 pr-4 font-semibold">Resource</th>
                      <th className="py-2 pr-4 font-semibold">Status</th>
                      <th className="py-2 pr-4 font-semibold">IP Address</th>
                      <th className="py-2 font-semibold">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {logs.map((entry) => (
                      <tr key={entry.id} className="hover:bg-slate-50">
                        <td className="py-2.5 pr-4 font-mono font-medium text-slate-800">
                          {entry.action}
                        </td>
                        <td className="py-2.5 pr-4 text-slate-600">
                          {entry.resource_type || "—"}
                        </td>
                        <td className="py-2.5 pr-4">
                          <span
                            className={`rounded-full px-2 py-0.5 font-semibold capitalize ${
                              entry.status === "success"
                                ? "bg-emerald-50 text-emerald-700"
                                : "bg-rose-50 text-rose-700"
                            }`}
                          >
                            {entry.status}
                          </span>
                        </td>
                        <td className="py-2.5 pr-4 text-slate-500">{entry.ip_address || "—"}</td>
                        <td className="py-2.5 text-slate-500">
                          {formatDateTime(entry.created_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
