// Services Index - Export all backend integration services

export { API, wsService, WebSocketService, configureBackendBase, setApiAccessToken, getApiAccessToken, setApiBaseUrl, setApiShareToken, setAuthRefreshHandler, setWsBaseUrl, backendConfig, openSharedProject } from './api';
export type { WebSocketMessage, SharedProjectPayload } from './api';
export { bridgeService, setBridgeAccessToken } from './bridge';

// Re-export all API namespaces for convenience
export {
  ProjectsAPI,
  CreativeConceptAPI,
  SkeletonAPI,
  EntitiesAPI,
  StoryboardAPI,
  TimelineAPI,
  VideoAPI,
  AgentChatAPI,
  WorkersAPI,
} from './api';
