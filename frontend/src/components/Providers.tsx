"use client";

import { ReactNode, useEffect } from "react";
import { ToastProvider } from "@/components/ui/Toast";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { setupGlobalErrorHandler, setupPerformanceObserver } from "@/lib/logger";

export function Providers({ children }: { children: ReactNode }) {
  useEffect(() => {
    // Set up global error handling and performance monitoring
    setupGlobalErrorHandler();
    setupPerformanceObserver();
  }, []);

  return (
    <ErrorBoundary>
      <ToastProvider>{children}</ToastProvider>
    </ErrorBoundary>
  );
}
