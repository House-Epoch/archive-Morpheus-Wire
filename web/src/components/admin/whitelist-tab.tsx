"use client";

import { useState, useEffect, useCallback } from "react";
import {
  Plus,
  Trash2,
  Loader2,
  AlertTriangle,
  X,
  Mail,
  CheckCircle2,
} from "lucide-react";
import { cn, fetchAPI } from "@/lib/utils";

interface WhitelistEntry {
  id: string;
  email: string;
  added_by: string | null;
  note: string;
  created_at: string;
}

function formatDate(dateStr: string): string {
  const date = new Date(dateStr);
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

interface ConfirmDialogProps {
  open: boolean;
  entry: WhitelistEntry | null;
  loading: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

function ConfirmDialog({ open, entry, loading, onConfirm, onCancel }: ConfirmDialogProps) {
  if (!open || !entry) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
        onClick={onCancel}
      />
      <div className="relative bg-[#1a1a1a] border border-[#333333] rounded-xl shadow-2xl w-full max-w-md mx-4 p-6">
        <button
          onClick={onCancel}
          className="absolute top-4 right-4 p-1 hover:bg-[#262626] rounded-lg transition-colors"
        >
          <X className="h-4 w-4 text-[#a3a3a3]" />
        </button>

        <div className="flex items-center gap-3 mb-4">
          <div className="p-2 bg-red-500/10 rounded-lg">
            <AlertTriangle className="h-5 w-5 text-red-400" />
          </div>
          <h3 className="text-lg font-semibold text-[#e5e5e5]">
            Remove from Whitelist
          </h3>
        </div>

        <p className="text-sm text-[#a3a3a3] mb-6">
          Are you sure you want to remove{" "}
          <span className="text-[#e5e5e5] font-medium">{entry.email}</span>{" "}
          from the approved whitelist? They will no longer be able to access
          the platform.
        </p>

        <div className="flex items-center justify-end gap-3">
          <button
            onClick={onCancel}
            disabled={loading}
            className="px-4 py-2 text-sm text-[#a3a3a3] hover:text-[#e5e5e5] hover:bg-[#262626] rounded-lg transition-colors"
          >
            Cancel
          </button>
          <button
            onClick={onConfirm}
            disabled={loading}
            className="flex items-center gap-2 px-4 py-2 text-sm bg-red-500/20 hover:bg-red-500/30 text-red-400 border border-red-500/30 rounded-lg transition-colors disabled:opacity-50"
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Trash2 className="h-4 w-4" />
            )}
            Remove
          </button>
        </div>
      </div>
    </div>
  );
}

