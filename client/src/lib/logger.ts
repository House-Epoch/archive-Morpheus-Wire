/**
 * Lucid Lines — Debug Logging System
 * 
 * Provides structured logging with dev console tie-in.
 * Log levels: debug < info < warn < error < silent
 * 
 * Features:
 * - Browser console integration with styled output
 * - Log persistence to localStorage (last 1000 entries)
 * - Remote log streaming (optional)
 * - Contextual log grouping
 * - Performance timing helpers
 */

export type LogLevel = 'debug' | 'info' | 'warn' | 'error' | 'silent'
export type LogCategory = 
  | 'api' 
  | 'ui' 
  | 'state' 
  | 'pipeline' 
  | 'llm' 
  | 'graph' 
  | 'auth' 
  | 'performance'
  | 'generic'

interface LogEntry {
  id: string
  timestamp: number
  level: LogLevel
  category: LogCategory
  message: string
  context?: Record<string, unknown>
  error?: Error
  duration?: number
  trace?: string[]
}

interface LoggerConfig {
  level: LogLevel
  enableConsole: boolean
  enablePersistence: boolean
  maxEntries: number
  enableRemote: boolean
  remoteEndpoint?: string
  enableTrace: boolean
}

const DEFAULT_CONFIG: LoggerConfig = {
  level: (import.meta.env.VITE_LOG_LEVEL as LogLevel) || 'info',
  enableConsole: true,
  enablePersistence: import.meta.env.DEV,
  maxEntries: 1000,
  enableRemote: false,
  enableTrace: import.meta.env.DEV,
}

const LEVEL_PRIORITY: Record<LogLevel, number> = {
  debug: 0,
  info: 1,
  warn: 2,
  error: 3,
  silent: 4,
}

const CATEGORY_COLORS: Record<LogCategory, string> = {
  api: '#3b82f6',      // blue
  ui: '#22c55e',       // green
  state: '#a855f7',    // purple
  pipeline: '#f59e0b', // amber
  llm: '#ec4899',      // pink
  graph: '#06b6d4',    // cyan
  auth: '#ef4444',     // red
  performance: '#eab308', // yellow
  generic: '#6b7280',  // gray
}

const LEVEL_STYLES: Record<LogLevel, { bg: string; text: string; icon: string }> = {
  debug: { bg: '#374151', text: '#9ca3af', icon: '◆' },
  info: { bg: '#1e40af', text: '#60a5fa', icon: 'ℹ' },
  warn: { bg: '#92400e', text: '#fbbf24', icon: '⚠' },
  error: { bg: '#991b1b', text: '#f87171', icon: '✕' },
  silent: { bg: '#000000', text: '#000000', icon: '' },
}

class Logger {
  private config: LoggerConfig
  private entries: LogEntry[] = []
  private startTimes: Map<string, number> = new Map()

  constructor(config: Partial<LoggerConfig> = {}) {
    this.config = { ...DEFAULT_CONFIG, ...config }
    this.loadFromStorage()
    
    if (this.config.enableConsole) {
      this.hookConsole()
    }
  }

  private generateId(): string {
    return `${Date.now()}-${Math.random().toString(36).substr(2, 9)}`
  }

  private shouldLog(level: LogLevel): boolean {
    return LEVEL_PRIORITY[level] >= LEVEL_PRIORITY[this.config.level]
  }

  private formatTimestamp(timestamp: number): string {
    const d = new Date(timestamp)
    return `${d.getHours().toString().padStart(2, '0')}:${d.getMinutes().toString().padStart(2, '0')}:${d.getSeconds().toString().padStart(2, '0')}.${d.getMilliseconds().toString().padStart(3, '0')}`
  }

  private captureTrace(): string[] | undefined {
    if (!this.config.enableTrace) return undefined
    const stack = new Error().stack
    if (!stack) return undefined
    return stack
      .split('\n')
      .slice(4, 8) // Skip logger internal frames
      .map(line => line.trim().replace(/^at\s+/, ''))
  }

  private persist(): void {
    if (!this.config.enablePersistence) return
    try {
      const trimmed = this.entries.slice(-this.config.maxEntries)
      localStorage.setItem('lucid-lines-logs', JSON.stringify(trimmed))
    } catch {
      // Ignore storage errors
    }
  }

  private loadFromStorage(): void {
    if (!this.config.enablePersistence) return
    try {
      const stored = localStorage.getItem('lucid-lines-logs')
      if (stored) {
        this.entries = JSON.parse(stored)
      }
    } catch {
      this.entries = []
    }
  }

