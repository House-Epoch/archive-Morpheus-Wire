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

  useEffect(() => {
    if (!hasHydrated) return;
    if (!isAuthenticated) {
      router.push("/login");
      return;
    }

    checkAdminStatus().then((status) => {
      if (!status.is_admin) {
        router.push("/");
        return;
      }
      setAdminStatus(status);
      setLoading(false);
    });
  }, [hasHydrated, isAuthenticated, router]);

  if (!hasHydrated || loading || !adminStatus) {
    return (
      <div className="h-screen flex items-center justify-center bg-[#0f0f0f]">
        <div className="text-center">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-green-500 mx-auto mb-4" />
          <p className="text-[#a3a3a3] text-sm">Checking admin access...</p>
        </div>
      </div>
    );
  }

  return <AdminDashboard role={adminStatus.role} />;
}
