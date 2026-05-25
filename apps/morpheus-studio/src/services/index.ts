// Services Index - Export all backend integration services

export { API, wsService, WebSocketService, configureBackendBase, setApiAccessToken, getApiAccessToken, setApiBaseUrl, setAuthRefreshHandler, setWsBaseUrl, backendConfig } from './api';
export type { WebSocketMessage } from './api';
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