export function WhitelistTab() {
  const [entries, setEntries] = useState<WhitelistEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Add form
  const [newEmail, setNewEmail] = useState("");
  const [newNote, setNewNote] = useState("");
  const [addLoading, setAddLoading] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);
  const [addSuccess, setAddSuccess] = useState<string | null>(null);

  // Confirm dialog
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmEntry, setConfirmEntry] = useState<WhitelistEntry | null>(null);
  const [removeLoading, setRemoveLoading] = useState(false);

  const loadWhitelist = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const result = await fetchAPI<{ emails: WhitelistEntry[] }>("/api/admin/whitelist");
      setEntries(result.emails || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load whitelist");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadWhitelist();
  }, [loadWhitelist]);

  const handleAddEmail = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newEmail.trim()) return;

    try {
      setAddLoading(true);
      setAddError(null);
      setAddSuccess(null);

      const result = await fetchAPI<{ added: string[]; skipped: string[] }>(
        "/api/admin/whitelist",
        {
          method: "POST",
          body: JSON.stringify({
            emails: [newEmail.trim()],
            note: newNote.trim(),
          }),
        }
      );

      if (result.added.length > 0) {
        setAddSuccess(`Added ${result.added[0]} to whitelist`);
      } else {
        setAddSuccess(`Email already in whitelist`);
      }

      setNewEmail("");
      setNewNote("");
      loadWhitelist();

      setTimeout(() => setAddSuccess(null), 3000);
    } catch (err) {
      setAddError(err instanceof Error ? err.message : "Failed to add email");
    } finally {
      setAddLoading(false);
    }
  };

  const handleRemoveClick = (entry: WhitelistEntry) => {
    setConfirmEntry(entry);
    setConfirmOpen(true);
  };

  const handleConfirmRemove = async () => {
    if (!confirmEntry) return;

    try {
      setRemoveLoading(true);
      await fetchAPI(`/api/admin/whitelist/${confirmEntry.id}`, {
        method: "DELETE",
      });
      setConfirmOpen(false);
      setConfirmEntry(null);
      loadWhitelist();
    } catch (err) {
      setAddError(
        err instanceof Error ? err.message : "Failed to remove email"
      );
      setConfirmOpen(false);
      setConfirmEntry(null);
    } finally {
      setRemoveLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Add Email Form */}
      <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg p-5">
        <h3 className="text-sm font-semibold text-[#e5e5e5] mb-4">
          Add Email to Whitelist
        </h3>
        <form onSubmit={handleAddEmail} className="flex items-end gap-3 flex-wrap">
          <div className="flex-1 min-w-[250px]">
            <label className="block text-xs text-[#a3a3a3] mb-1.5">
              Email Address
            </label>
            <input
              type="email"
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              placeholder="user@example.com"
              required
              className="w-full px-4 py-2.5 bg-[#0f0f0f] border border-[#333333] rounded-lg text-sm text-[#e5e5e5] placeholder-[#666666] focus:outline-none focus:border-green-500/50 focus:ring-1 focus:ring-green-500/20 transition-colors"
            />
          </div>
          <div className="w-56">
            <label className="block text-xs text-[#a3a3a3] mb-1.5">
              Note (optional)
            </label>
            <input
              type="text"
              value={newNote}
              onChange={(e) => setNewNote(e.target.value)}
              placeholder="e.g. Beta tester"
              className="w-full px-4 py-2.5 bg-[#0f0f0f] border border-[#333333] rounded-lg text-sm text-[#e5e5e5] placeholder-[#666666] focus:outline-none focus:border-green-500/50 focus:ring-1 focus:ring-green-500/20 transition-colors"
            />
          </div>
          <button
            type="submit"
            disabled={addLoading || !newEmail.trim()}
            className="flex items-center gap-2 px-5 py-2.5 text-sm font-medium bg-green-600 hover:bg-green-700 text-white rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {addLoading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Plus className="h-4 w-4" />
            )}
            Add Email
          </button>
        </form>

        {addError && (
          <div className="mt-3 flex items-center gap-2 text-sm text-red-400">
            <AlertTriangle className="h-4 w-4" />
            {addError}
          </div>
        )}
        {addSuccess && (
          <div className="mt-3 flex items-center gap-2 text-sm text-green-400">
            <CheckCircle2 className="h-4 w-4" />
            {addSuccess}
          </div>
        )}
      </div>

      {/* Whitelist Table */}
      <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg overflow-hidden">
        <div className="px-5 py-4 border-b border-[#333333]">
          <h3 className="text-sm font-semibold text-[#e5e5e5]">
            Approved Emails ({entries.length})
          </h3>
          <p className="text-xs text-[#a3a3a3] mt-1">
            Only these email addresses can sign up and access the platform.
          </p>
        </div>

        {loading ? (
          <div className="flex items-center justify-center py-16">
            <Loader2 className="h-6 w-6 text-green-500 animate-spin" />
          </div>
        ) : error ? (
          <div className="flex flex-col items-center justify-center py-16">
            <AlertTriangle className="h-6 w-6 text-red-400 mb-2" />
            <p className="text-red-400 text-sm">{error}</p>
          </div>
        ) : entries.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-16">
            <Mail className="h-8 w-8 text-[#a3a3a3] mb-3" />
            <p className="text-sm text-[#a3a3a3]">No emails in whitelist</p>
            <p className="text-xs text-[#666666] mt-1">
              Add email addresses above to allow access
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-[#333333]">
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Email
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Note
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Added
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody>
                {entries.map((entry) => (
                  <tr
                    key={entry.id}
                    className="border-b border-[#333333] last:border-b-0 hover:bg-[#262626] transition-colors"
                  >
                    <td className="px-5 py-3 text-sm font-medium text-[#e5e5e5]">
                      {entry.email}
                    </td>
                    <td className="px-5 py-3 text-sm text-[#a3a3a3]">
                      {entry.note || "—"}
                    </td>
                    <td className="px-5 py-3 text-sm text-[#a3a3a3]">
                      {formatDate(entry.created_at)}
                    </td>
                    <td className="px-5 py-3">
                      <button
                        onClick={() => handleRemoveClick(entry)}
                        className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-red-500/10 hover:bg-red-500/20 text-red-400 border border-red-500/20 rounded-lg transition-colors"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        Remove
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Confirm Dialog */}
      <ConfirmDialog
        open={confirmOpen}
        entry={confirmEntry}
        loading={removeLoading}
        onConfirm={handleConfirmRemove}
        onCancel={() => {
          setConfirmOpen(false);
          setConfirmEntry(null);
        }}
      />
    </div>
  );
}
