"use client";

import { AlertCircle, RefreshCw, XCircle } from "lucide-react";
import clsx from "clsx";

interface ErrorMessageProps {
  title?: string;
  message: string;
  onRetry?: () => void;
  className?: string;
}

export function ErrorMessage({
  title = "Error",
  message,
  onRetry,
  className,
}: ErrorMessageProps) {
  return (
    <div
      className={clsx(
        "panel border-red-500/50 bg-red-500/10 p-4",
        className
      )}
    >
      <div className="flex items-start gap-3">
        <AlertCircle className="text-red-500 flex-shrink-0 mt-0.5" size={20} />
        <div className="flex-1">
          <h4 className="font-medium text-red-400">{title}</h4>
          <p className="text-sm text-muted-foreground mt-1">{message}</p>
          {onRetry && (
            <button
              onClick={onRetry}
              className="btn btn-secondary text-sm mt-3"
            >
              <RefreshCw size={14} />
              Try Again
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

interface ErrorCardProps {
  title?: string;
  message: string;
  onRetry?: () => void;
}

export function ErrorCard({
  title = "Something went wrong",
  message,
  onRetry,
}: ErrorCardProps) {
  return (
    <div className="panel p-12 text-center">
      <div className="w-16 h-16 rounded-full bg-red-500/20 flex items-center justify-center mx-auto mb-4">
        <XCircle size={32} className="text-red-500" />
      </div>
      <h3 className="text-lg font-medium mb-2">{title}</h3>
      <p className="text-muted-foreground mb-6 max-w-md mx-auto">{message}</p>
      {onRetry && (
        <button onClick={onRetry} className="btn btn-primary">
          <RefreshCw size={16} />
          Try Again
        </button>
      )}
    </div>
  );
}

interface ToastProps {
  type: "success" | "error" | "warning" | "info";
  message: string;
  onClose?: () => void;
}

export function Toast({ type, message, onClose }: ToastProps) {
  const styles = {
    success: "bg-green-500/20 border-green-500/50 text-green-400",
    error: "bg-red-500/20 border-red-500/50 text-red-400",
    warning: "bg-yellow-500/20 border-yellow-500/50 text-yellow-400",
    info: "bg-blue-500/20 border-blue-500/50 text-blue-400",
  };

  return (
    <div
      className={clsx(
        "fixed bottom-4 right-4 panel p-4 flex items-center gap-3 z-50 animate-in slide-in-from-bottom-4",
        styles[type]
      )}
    >
      <AlertCircle size={20} />
      <span className="text-sm">{message}</span>
      {onClose && (
        <button
          onClick={onClose}
          className="ml-2 hover:opacity-70 transition-opacity"
        >
          <XCircle size={16} />
        </button>
      )}
    </div>
  );
}

