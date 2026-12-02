"use client";
import { useEffect, useState, useCallback, useRef } from "react";
import {
  History,
  Bell,
  Download,
  Trash2,
  CheckCircle2,
  UserCheck,
  LogOut,
  RefreshCw,
  AlertTriangle,
} from "lucide-react";

const API = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export default function WorkspaceView({ authToken, user, onAuthSuccess, onLogout }) {
  const [authMode, setAuthMode] = useState("login"); // 'login' | 'register' | 'reset'
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [role, setRole] = useState("analyst");
  const [resetCode, setResetCode] = useState("");
  const [resetRequested, setResetRequested] = useState(false);
  const [verifyCode, setVerifyCode] = useState("");
  const [verifyRequested, setVerifyRequested] = useState(false);
  const [sessions, setSessions] = useState([]);
  const [profileName, setProfileName] = useState(user?.full_name || "");
  const [authError, setAuthError] = useState(null);
  const [authNotice, setAuthNotice] = useState(null);
  const [authBusy, setAuthBusy] = useState(false);

  const [summary, setSummary] = useState(null);
  const [history, setHistory] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [typeFilter, setTypeFilter] = useState("");
  const [alertFilter, setAlertFilter] = useState("open");
  const [loading, setLoading] = useState(false);
  const [statusMessage, setStatusMessage] = useState(null);

  const onAuthSuccessRef = useRef(onAuthSuccess);
  const onLogoutRef = useRef(onLogout);
  useEffect(() => {
    onAuthSuccessRef.current = onAuthSuccess;
    onLogoutRef.current = onLogout;
  }, [onAuthSuccess, onLogout]);

  const fetchWorkspaceData = useCallback(async () => {
    setLoading(true);
    try {
      const headers = authToken ? { Authorization: `Bearer ${authToken}` } : {};
      const histUrl = typeFilter
        ? `${API}/api/v1/workspace/history?limit=40&analysis_type=${encodeURIComponent(typeFilter)}`
        : `${API}/api/v1/workspace/history?limit=40`;
      const alertUrl = alertFilter
        ? `${API}/api/v1/workspace/alerts?status=${encodeURIComponent(alertFilter)}&limit=40`
        : `${API}/api/v1/workspace/alerts?limit=40`;

      const [sumRes, histRes, alertRes] = await Promise.all([
        fetch(`${API}/api/v1/workspace/summary`, { headers }),
        fetch(histUrl, { headers }),
        fetch(alertUrl, { headers }),
      ]);
      if (sumRes.ok) setSummary(await sumRes.json());
      if (histRes.ok) setHistory((await histRes.json()).items || []);
      if (alertRes.ok) setAlerts((await alertRes.json()).items || []);

      if (authToken) {
        const [meRes, sesRes] = await Promise.all([
          fetch(`${API}/api/v1/workspace/auth/me`, { headers }),
          fetch(`${API}/api/v1/workspace/auth/sessions`, { headers }),
        ]);
        if (meRes.ok) {
          const freshUser = await meRes.json();
          setProfileName(freshUser.full_name || "");
          onAuthSuccessRef.current(authToken, freshUser);
        } else if (meRes.status === 401) {
          onLogoutRef.current();
        }
        if (sesRes.ok) {
          setSessions((await sesRes.json()).sessions || []);
        }
      } else {
        setSessions([]);
      }
    } catch (err) {
      setStatusMessage(`Workspace sync failed: ${err.message}`);
    } finally {
      setLoading(false);
    }
  }, [authToken, typeFilter, alertFilter]);

  useEffect(() => {
    fetchWorkspaceData();
  }, [fetchWorkspaceData]);

  const handleAuthSubmit = async (e) => {
    e.preventDefault();
    setAuthError(null);
    setAuthNotice(null);
    setAuthBusy(true);
    try {
      if (authMode === "reset") {
        if (!resetRequested) {
          const res = await fetch(`${API}/api/v1/workspace/auth/password-reset/request`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || "Reset request failed");
          setResetRequested(true);
          setAuthNotice(
            data.dev_code
              ? `Dev reset code issued: ${data.dev_code} (expires in 15 min)`
              : data.status
          );
          return;
        }
        const res = await fetch(`${API}/api/v1/workspace/auth/password-reset/confirm`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email, code: resetCode, new_password: password }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Password reset failed");
        setAuthMode("login");
        setResetRequested(false);
        setResetCode("");
        setPassword("");
        setAuthNotice("Password updated cleanly. Sign in with your new password.");
        return;
      }

      const endpoint = authMode === "register" ? "/api/v1/workspace/auth/register" : "/api/v1/workspace/auth/login";
      const body =
        authMode === "register"
          ? { email, password, full_name: fullName, role }
          : { email, password };
      const res = await fetch(`${API}${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Authentication failed");
      onAuthSuccess(data.token, data.user);
      setProfileName(data.user.full_name || "");
      setPassword("");
      setStatusMessage(`Signed in as ${data.user.full_name} (${data.user.role}).`);
    } catch (err) {
      setAuthError(err.message);
    } finally {
      setAuthBusy(false);
    }
  };

  const handleRequestEmailVerification = async () => {
    if (!user?.email) return;
    try {
      const res = await fetch(`${API}/api/v1/workspace/auth/verify-email/request`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: user.email }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not send verification code");
      setVerifyRequested(true);
      setStatusMessage(data.dev_code ? `Verification code (dev): ${data.dev_code}` : "Verification code dispatched.");
    } catch (err) {
      setStatusMessage(err.message);
    }
  };

  const handleConfirmEmailVerification = async (e) => {
    e.preventDefault();
    if (!user?.email) return;
    try {
      const res = await fetch(`${API}/api/v1/workspace/auth/verify-email/confirm`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: user.email, code: verifyCode }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Verification failed");
      setVerifyRequested(false);
      setVerifyCode("");
      setStatusMessage("Email verified cleanly.");
      fetchWorkspaceData();
    } catch (err) {
      setStatusMessage(err.message);
    }
  };

  const handleUpdateProfile = async (e) => {
    e.preventDefault();
    if (!authToken) return;
    try {
      const res = await fetch(`${API}/api/v1/workspace/auth/profile`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${authToken}`,
        },
        body: JSON.stringify({ full_name: profileName }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Profile update failed");
      onAuthSuccess(authToken, data);
      setStatusMessage("Profile name updated.");
    } catch (err) {
      setStatusMessage(err.message);
    }
  };

  const handleRevokeAllSessions = async () => {
    if (!authToken) return;
    try {
      await fetch(`${API}/api/v1/workspace/auth/logout-all`, {
        method: "POST",
        headers: { Authorization: `Bearer ${authToken}` },
      });
      onLogout();
      setStatusMessage("All active workspace sessions revoked.");
    } catch (err) {
      setStatusMessage(err.message);
    }
  };

  const handleResolveAlert = async (alertId) => {
    try {
      const headers = authToken ? { Authorization: `Bearer ${authToken}` } : {};
      const res = await fetch(`${API}/api/v1/workspace/alerts/${alertId}/resolve`, {
        method: "POST",
        headers,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not resolve alert");
      setStatusMessage("Alert marked resolved.");
      fetchWorkspaceData();
    } catch (err) {
      setStatusMessage(err.message);
    }
  };

  const handleDeleteRecord = async (analysisId) => {
    try {
      const headers = authToken ? { Authorization: `Bearer ${authToken}` } : {};
      const res = await fetch(`${API}/api/v1/workspace/history/${analysisId}`, {
        method: "DELETE",
        headers,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Delete failed");
      setStatusMessage("Analysis record deleted.");
      fetchWorkspaceData();
    } catch (err) {
      setStatusMessage(err.message);
    }
  };

  return (
    <div className="space-y-6">
      {/* Workspace Account & RBAC Session */}
      <section aria-labelledby="workspace-auth-heading" className="glass-card p-6 space-y-4">
        <div className="flex items-center justify-between flex-wrap gap-3">
          <div>
            <h2 id="workspace-auth-heading" className="text-base font-bold text-white flex items-center gap-2">
              <UserCheck size={18} className="text-[#1D9BF0]" aria-hidden="true" />
              Workspace Identity &amp; Role Access
            </h2>
            <p className="text-xs text-[#71767B]">
              Sign in or register an analyst workspace account to scope saved reports and audit triage resolutions.
            </p>
          </div>
          {user && (
            <div className="flex items-center gap-2.5 flex-wrap">
              <div className="px-3 py-1.5 rounded-xl bg-[#090D12] border border-[#202A36] text-xs flex items-center gap-2">
                <span className="text-white font-semibold">{user.full_name}</span>
                <span className="px-2 py-0.5 rounded bg-[#1D9BF0]/15 text-[#1D9BF0] font-mono uppercase text-[10px]">
                  {user.role}
                </span>
                <span
                  className={`px-2 py-0.5 rounded font-mono uppercase text-[10px] ${
                    user.email_verified ? "bg-[#16A36A]/15 text-[#16A36A]" : "bg-yellow-500/15 text-yellow-300"
                  }`}
                >
                  {user.email_verified ? "Verified" : "Unverified"}
                </span>
              </div>
              <button
                type="button"
                onClick={handleRevokeAllSessions}
                className="px-2.5 py-1.5 rounded-lg bg-[#090D12] border border-[#202A36] text-[11px] text-[#8899A6] hover:text-white"
              >
                Revoke All Sessions ({sessions.filter((s) => s.active).length || 1})
              </button>
              <button
                type="button"
                onClick={onLogout}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#090D12] border border-[#202A36] text-xs text-[#D65353] hover:border-[#D65353]/50"
              >
                <LogOut size={13} aria-hidden="true" />
                <span>Sign Out</span>
              </button>
            </div>
          )}
        </div>

        {user && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-3 border-t border-[#202A36] text-xs">
            <form onSubmit={handleUpdateProfile} className="flex items-end gap-2">
              <div className="flex-1">
                <label htmlFor="ws-profile-name" className="block text-[10px] uppercase text-[#71767B] mb-1">
                  Display Profile Name
                </label>
                <input
                  id="ws-profile-name"
                  type="text"
                  minLength={2}
                  maxLength={80}
                  value={profileName}
                  onChange={(e) => setProfileName(e.target.value)}
                  className="w-full bg-[#090D12] border border-[#202A36] rounded-lg px-3 py-1.5 text-xs text-white focus:border-[#1D9BF0] outline-none"
                />
              </div>
              <button type="submit" className="px-3 py-1.5 rounded-lg bg-[#090D12] border border-[#202A36] hover:border-[#1D9BF0] text-white font-semibold">
                Save Profile
              </button>
            </form>

            {!user.email_verified && (
              <div className="flex items-end gap-2">
                {!verifyRequested ? (
                  <button
                    type="button"
                    onClick={handleRequestEmailVerification}
                    className="px-3 py-1.5 rounded-lg bg-[#1D9BF0]/15 border border-[#1D9BF0]/40 text-[#1D9BF0] font-semibold"
                  >
                    Verify Account Email
                  </button>
                ) : (
                  <form onSubmit={handleConfirmEmailVerification} className="flex items-end gap-2 flex-1">
                    <div className="flex-1">
                      <label htmlFor="ws-verify-code" className="block text-[10px] uppercase text-[#71767B] mb-1">
                        6-Digit Verification Code
                      </label>
                      <input
                        id="ws-verify-code"
                        type="text"
                        required
                        value={verifyCode}
                        onChange={(e) => setVerifyCode(e.target.value)}
                        placeholder="123456"
                        className="w-full bg-[#090D12] border border-[#202A36] rounded-lg px-3 py-1.5 text-xs text-white focus:border-[#1D9BF0] outline-none font-mono"
                      />
                    </div>
                    <button type="submit" className="px-3 py-1.5 rounded-lg bg-[#16A36A] text-white font-semibold">
                      Confirm
                    </button>
                  </form>
                )}
              </div>
            )}
          </div>
        )}

        {!user && (
          <form onSubmit={handleAuthSubmit} className="grid grid-cols-1 md:grid-cols-5 gap-3 pt-2 border-t border-[#202A36]">
            <div className="md:col-span-5 flex gap-2 text-xs flex-wrap">
              <button
                type="button"
                onClick={() => {
                  setAuthMode("login");
                  setAuthError(null);
                  setAuthNotice(null);
                }}
                className={`px-3 py-1 rounded-lg ${authMode === "login" ? "bg-[#1D9BF0] text-white font-semibold" : "bg-[#090D12] text-[#71767B] border border-[#202A36]"}`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => {
                  setAuthMode("register");
                  setAuthError(null);
                  setAuthNotice(null);
                }}
                className={`px-3 py-1 rounded-lg ${authMode === "register" ? "bg-[#1D9BF0] text-white font-semibold" : "bg-[#090D12] text-[#71767B] border border-[#202A36]"}`}
              >
                Create Account
              </button>
              <button
                type="button"
                onClick={() => {
                  setAuthMode("reset");
                  setResetRequested(false);
                  setAuthError(null);
                  setAuthNotice(null);
                }}
                className={`px-3 py-1 rounded-lg ${authMode === "reset" ? "bg-[#1D9BF0] text-white font-semibold" : "bg-[#090D12] text-[#71767B] border border-[#202A36]"}`}
              >
                Recover Password
              </button>
            </div>

            {authMode === "register" && (
              <div>
                <label htmlFor="ws-fullname" className="block text-[10px] uppercase text-[#71767B] mb-1">
                  Full Name
                </label>
                <input
                  id="ws-fullname"
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Alex Rivera"
                  className="w-full bg-[#090D12] border border-[#202A36] rounded-lg px-3 py-2 text-xs text-white focus:border-[#1D9BF0] outline-none"
                />
              </div>
            )}

            <div>
              <label htmlFor="ws-email" className="block text-[10px] uppercase text-[#71767B] mb-1">
                Work Email
              </label>
              <input
                id="ws-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="analyst@company.com"
                className="w-full bg-[#090D12] border border-[#202A36] rounded-lg px-3 py-2 text-xs text-white focus:border-[#1D9BF0] outline-none"
              />
            </div>

            {authMode === "reset" && resetRequested && (
              <div>
                <label htmlFor="ws-reset-code" className="block text-[10px] uppercase text-[#71767B] mb-1">
                  Reset Code
                </label>
                <input
                  id="ws-reset-code"
                  type="text"
                  required
                  value={resetCode}
                  onChange={(e) => setResetCode(e.target.value)}
                  placeholder="123456"
                  className="w-full bg-[#090D12] border border-[#202A36] rounded-lg px-3 py-2 text-xs text-white focus:border-[#1D9BF0] outline-none font-mono"
                />
              </div>
            )}

            {(authMode !== "reset" || resetRequested) && (
              <div>
                <label htmlFor="ws-password" className="block text-[10px] uppercase text-[#71767B] mb-1">
                  {authMode === "reset" ? "New Password (min 8 chars)" : "Password (min 8 chars)"}
                </label>
                <input
                  id="ws-password"
                  type="password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full bg-[#090D12] border border-[#202A36] rounded-lg px-3 py-2 text-xs text-white focus:border-[#1D9BF0] outline-none"
                />
              </div>
            )}

            {authMode === "register" && (
              <div>
                <label htmlFor="ws-role" className="block text-[10px] uppercase text-[#71767B] mb-1">
                  Role
                </label>
                <select
                  id="ws-role"
                  value={role}
                  onChange={(e) => setRole(e.target.value)}
                  className="w-full bg-[#090D12] border border-[#202A36] rounded-lg px-3 py-2 text-xs text-white focus:border-[#1D9BF0] outline-none"
                >
                  <option value="analyst">Analyst</option>
                  <option value="user">Viewer</option>
                </select>
              </div>
            )}

            <div className="flex items-end">
              <button
                type="submit"
                disabled={authBusy}
                className="w-full py-2 px-4 rounded-lg bg-[#1D9BF0] hover:bg-[#1A8CD8] text-white text-xs font-bold disabled:opacity-50"
              >
                {authBusy
                  ? "Processing..."
                  : authMode === "register"
                  ? "Register Workspace"
                  : authMode === "reset"
                  ? resetRequested
                    ? "Confirm New Password"
                    : "Send Reset Code"
                  : "Sign In"}
              </button>
            </div>

            {authNotice && (
              <div role="status" className="md:col-span-5 text-xs text-[#1D9BF0] font-medium">
                {authNotice}
              </div>
            )}

            {authError && (
              <div role="alert" className="md:col-span-5 text-xs text-[#D65353] flex items-center gap-1.5">
                <AlertTriangle size={13} aria-hidden="true" />
                <span>{authError}</span>
              </div>
            )}
          </form>
        )}
      </section>

      {/* Summary KPIs */}
      {summary && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="glass-card p-4 text-center">
            <span className="text-[10px] uppercase font-bold text-[#71767B] block">Saved Analyses</span>
            <span className="text-xl font-mono font-bold text-white">{summary.total_analyses}</span>
          </div>
          <div className="glass-card p-4 text-center border-b-2 border-b-[#D65353]">
            <span className="text-[10px] uppercase font-bold text-[#71767B] block">Open Triage Alerts</span>
            <span className="text-xl font-mono font-bold text-[#D65353]">{summary.open_alerts}</span>
          </div>
          <div className="glass-card p-4 text-center border-b-2 border-b-[#16A36A]">
            <span className="text-[10px] uppercase font-bold text-[#71767B] block">Positive Runs</span>
            <span className="text-xl font-mono font-bold text-[#16A36A]">{summary.by_sentiment?.positive || 0}</span>
          </div>
          <div className="glass-card p-4 text-center border-b-2 border-b-[#1D9BF0]">
            <span className="text-[10px] uppercase font-bold text-[#71767B] block">X Threads / Topics</span>
            <span className="text-xl font-mono font-bold text-[#1D9BF0]">
              {(summary.by_type?.thread || 0) + (summary.by_type?.topic || 0)}
            </span>
          </div>
        </div>
      )}

      {statusMessage && (
        <div role="status" className="glass-card p-3 text-xs text-[#1D9BF0] flex items-center justify-between">
          <span>{statusMessage}</span>
          <button type="button" onClick={() => setStatusMessage(null)} className="text-[#71767B] hover:text-white">
            Dismiss
          </button>
        </div>
      )}

      {/* Triage Escalation Alerts */}
      <section aria-labelledby="alerts-queue-heading" className="glass-card p-5 space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h3 id="alerts-queue-heading" className="text-sm font-bold text-white flex items-center gap-2">
            <Bell size={15} className="text-[#D65353]" aria-hidden="true" />
            High / Critical Triage Alert Queue
          </h3>
          <div className="flex items-center gap-2 text-xs">
            {["open", "resolved", "all"].map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setAlertFilter(st === "all" ? "" : st)}
                className={`px-2.5 py-1 rounded-lg capitalize ${
                  (alertFilter || "all") === st
                    ? "bg-[#1D9BF0] text-white font-semibold"
                    : "bg-[#090D12] text-[#71767B] border border-[#202A36]"
                }`}
              >
                {st}
              </button>
            ))}
            <button
              type="button"
              onClick={fetchWorkspaceData}
              disabled={loading}
              aria-label="Refresh workspace history and alerts"
              className="p-1.5 rounded-lg bg-[#090D12] border border-[#202A36] text-[#8899A6] hover:text-white"
            >
              <RefreshCw size={13} className={loading ? "animate-spin" : ""} aria-hidden="true" />
            </button>
          </div>
        </div>

        {alerts.length === 0 ? (
          <p className="text-xs text-[#71767B]">No alerts matching filter.</p>
        ) : (
          <div className="space-y-2">
            {alerts.map((al) => (
              <div
                key={al.id}
                className="p-3.5 rounded-xl bg-[#090D12] border border-[#202A36] flex items-center justify-between flex-wrap gap-3 text-xs"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                        al.urgency === "Critical" ? "bg-[#D65353]/20 text-[#D65353]" : "bg-orange-500/20 text-orange-300"
                      }`}
                    >
                      {al.urgency} · Churn {al.churn_risk}
                    </span>
                    <span className="font-semibold text-white">{al.intent}</span>
                    <span className="text-[10px] text-[#71767B] font-mono">{al.created_at?.slice(0, 19)}Z</span>
                  </div>
                  <p className="text-[#8899A6]">{al.summary_text}</p>
                </div>
                {al.status === "open" ? (
                  <button
                    type="button"
                    onClick={() => handleResolveAlert(al.id)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#16A36A]/15 hover:bg-[#16A36A]/25 text-[#16A36A] font-semibold"
                  >
                    <CheckCircle2 size={13} aria-hidden="true" />
                    <span>Resolve</span>
                  </button>
                ) : (
                  <span className="text-[11px] text-[#16A36A] font-mono">
                    Resolved by {al.resolved_by}
                  </span>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Persistent Analysis History */}
      <section aria-labelledby="history-table-heading" className="glass-card p-5 space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h3 id="history-table-heading" className="text-sm font-bold text-white flex items-center gap-2">
            <History size={15} className="text-[#1D9BF0]" aria-hidden="true" />
            Saved Intelligence Reports
          </h3>
          <div className="flex gap-1.5 text-xs flex-wrap">
            {["", "single", "thread", "topic", "batch"].map((tp) => (
              <button
                key={tp || "all"}
                type="button"
                onClick={() => setTypeFilter(tp)}
                className={`px-2.5 py-1 rounded-lg capitalize ${
                  typeFilter === tp
                    ? "bg-[#1D9BF0] text-white font-semibold"
                    : "bg-[#090D12] text-[#71767B] border border-[#202A36]"
                }`}
              >
                {tp || "All"}
              </button>
            ))}
          </div>
        </div>

        {history.length === 0 ? (
          <p className="text-xs text-[#71767B]">Run any sentiment, X thread, topic, or batch analysis to populate workspace history.</p>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-[#202A36]">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#090D12] text-[#71767B] uppercase text-[10px] font-mono border-b border-[#202A36]">
                <tr>
                  <th scope="col" className="py-2.5 px-3">Type</th>
                  <th scope="col" className="py-2.5 px-3">Source / Snippet</th>
                  <th scope="col" className="py-2.5 px-3">Sentiment</th>
                  <th scope="col" className="py-2.5 px-3">Urgency</th>
                  <th scope="col" className="py-2.5 px-3 text-right">Exports &amp; Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#202A36]">
                {history.map((item) => (
                  <tr key={item.id} className="hover:bg-white/[0.02]">
                    <td className="py-2.5 px-3 font-mono uppercase text-[10px] text-[#1D9BF0] whitespace-nowrap">
                      {item.analysis_type}
                    </td>
                    <td className="py-2.5 px-3 text-[#F7F9F9] max-w-md truncate">{item.source_label}</td>
                    <td className="py-2.5 px-3 whitespace-nowrap">
                      <span className="capitalize font-semibold text-white">{item.sentiment}</span>
                      {item.is_mixed && (
                        <span className="ml-1 text-[10px] px-1.5 py-0.2 rounded bg-amber-500/15 text-amber-300">
                          Mixed
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 px-3 whitespace-nowrap text-[#8899A6]">{item.urgency}</td>
                    <td className="py-2.5 px-3 whitespace-nowrap text-right space-x-2">
                      <a
                        href={`${API}/api/v1/workspace/history/${item.id}/export?format=csv`}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded bg-[#090D12] border border-[#202A36] text-[11px] text-[#F7F9F9] hover:border-[#1D9BF0]"
                      >
                        <Download size={11} aria-hidden="true" />
                        <span>CSV</span>
                      </a>
                      <a
                        href={`${API}/api/v1/workspace/history/${item.id}/export?format=json`}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded bg-[#090D12] border border-[#202A36] text-[11px] text-[#F7F9F9] hover:border-[#1D9BF0]"
                      >
                        <Download size={11} aria-hidden="true" />
                        <span>JSON</span>
                      </a>
                      <button
                        type="button"
                        onClick={() => handleDeleteRecord(item.id)}
                        aria-label={`Delete report ${item.id}`}
                        className="inline-flex items-center p-1 rounded bg-[#090D12] border border-[#202A36] text-[#71767B] hover:text-[#D65353]"
                      >
                        <Trash2 size={12} aria-hidden="true" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
