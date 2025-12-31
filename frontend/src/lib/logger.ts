/**
 * Comprehensive logging utility for Morpheus Frontend.
 *
 * Provides structured logging with different levels,
 * performance tracking, and error reporting.
 */

type LogLevel = 'debug' | 'info' | 'warn' | 'error';

interface LogEntry {
  timestamp: string;
  level: LogLevel;
  message: string;
  context?: string;
  data?: unknown;
  error?: Error;
  duration?: number;
}

interface LoggerConfig {
  minLevel: LogLevel;
  enableConsole: boolean;
  enableRemote: boolean;
  remoteEndpoint?: string;
}

const LOG_LEVELS: Record<LogLevel, number> = {
  debug: 0,
  info: 1,
  warn: 2,
  error: 3,
};

const LEVEL_COLORS: Record<LogLevel, string> = {
  debug: '#6b7280',
  info: '#3b82f6',
  warn: '#f59e0b',
  error: '#ef4444',
};

class Logger {
  private context: string;
  private config: LoggerConfig;
  private buffer: LogEntry[] = [];
  private maxBufferSize = 100;

  constructor(context: string, config?: Partial<LoggerConfig>) {
    this.context = context;
    this.config = {
      minLevel: process.env.NODE_ENV === 'development' ? 'debug' : 'info',
      enableConsole: true,
      enableRemote: process.env.NODE_ENV === 'production',
      remoteEndpoint: process.env.NEXT_PUBLIC_LOG_ENDPOINT,
      ...config,
    };
  }

  private shouldLog(level: LogLevel): boolean {
    return LOG_LEVELS[level] >= LOG_LEVELS[this.config.minLevel];
  }

  private formatMessage(entry: LogEntry): string {
    const parts = [
      `[${entry.timestamp}]`,
      `[${entry.level.toUpperCase()}]`,
      `[${entry.context}]`,
      entry.message,
    ];
    return parts.join(' ');
  }

  private log(level: LogLevel, message: string, data?: unknown, error?: Error): void {
    if (!this.shouldLog(level)) return;

    const entry: LogEntry = {
      timestamp: new Date().toISOString(),
      level,
      message,
      context: this.context,
      data,
      error,
    };

    // Console output
    if (this.config.enableConsole && typeof window !== 'undefined') {
      const color = LEVEL_COLORS[level];
      const args: unknown[] = [
        `%c${this.formatMessage(entry)}`,
        `color: ${color}; font-weight: bold;`,
      ];
      if (data) args.push(data);
      if (error) args.push(error);

      switch (level) {
        case 'debug':
          console.debug(...args);
          break;
        case 'info':
          console.info(...args);
          break;
        case 'warn':
          console.warn(...args);
          break;
        case 'error':
          console.error(...args);
          break;
      }
    }

    // Buffer for batch sending
    this.buffer.push(entry);
    if (this.buffer.length >= this.maxBufferSize) {
      this.flush();
    }

    // Send errors immediately
    if (level === 'error' && this.config.enableRemote) {
      this.sendToRemote([entry]);
    }
  }

  private async sendToRemote(entries: LogEntry[]): Promise<void> {
    if (!this.config.remoteEndpoint) return;

    try {
      await fetch(this.config.remoteEndpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ logs: entries }),
      });
    } catch {
      // Silent fail for logging
    }
  }

  flush(): void {
    if (this.buffer.length > 0 && this.config.enableRemote) {
      this.sendToRemote([...this.buffer]);
      this.buffer = [];
    }
  }

  debug(message: string, data?: unknown): void {
    this.log('debug', message, data);
  }

  info(message: string, data?: unknown): void {
    this.log('info', message, data);
  }

  warn(message: string, data?: unknown): void {
    this.log('warn', message, data);
  }

  error(message: string, error?: Error, data?: unknown): void {
    this.log('error', message, data, error);
  }

  /**
   * Log performance metrics
   */
  time(label: string): () => void {
    const start = performance.now();
    return () => {
      const duration = performance.now() - start;
      this.debug(`${label} completed in ${duration.toFixed(2)}ms`, { duration });
    };
  }

  /**
   * Create a child logger with additional context
   */
  child(subContext: string): Logger {
    return new Logger(`${this.context}:${subContext}`, this.config);
  }
}

// Factory function to create loggers
export function createLogger(context: string): Logger {
  return new Logger(context);
}

// Pre-configured loggers for common contexts
export const apiLogger = createLogger('api');
export const storeLogger = createLogger('store');
export const componentLogger = createLogger('component');
export const routerLogger = createLogger('router');

// Global error handler
export function setupGlobalErrorHandler(): void {
  if (typeof window === 'undefined') return;

  const errorLogger = createLogger('global');

  window.onerror = (message, source, lineno, colno, error) => {
    errorLogger.error('Uncaught error', error, {
      message,
      source,
      lineno,
      colno,
    });
    return false;
  };

  window.onunhandledrejection = (event) => {
    errorLogger.error('Unhandled promise rejection', event.reason);
  };
}

// Performance observer for Core Web Vitals
export function setupPerformanceObserver(): void {
  if (typeof window === 'undefined' || !('PerformanceObserver' in window)) return;

  const perfLogger = createLogger('performance');

  try {
    // Largest Contentful Paint
    const lcpObserver = new PerformanceObserver((list) => {
      const entries = list.getEntries();
      const lastEntry = entries[entries.length - 1];
      perfLogger.info('LCP', { value: lastEntry.startTime });
    });
    lcpObserver.observe({ type: 'largest-contentful-paint', buffered: true });

    // First Input Delay
    const fidObserver = new PerformanceObserver((list) => {
      const entries = list.getEntries();
      entries.forEach((entry) => {
        const fidEntry = entry as PerformanceEventTiming;
        perfLogger.info('FID', { value: fidEntry.processingStart - fidEntry.startTime });
      });
    });
    fidObserver.observe({ type: 'first-input', buffered: true });

    // Cumulative Layout Shift
    let clsValue = 0;
    const clsObserver = new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        const layoutShiftEntry = entry as PerformanceEntry & { hadRecentInput: boolean; value: number };
        if (!layoutShiftEntry.hadRecentInput) {
          clsValue += layoutShiftEntry.value;
          perfLogger.info('CLS update', { value: clsValue });
        }
      }
    });
    clsObserver.observe({ type: 'layout-shift', buffered: true });
  } catch {
    perfLogger.warn('Performance observer not fully supported');
  }
}

export default Logger;