  private async sendRemote(entry: LogEntry): Promise<void> {
    if (!this.config.enableRemote || !this.config.remoteEndpoint) return
    try {
      await fetch(this.config.remoteEndpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(entry),
      })
    } catch {
      // Ignore remote errors
    }
  }

  private log(level: LogLevel, category: LogCategory, message: string, context?: Record<string, unknown>, error?: Error): void {
    if (!this.shouldLog(level)) return

    const entry: LogEntry = {
      id: this.generateId(),
      timestamp: Date.now(),
      level,
      category,
      message,
      context: context ? this.sanitizeContext(context) : undefined,
      error: error ? { name: error.name, message: error.message, stack: error.stack } as Error : undefined,
      trace: this.captureTrace(),
    }

    this.entries.push(entry)
    this.persist()
    this.sendRemote(entry)

    if (this.config.enableConsole) {
      this.printToConsole(entry)
    }
  }

  private sanitizeContext(context: Record<string, unknown>): Record<string, unknown> {
    // Remove sensitive data
    const sensitive = ['password', 'token', 'secret', 'apiKey', 'authorization']
    const sanitized: Record<string, unknown> = {}
    
    for (const [key, value] of Object.entries(context)) {
      if (sensitive.some(s => key.toLowerCase().includes(s))) {
        sanitized[key] = '[REDACTED]'
      } else if (typeof value === 'object' && value !== null) {
        sanitized[key] = this.sanitizeContext(value as Record<string, unknown>)
      } else {
        sanitized[key] = value
      }
    }
    
    return sanitized
  }

  private printToConsole(entry: LogEntry): void {
    const style = LEVEL_STYLES[entry.level]
    const catColor = CATEGORY_COLORS[entry.category]
    const timestamp = this.formatTimestamp(entry.timestamp)
    
    const mainStyle = `
      background: ${style.bg};
      color: ${style.text};
      padding: 2px 6px;
      border-radius: 3px;
      font-weight: bold;
    `
    
    const catStyle = `
      background: ${catColor}22;
      color: ${catColor};
      padding: 1px 4px;
      border-radius: 3px;
      font-size: 10px;
      text-transform: uppercase;
    `

    const timeStyle = `
      color: #6b7280;
      font-size: 11px;
    `

    // Group related logs
    if (entry.context?.group) {
      console.groupCollapsed(`%c${style.icon}%c ${entry.category}%c ${timestamp}%c ${entry.message}`, 
        mainStyle, catStyle, timeStyle, 'color: inherit;')
    } else {
      console.log(`%c${style.icon}%c ${entry.category}%c ${timestamp}%c ${entry.message}`, 
        mainStyle, catStyle, timeStyle, 'color: inherit;')
    }

    if (entry.context && Object.keys(entry.context).length > 0) {
      console.log('%cContext:', 'color: #6b7280; font-weight: bold;', entry.context)
    }

    if (entry.error) {
      console.error('%cError:', 'color: #ef4444; font-weight: bold;', entry.error)
    }

    if (entry.trace && entry.level === 'error') {
      console.log('%cTrace:', 'color: #6b7280; font-weight: bold;', entry.trace)
    }

    if (entry.context?.group) {
      console.groupEnd()
    }
  }

  private hookConsole(): void {
    // Capture unhandled errors
    window.addEventListener('error', (event) => {
      this.error('generic', 'Unhandled error', { 
        message: event.message,
        filename: event.filename,
        lineno: event.lineno,
        colno: event.colno,
      }, event.error)
    })

    window.addEventListener('unhandledrejection', (event) => {
      this.error('generic', 'Unhandled promise rejection', { 
        reason: event.reason?.toString?.() || String(event.reason),
      }, event.reason instanceof Error ? event.reason : undefined)
    })
  }

  // Public API
  debug(category: LogCategory, message: string, context?: Record<string, unknown>): void {
    this.log('debug', category, message, context)
  }

  info(category: LogCategory, message: string, context?: Record<string, unknown>): void {
    this.log('info', category, message, context)
  }

  warn(category: LogCategory, message: string, context?: Record<string, unknown>): void {
    this.log('warn', category, message, context)
  }

  error(category: LogCategory, message: string, context?: Record<string, unknown>, error?: Error): void {
    this.log('error', category, message, context, error)
  }

  // Performance timing
  time(label: string): void {
    this.startTimes.set(label, performance.now())
    this.debug('performance', `Timer started: ${label}`)
  }

  timeEnd(label: string, category: LogCategory = 'performance'): number | undefined {
    const start = this.startTimes.get(label)
    if (!start) {
      this.warn(category, `Timer not found: ${label}`)
      return undefined
    }
    
    const duration = performance.now() - start
    this.startTimes.delete(label)
    
    this.log('info', category, `Timer ended: ${label}`, { duration: `${duration.toFixed(2)}ms` })
    return duration
  }

  // API call logging
  logApiCall(method: string, endpoint: string, context?: Record<string, unknown>): void {
    this.debug('api', `${method} ${endpoint}`, context)
  }

  logApiResponse(method: string, endpoint: string, status: number, duration?: number): void {
    const level = status >= 400 ? 'error' : status >= 300 ? 'warn' : 'debug'
    this.log(level, 'api', `${method} ${endpoint} → ${status}`, { status, duration })
  }

  // LLM interaction logging
  logLlmRequest(model: string, promptTokens: number, context?: Record<string, unknown>): void {
    this.debug('llm', `LLM request: ${model}`, { model, promptTokens, ...context })
  }

  logLlmResponse(model: string, completionTokens: number, duration: number): void {
    this.debug('llm', `LLM response: ${model}`, { model, completionTokens, duration })
  }

  // Graph operation logging
  logGraphOperation(operation: string, nodeCount?: number, edgeCount?: number): void {
    this.debug('graph', `Graph ${operation}`, { operation, nodeCount, edgeCount })
  }

  // UI interaction logging
  logUi(component: string, action: string, context?: Record<string, unknown>): void {
    this.debug('ui', `${component}: ${action}`, { component, action, ...context })
  }

  // State change logging
  logStateChange(store: string, key: string, oldValue: unknown, newValue: unknown): void {
    this.debug('state', `${store}.${key} changed`, { store, key, oldValue, newValue })
  }

  // Getters
  getEntries(options?: { 
    level?: LogLevel
    category?: LogCategory
    since?: number
    limit?: number
  }): LogEntry[] {
    let filtered = [...this.entries]
    
    if (options?.level) {
      const minPriority = LEVEL_PRIORITY[options.level]
      filtered = filtered.filter(e => LEVEL_PRIORITY[e.level] >= minPriority)
    }
    
    if (options?.category) {
      filtered = filtered.filter(e => e.category === options.category)
    }
    
    if (options?.since) {
      filtered = filtered.filter(e => e.timestamp >= options.since!)
    }
    
    if (options?.limit) {
      filtered = filtered.slice(-options.limit)
    }
    
    return filtered
  }

  clear(): void {
    this.entries = []
    this.persist()
  }

  export(): string {
    return JSON.stringify(this.entries, null, 2)
  }

  download(): void {
    const blob = new Blob([this.export()], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `lucid-lines-logs-${new Date().toISOString()}.json`
    a.click()
    URL.revokeObjectURL(url)
  }
}

