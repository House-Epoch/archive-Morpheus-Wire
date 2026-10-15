import React from 'react';
import {createRoot} from 'react-dom/client';
import '../src/styles.css';
import {CloudConnectors} from '../src/CloudConnectors';
const query=new URLSearchParams(window.location.search);
const config={pluginOrigin:'https://cloud.test',mcpUrl:'https://cloud.test/mcp',installUrl:null};
createRoot(document.getElementById('root')!).render(<main className="splash is-wide is-compact">
 <h1>Morpheus Wire</h1><p className="splash-hint">LAYOUT TEST FIXTURE: no real account is connected here.</p>
 <button type="button" className="splash-button cloud-pulse" data-testid="pulse-fixture">Connect your AI</button>
 <div className="splash-body"><CloudConnectors config={config} token="fixture-only" request={query.get('request')} canGrant={query.get('terms')!=='no'}/></div>
</main>);
