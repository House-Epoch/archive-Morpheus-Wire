"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useAppStore, useHasHydrated } from "@/lib/store";
import { checkAdminStatus, type AdminStatus } from "@/lib/admin";
import { AdminDashboard } from "@/components/admin/admin-dashboard";

export default function AdminPage() {
  const router = useRouter();
  const hasHydrated = useHasHydrated();
  const { isAuthenticated } = useAppStore();
  const [adminStatus, setAdminStatus] = useState<AdminStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!hasHydrated) return;
    if (!isAuthenticated) {
      router.push("/login");
      return;
    }

    const verify = async () => {
      try {
        const status = await checkAdminStatus();
        if (!status.is_admin) {
          router.push("/");
          return;
        }
        setAdminStatus(status);
        setLoading(false);
      } catch (e) {
        setError("Failed to verify admin access.");
        setLoading(false);
      }
    };

    verify();
  }, [hasHydrated, isAuthenticated]);

  if (!hasHydrated || loading) {
    return (
      <div className="h-screen flex items-center justify-center bg-[#0f0f0f]">
        <div className="text-center">
          {error ? (
            <>
              <p className="text-red-400 text-sm mb-2">{error}</p>
              <button
                onClick={() => router.push("/")}
                className="text-sm text-[#a3a3a3] hover:text-[#e5e5e5] underline"
              >
                Back to app
              </button>
            </>
          ) : (
            <>
              <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-green-500 mx-auto mb-4" />
              <p className="text-[#a3a3a3] text-sm">Checking admin access...</p>
            </>
          )}
        </div>
      </div>
    );
  }

  if (!adminStatus) return null;

  return <AdminDashboard role={adminStatus.role} />;
}
