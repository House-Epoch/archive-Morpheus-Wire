'use client';

import { useProductionStore } from '@/stores/productionStore';
import { Bell, ChevronDown } from 'lucide-react';

export function Header() {
  const { currentProduction } = useProductionStore();

  return (
    <header className="h-16 bg-white border-b border-gray-200 flex items-center justify-between px-6">
      {/* Breadcrumb / Current Context */}
      <div className="flex items-center gap-2">
        {currentProduction ? (
          <>
            <span className="text-gray-500">Production:</span>
            <span className="font-medium text-gray-900">{currentProduction.name}</span>
          </>
        ) : (
          <span className="text-gray-500">Select a production to get started</span>
        )}
      </div>

      {/* Right side actions */}
      <div className="flex items-center gap-4">
        {/* Notifications */}
        <button className="relative p-2 text-gray-500 hover:text-gray-700 hover:bg-gray-100 rounded-lg transition-colors">
          <Bell className="w-5 h-5" />
          <span className="absolute top-1 right-1 w-2 h-2 bg-red-500 rounded-full" />
        </button>

        {/* User menu */}
        <button className="flex items-center gap-2 px-3 py-2 text-sm text-gray-700 hover:bg-gray-100 rounded-lg transition-colors">
          <div className="w-8 h-8 bg-primary-100 text-primary-700 rounded-full flex items-center justify-center font-medium">
            U
          </div>
          <span>User</span>
          <ChevronDown className="w-4 h-4" />
        </button>
      </div>
    </header>
  );
}

