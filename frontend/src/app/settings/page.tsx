"use client";

import React, { useState } from "react";
import { PageWrapper } from "../../components/layout/PageWrapper";
import { useAuth } from "../../lib/auth";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api-client";
import { Settings, Users, Key, Loader2, Save, Trash2, Eye, EyeOff, Clipboard, AlertCircle } from "lucide-react";

export default function SettingsPage() {
  const { user, activeWorkspace, refreshUser } = useAuth();
  const [workspaceName, setWorkspaceName] = useState(activeWorkspace?.name || "");
  const [isSavingWorkspace, setIsSavingWorkspace] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);
  
  // API Keys state
  const [newKeyName, setNewKeyName] = useState("");
  const [isCreatingKey, setIsCreatingKey] = useState(false);
  const [createdKeyData, setCreatedKeyData] = useState<{ name: string; key: string } | null>(null);

  // Sync state if activeWorkspace changes
  React.useEffect(() => {
    if (activeWorkspace) {
      setWorkspaceName(activeWorkspace.name);
    }
  }, [activeWorkspace]);

  // Fetch keys list
  const { data: apiKeys, isLoading: isLoadingKeys, refetch: refetchKeys } = useQuery({
    queryKey: ["api-keys", activeWorkspace?.id],
    queryFn: () => api.apiKeys.list(),
    enabled: !!activeWorkspace,
  });

  const handleSaveWorkspace = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !workspaceName.trim()) return;
    setIsSavingWorkspace(true);
    setSaveSuccess(false);
    try {
      await api.workspaces.update(activeWorkspace.id, workspaceName.trim());
      await refreshUser();
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 3000);
    } catch (err) {
      alert("Failed to update workspace name.");
    } finally {
      setIsSavingWorkspace(false);
    }
  };

  const handleCreateKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newKeyName.trim()) return;
    setIsCreatingKey(true);
    setCreatedKeyData(null);
    try {
      const res = await api.apiKeys.create(newKeyName.trim());
      setCreatedKeyData({
        name: res.name,
        key: res.api_key
      });
      setNewKeyName("");
      refetchKeys();
    } catch (err) {
      alert("Failed to generate new API Key.");
    } finally {
      setIsCreatingKey(false);
    }
  };

  const handleRevokeKey = async (id: string) => {
    if (!confirm("Are you sure you want to revoke this API key? Any applications relying on it will immediately fail to authenticate.")) {
      return;
    }
    try {
      await api.apiKeys.revoke(id);
      refetchKeys();
    } catch (err) {
      alert("Failed to revoke key.");
    }
  };

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text);
    alert("API Key copied to clipboard!");
  };

  return (
    <PageWrapper requireAuth={true}>
      <div className="space-y-8 max-w-4xl mx-auto">
        <div className="flex items-center gap-2 border-b border-border pb-4">
          <Settings className="h-5 w-5 text-accent" />
          <h1 className="text-xl font-bold text-text-primary">Workspace Settings</h1>
        </div>

        {/* Section 1: Edit Workspace Profile */}
        <div className="rounded-lg border border-border bg-surface p-6">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-text-secondary border-b border-border pb-3 mb-4">
            Workspace Details
          </h2>
          <form onSubmit={handleSaveWorkspace} className="space-y-4 max-w-lg">
            <div>
              <label className="block text-xs font-semibold text-text-secondary mb-1.5">
                Workspace Name
              </label>
              <input
                type="text"
                value={workspaceName}
                onChange={(e) => setWorkspaceName(e.target.value)}
                className="w-full rounded border border-border bg-surface-raised px-3.5 py-2 text-sm text-text-primary outline-none focus:border-accent"
              />
            </div>
            <div className="flex items-center gap-4">
              <button
                type="submit"
                disabled={isSavingWorkspace}
                className="flex items-center gap-2 rounded bg-accent px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-accent-hover disabled:opacity-50"
              >
                {isSavingWorkspace ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Save className="h-3.5 w-3.5" />
                )}
                <span>Save Changes</span>
              </button>
              {saveSuccess && (
                <span className="text-xs text-success font-medium">Changes saved successfully!</span>
              )}
            </div>
          </form>
        </div>

        {/* Section 2: Members List (Read-only) */}
        <div className="rounded-lg border border-border bg-surface p-6">
          <div className="flex items-center justify-between border-b border-border pb-3 mb-4">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-text-secondary">
              Members & Team
            </h2>
            <div className="flex items-center gap-1 text-[10px] text-text-muted font-mono bg-surface-raised border border-border px-2 py-0.5 rounded">
              <Users className="h-3 w-3" />
              <span>1 Member</span>
            </div>
          </div>
          <div className="divide-y divide-border">
            <div className="flex items-center justify-between py-3">
              <div className="flex flex-col">
                <span className="text-xs font-semibold text-text-primary">{user?.email}</span>
                <span className="text-[10px] text-text-muted">Workspace Owner</span>
              </div>
              <span className="rounded bg-accent/10 border border-accent/20 px-2 py-0.5 text-[10px] font-semibold text-accent uppercase">
                Owner
              </span>
            </div>
          </div>
        </div>

        {/* Section 3: API Key management */}
        <div className="rounded-lg border border-border bg-surface p-6 space-y-6">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-text-secondary">
              Developer API Keys
            </h2>
            <Key className="h-4 w-4 text-text-muted" />
          </div>

          {/* Secure Display created key ONCE */}
          {createdKeyData && (
            <div className="rounded-lg border border-warning/20 bg-warning/5 p-4 space-y-3">
              <div className="flex items-start gap-2 text-warning">
                <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
                <div>
                  <span className="text-xs font-bold text-text-primary block">Save your new API Key!</span>
                  <span className="text-[10px] text-text-secondary block mt-0.5">
                    For security, this key is only shown once. Make sure to copy it now to a safe location.
                  </span>
                </div>
              </div>
              <div className="flex items-center gap-2 bg-background border border-border rounded px-3 py-2 text-xs font-mono select-all">
                <span className="text-accent break-all flex-1">{createdKeyData.key}</span>
                <button
                  onClick={() => copyToClipboard(createdKeyData.key)}
                  className="p-1 rounded text-text-secondary hover:text-text-primary hover:bg-surface-raised transition-colors"
                  title="Copy to clipboard"
                >
                  <Clipboard className="h-4 w-4" />
                </button>
              </div>
              <button
                onClick={() => setCreatedKeyData(null)}
                className="rounded border border-border bg-surface-raised px-3 py-1 text-[10px] font-semibold text-text-secondary hover:text-text-primary hover:bg-surface transition-colors"
              >
                I have saved this key
              </button>
            </div>
          )}

          {/* Create new key form */}
          <form onSubmit={handleCreateKey} className="flex gap-3 max-w-md items-end">
            <div className="flex-1">
              <label className="block text-[10px] font-semibold text-text-secondary uppercase mb-1">
                New Key Name
              </label>
              <input
                type="text"
                placeholder="e.g. GitHub Action / CI"
                value={newKeyName}
                onChange={(e) => setNewKeyName(e.target.value)}
                className="w-full rounded border border-border bg-surface-raised px-3 py-1.5 text-xs text-text-primary outline-none focus:border-accent"
              />
            </div>
            <button
              type="submit"
              disabled={isCreatingKey || !newKeyName.trim()}
              className="rounded bg-accent px-4 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-accent-hover disabled:opacity-50"
            >
              {isCreatingKey ? "Generating..." : "Generate Key"}
            </button>
          </form>

          {/* Existing Keys Table */}
          {isLoadingKeys ? (
            <div className="flex justify-center p-4">
              <Loader2 className="h-5 w-5 animate-spin text-accent" />
            </div>
          ) : !apiKeys || apiKeys.length === 0 ? (
            <p className="text-xs text-text-muted italic">No API keys registered for this workspace.</p>
          ) : (
            <div className="overflow-x-auto rounded border border-border bg-surface-raised/30">
              <table className="w-full border-collapse text-left text-[11px]">
                <thead className="bg-surface-raised border-b border-border text-[9px] font-semibold uppercase text-text-secondary">
                  <tr>
                    <th className="px-4 py-2">Name</th>
                    <th className="px-4 py-2">Prefix</th>
                    <th className="px-4 py-2">Created</th>
                    <th className="px-4 py-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border text-text-secondary">
                  {apiKeys.map((k) => (
                    <tr key={k.id} className="hover:bg-surface-raised/40 transition-colors">
                      <td className="px-4 py-3 font-semibold text-text-primary">{k.name}</td>
                      <td className="px-4 py-3 font-mono">{k.prefix}••••••••</td>
                      <td className="px-4 py-3">
                        {new Date(k.created_at).toLocaleDateString()}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <button
                          onClick={() => handleRevokeKey(k.id)}
                          className="text-error hover:underline font-semibold"
                        >
                          Revoke
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </PageWrapper>
  );
}
export const dynamic = "force-dynamic";
