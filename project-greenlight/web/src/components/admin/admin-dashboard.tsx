"use client";

import { useState } from "react";
import {
  ArrowLeft,
  LayoutDashboard,
  Users,
  Workflow,
  Globe,
  DollarSign,
  Shield,
  ListChecks,
} from "lucide-react";
import Link from "next/link";
import { cn } from "@/lib/utils";
import { OverviewTab } from "./overview-tab";
import { UsersTab } from "./users-tab";
import { PipelineRunsTab } from "./pipeline-runs-tab";
import { RequestLogsTab } from "./request-logs-tab";
import { CostsTab } from "./costs-tab";
import { AdminManagementTab } from "./admin-management-tab";
import { WhitelistTab } from "./whitelist-tab";

type TabId = "overview" | "users" | "pipelines" | "requests" | "costs" | "whitelist" | "admins";

interface Tab {
  id: TabId;
  label: string;
  icon: React.ReactNode;
  superAdminOnly?: boolean;
}

const tabs: Tab[] = [
  { id: "overview", label: "Overview", icon: <LayoutDashboard className="h-4 w-4" /> },
  { id: "users", label: "Users", icon: <Users className="h-4 w-4" /> },
  { id: "pipelines", label: "Pipeline Runs", icon: <Workflow className="h-4 w-4" /> },
  { id: "requests", label: "Request Logs", icon: <Globe className="h-4 w-4" /> },
  { id: "costs", label: "Costs", icon: <DollarSign className="h-4 w-4" /> },
  { id: "whitelist", label: "Whitelist", icon: <ListChecks className="h-4 w-4" /> },
  { id: "admins", label: "Admins", icon: <Shield className="h-4 w-4" />, superAdminOnly: true },
];

interface AdminDashboardProps {
  role: string;
}

export function AdminDashboard({ role }: AdminDashboardProps) {
  const [activeTab, setActiveTab] = useState<TabId>("overview");

  const visibleTabs = tabs.filter(
    (tab) => !tab.superAdminOnly || role === "super_admin"
  );

  const renderTabContent = () => {
    switch (activeTab) {
      case "overview":
        return <OverviewTab />;
      case "users":
        return <UsersTab />;
      case "pipelines":
        return <PipelineRunsTab />;
      case "requests":
        return <RequestLogsTab />;
      case "costs":
        return <CostsTab />;
      case "whitelist":
        return <WhitelistTab />;
      case "admins":
        return role === "super_admin" ? <AdminManagementTab /> : null;
      default:
        return <OverviewTab />;
    }
  };

  return (
    <div className="min-h-screen bg-[#0f0f0f] text-[#e5e5e5]">
      {/* Top Bar */}
      <div className="border-b border-[#333333] bg-[#1a1a1a]">
        <div className="max-w-[1400px] mx-auto px-6">
          <div className="flex items-center justify-between h-14">
            {/* Left: Back + Title */}
            <div className="flex items-center gap-3">
              <Link
                href="/"
                className="flex items-center gap-1.5 text-[#a3a3a3] hover:text-[#e5e5e5] transition-colors"
              >
                <ArrowLeft className="h-4 w-4" />
                <span className="text-sm">Back to App</span>
              </Link>
              <div className="w-px h-5 bg-[#333333]" />
              <h1 className="text-lg font-semibold text-[#e5e5e5]">
                Admin Dashboard
              </h1>
              <span className="text-xs px-2 py-0.5 rounded bg-green-500/20 text-green-400 font-medium">
                {role === "super_admin" ? "Super Admin" : "Admin"}
              </span>
            </div>
          </div>

          {/* Tab Navigation */}
          <div className="flex items-center gap-1 -mb-px">
            {visibleTabs.map((tab) => (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={cn(
                  "flex items-center gap-2 px-4 py-2.5 text-sm font-medium border-b-2 transition-colors",
                  activeTab === tab.id
                    ? "border-green-500 text-green-400"
                    : "border-transparent text-[#a3a3a3] hover:text-[#e5e5e5] hover:border-[#555555]"
                )}
              >
                {tab.icon}
                {tab.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Tab Content */}
      <div className="max-w-[1400px] mx-auto px-6 py-6">
        {renderTabContent()}
      </div>
    </div>
  );
}
