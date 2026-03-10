import { createHashRouter, Navigate } from 'react-router-dom';
import { AppShell } from './components/layout/AppShell';
import { ProjectLayout } from './components/layout/ProjectLayout';
import { LandingPage } from './components/landing/LandingPage';
import { WorldLayout } from './components/world/WorldLayout';
import { WorldHome } from './components/world/WorldHome';
import { EntityList } from './components/world/EntityList';
import { CharacterDetail, LocationDetail, FactionDetail, PropDetail } from './components/world/EntityDetail';
import { WriterLayout } from './components/writer/WriterLayout';
import { ScriptsView } from './components/writer/ScriptsView';
import { ChronographView } from './components/writer/ChronographView';
import { PromptsView } from './components/writer/PromptsView';
import { BoardLayout } from './components/boards/BoardLayout';
import { SettingsPage } from './components/settings/SettingsPage';

export const router = createHashRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
      // Landing
      { index: true, element: <LandingPage /> },
      { path: 'settings', element: <SettingsPage /> },

      // Project context
      {
        path: 'project/:projectId',
        element: <ProjectLayout />,
        children: [
          { index: true, element: <Navigate to="world/home" replace /> },

          // World Bible
          {
            path: 'world',
            element: <WorldLayout />,
            children: [
              { index: true, element: <Navigate to="home" replace /> },
              { path: 'home', element: <WorldHome /> },
              { path: 'characters', element: <EntityList entityType="character" /> },
              { path: 'characters/:entityId', element: <CharacterDetail /> },
              { path: 'locations', element: <EntityList entityType="location" /> },
              { path: 'locations/:entityId', element: <LocationDetail /> },
              { path: 'factions', element: <EntityList entityType="faction" /> },
              { path: 'factions/:entityId', element: <FactionDetail /> },
              { path: 'props', element: <EntityList entityType="prop" /> },
              { path: 'props/:entityId', element: <PropDetail /> },
            ],
          },

          // Writer
          {
            path: 'writer',
            element: <WriterLayout />,
            children: [
              { index: true, element: <Navigate to="scripts" replace /> },
              { path: 'scripts', element: <ScriptsView /> },
              { path: 'chronograph', element: <ChronographView /> },
              { path: 'prompts', element: <PromptsView /> },
            ],
          },

          // Boards
          { path: 'boards', element: <BoardLayout /> },
        ],
      },
    ],
  },
]);
