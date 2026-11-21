import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { LaunchSplash } from './components/LaunchSplash';
import './splash.css';

createRoot(document.getElementById('splash')!).render(<StrictMode><LaunchSplash /></StrictMode>);
