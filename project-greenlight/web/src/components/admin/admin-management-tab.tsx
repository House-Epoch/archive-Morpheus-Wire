"use client";

import { useState, useEffect, useCallback } from "react";
import {
  Plus,
  Trash2,
  Shield,
  ShieldCheck,
  Loader2,
  AlertTriangle,
  X,
} from "lucide-react";
import { cn, fetchAPI } from "@/lib/utils";

interface Admin {
  id: string;
  email: string;
  role: string;
  added_by: string;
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

function RoleBadge({ role }: { role: string }) {
  const isSuperAdmin = role === "super_admin";
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full font-medium",
        isSuperAdmin
          ? "bg-amber-500/20 text-amber-400"
          : "bg-blue-500/20 text-blue-400"
      )}
    >
      {isSuperAdmin ? (
        <ShieldCheck className="h-3 w-3" />
      ) : (
        <Shield className="h-3 w-3" />
      )}
      {isSuperAdmin ? "Super Admin" : "Admin"}
    </span>
  );
}

interface ConfirmDialogProps {
  open: boolean;
  admin: Admin | null;
  loading: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

function ConfirmDialog({ open, admin, loading, onConfirm, onCancel }: ConfirmDialogProps) {
  if (!open || !admin) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
        onClick={onCancel}
      />

      {/* Dialog */}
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
            Remove Admin
          </h3>
        </div>

        <p className="text-sm text-[#a3a3a3] mb-6">
          Are you sure you want to remove{" "}
          <span className="text-[#e5e5e5] font-medium">{admin.email}</span>{" "}
          as an admin? They will lose all admin privileges immediately.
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
            Remove Admin
          </button>
        </div>
      </div>
    </div>
  );
}

export function AdminManagementTab() {
  const [admins, setAdmins] = useState<Admin[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Add admin form
  const [newEmail, setNewEmail] = useState("");
  const [newRole, setNewRole] = useState<string>("admin");
  const [addLoading, setAddLoading] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);
  const [addSuccess, setAddSuccess] = useState<string | null>(null);

  // Confirm dialog
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmAdmin, setConfirmAdmin] = useState<Admin | null>(null);
  const [removeLoading, setRemoveLoading] = useState(false);

  const loadAdmins = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const result = await fetchAPI<Admin[]>("/api/admin/admins");
      setAdmins(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load admins");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAdmins();
  }, [loadAdmins]);

  const handleAddAdmin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newEmail.trim()) return;

    try {
      setAddLoading(true);
      setAddError(null);
      setAddSuccess(null);

      await fetchAPI("/api/admin/admins", {
        method: "POST",
        body: JSON.stringify({ email: newEmail.trim(), role: newRole }),
      });

      setAddSuccess(`Added ${newEmail.trim()} as ${newRole.replace(/_/g, " ")}`);
      setNewEmail("");
      setNewRole("admin");
      loadAdmins();

      // Clear success message after 3 seconds
      setTimeout(() => setAddSuccess(null), 3000);
    } catch (err) {
      setAddError(err instanceof Error ? err.message : "Failed to add admin");
    } finally {
      setAddLoading(false);
    }
  };

  const handleRemoveClick = (admin: Admin) => {
    setConfirmAdmin(admin);
    setConfirmOpen(true);
  };

  const handleConfirmRemove = async () => {
    if (!confirmAdmin) return;

    try {
      setRemoveLoading(true);
      await fetchAPI(`/api/admin/admins/${confirmAdmin.id}`, {
        method: "DELETE",
      });
      setConfirmOpen(false);
      setConfirmAdmin(null);
      loadAdmins();
    } catch (err) {
      setAddError(
        err instanceof Error ? err.message : "Failed to remove admin"
      );
      setConfirmOpen(false);
      setConfirmAdmin(null);
    } finally {
      setRemoveLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Add Admin Form */}
      <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg p-5">
        <h3 className="text-sm font-semibold text-[#e5e5e5] mb-4">
          Add New Admin
        </h3>
        <form onSubmit={handleAddAdmin} className="flex items-end gap-3 flex-wrap">
          <div className="flex-1 min-w-[250px]">
            <label className="block text-xs text-[#a3a3a3] mb-1.5">
              Email Address
            </label>
            <input
              type="email"
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              placeholder="admin@example.com"
              required
              className="w-full px-4 py-2.5 bg-[#0f0f0f] border border-[#333333] rounded-lg text-sm text-[#e5e5e5] placeholder-[#666666] focus:outline-none focus:border-green-500/50 focus:ring-1 focus:ring-green-500/20 transition-colors"
            />
          </div>
          <div className="w-44">
            <label className="block text-xs text-[#a3a3a3] mb-1.5">Role</label>
            <select
              value={newRole}
              onChange={(e) => setNewRole(e.target.value)}
              className="w-full px-3 py-2.5 bg-[#0f0f0f] border border-[#333333] rounded-lg text-sm text-[#e5e5e5] focus:outline-none focus:border-green-500/50 cursor-pointer"
            >
              <option value="admin">Admin</option>
              <option value="super_admin">Super Admin</option>
            </select>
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
            Add Admin
          </button>
        </form>

        {/* Feedback Messages */}
        {addError && (
          <div className="mt-3 flex items-center gap-2 text-sm text-red-400">
            <AlertTriangle className="h-4 w-4" />
            {addError}
          </div>
        )}
        {addSuccess && (
          <div className="mt-3 flex items-center gap-2 text-sm text-green-400">
            <ShieldCheck className="h-4 w-4" />
            {addSuccess}
          </div>
        )}
      </div>

      {/* Admins Table */}
      <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg overflow-hidden">
        <div className="px-5 py-4 border-b border-[#333333]">
          <h3 className="text-sm font-semibold text-[#e5e5e5]">
            Current Admins ({admins.length})
          </h3>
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
        ) : admins.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-16">
            <Shield className="h-8 w-8 text-[#a3a3a3] mb-3" />
            <p className="text-sm text-[#a3a3a3]">No admins configured</p>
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
                    Role
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Added By
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Added Date
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody>
                {admins.map((admin) => (
                  <tr
                    key={admin.id}
                    className="border-b border-[#333333] last:border-b-0 hover:bg-[#262626] transition-colors"
                  >
                    <td className="px-5 py-3 text-sm font-medium text-[#e5e5e5]">
                      {admin.email}
                    </td>
                    <td className="px-5 py-3">
                      <RoleBadge role={admin.role} />
                    </td>
                    <td className="px-5 py-3 text-sm text-[#a3a3a3]">
                      {admin.added_by}
                    </td>
                    <td className="px-5 py-3 text-sm text-[#a3a3a3]">
                      {formatDate(admin.created_at)}
                    </td>
                    <td className="px-5 py-3">
                      <button
                        onClick={() => handleRemoveClick(admin)}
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
        admin={confirmAdmin}
        loading={removeLoading}
        onConfirm={handleConfirmRemove}
        onCancel={() => {
          setConfirmOpen(false);
          setConfirmAdmin(null);
        }}
      />
    </div>
  );
}