// Singleton instance
export const logger = new Logger()

// React hook for component-level logging
export function useLogger(componentName: string) {
  return {
    debug: (message: string, context?: Record<string, unknown>) => 
      logger.debug('ui', `[${componentName}] ${message}`, context),
    info: (message: string, context?: Record<string, unknown>) => 
      logger.info('ui', `[${componentName}] ${message}`, context),
    warn: (message: string, context?: Record<string, unknown>) => 
      logger.warn('ui', `[${componentName}] ${message}`, context),
    error: (message: string, context?: Record<string, unknown>, error?: Error) => 
      logger.error('ui', `[${componentName}] ${message}`, context, error),
    logApi: (method: string, endpoint: string, context?: Record<string, unknown>) => 
      logger.logApiCall(method, endpoint, { component: componentName, ...context }),
    logState: (key: string, oldValue: unknown, newValue: unknown) => 
      logger.logStateChange(componentName, key, oldValue, newValue),
  }
}

// HOC for wrapping components with logging
export function withLogging<P extends object>(
  Component: React.ComponentType<P>,
  componentName: string
): React.FC<P> {
  return function WrappedComponent(props: P) {
    const componentLogger = useLogger(componentName)
    
    componentLogger.debug('Component mounted', { props: Object.keys(props) })
    
    return React.createElement(Component, props)
  }
}

// Add React import for the HOC
import React from 'react'
