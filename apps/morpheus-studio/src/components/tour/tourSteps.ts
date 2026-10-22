import type { SettingsSection } from '../studio/SettingsPage';

/** The demo project's identity (pipeline/demo_project.py DEMO_ID). */
export const DEMO_PROJECT_ID = 'proj_d3e0a11ce5a1';

/** What the tour may do to the studio. It drives the real screens, never a mock-up. */
export interface TourActions {
  openSettings: (section: SettingsSection) => void;
  closeSettings: () => void;
  goProjects: () => void;
  /** Copy the demo into the projects folder if it is not there; false when this build has none. */
  ensureDemo: () => Promise<boolean>;
  /** Open the demo project; false when it cannot be opened. */
  openDemo: () => Promise<boolean>;
}

export interface TourContext extends TourActions {
  /** Click the first element matching `selector`; false when there is none. */
  click: (selector: string) => boolean;
  /** Set by the demo steps: is Harbor Light here to tour? */
  demoReady: boolean;
}

export interface TourStep {
  id: string;
  title: string;
  body: string;
  /** Element to spotlight (a selector list; the first match in the page wins). None: a centred card. */
  target?: string;
  /** Things to say to the director, shown as examples. */
  examples?: string[];
  /** Runs before the step appears: open a screen, switch a tab. Returning false skips the step. */
  enter?: (ctx: TourContext) => Promise<boolean | void> | boolean | void;
  /** Runs when the step is left: put back what it changed. */
  leave?: (ctx: TourContext) => Promise<void> | void;
  /** The step is skipped when this returns false. */
  when?: (ctx: TourContext) => boolean;
  /** The opening card: larger, with the mark, and "Start the tour" / "Not now". */
  welcome?: boolean;
}

const demo = (ctx: TourContext) => ctx.demoReady;
const showcasePanel = '.ve-editor';
const tab = (id: string) => (ctx: TourContext) => { ctx.click(`[data-testid="showcase-tab-${id}"]`); };

export const TOUR_STEPS: TourStep[] = [
  {
    id: 'welcome',
    welcome: true,
    title: 'Welcome to Morpheus Wire',
    body: 'Story to screen, on your own machine. In two minutes you will connect your tools, then walk through Harbor Light, a finished demo film, to see how the studio works.',
  },
  {
    id: 'cli',
    title: "Connect your director's model",
    body: 'The director thinks with a model CLI: Codex, Claude Code, Gemini, Grok or Kimi. Click "Connect & sign in" on one: Morpheus installs it (Node.js too, if needed) and your browser opens so you can log in. A green "Signed in" means it is ready.',
    target: '[data-testid="settings-cli-row"], [data-testid="settings-page"]',
    enter: (ctx) => ctx.openSettings('models'),
  },
  {
    id: 'model',
    title: 'Pick the model',
    body: 'Switch between your signed-in CLIs, their models and how hard they think, any time. Every project uses the one shown here.',
    target: '[data-testid="model-switcher"]',
  },
  {
    id: 'higgsfield',
    title: 'Connect Higgsfield',
    body: 'Higgsfield renders your images and video. Click Connect and your browser opens to sign in to your Higgsfield account. The director asks before every paid render.',
    target: '[data-testid="hf-disconnected"], [data-testid="hf-connected"], [data-testid="hf-waiting"], [data-testid="hf-missing"], [data-testid="settings-page"]',
    enter: (ctx) => ctx.openSettings('higgsfield'),
  },
  {
    id: 'credits',
    title: 'Your credits, always in view',
    body: 'A green dot means Higgsfield is connected; the number is the credits left on your account.',
    target: '[data-testid="topbar-higgsfield"]',
  },
  {
    id: 'new-project',
    title: 'Start a project',
    body: 'Click New project, give it a name and describe the film in a sentence or two: the story, the length, the look. Add a script or reference images if you have them, and the director takes it from there.',
    target: '[data-testid="shelf-new-project"]',
    enter: (ctx) => { ctx.closeSettings(); ctx.goProjects(); },
  },
  {
    id: 'demo',
    title: 'Meet Harbor Light',
    body: 'A finished 10-second film made in Morpheus Wire: a lighthouse keeper, a harbor at dusk, one line of dialogue. Let us open it and look around.',
    target: `[data-testid="shelf-poster-${DEMO_PROJECT_ID}"]`,
    enter: async (ctx) => {
      ctx.demoReady = await ctx.ensureDemo();
      return ctx.demoReady;
    },
  },
  {
    id: 'chat',
    title: 'Talk to your director',
    body: 'Describe what you want in plain words, the way you would brief a collaborator. The director plans it, asks before each paid step, and does the work.',
    target: '.studio-composer, [data-testid="chat-input"]',
    examples: [
      'Make a 30-second noir short about a courier in the rain.',
      'Give Mara a wool coat and make her older.',
      'Redo the second shot at night.',
      'Render the video clip.',
    ],
    enter: async (ctx) => {
      ctx.demoReady = await ctx.openDemo();
      return ctx.demoReady;
    },
    when: demo,
  },
  {
    id: 'changes',
    title: 'Ask for any change',
    body: 'Not quite right? Just say so. The director updates the story, the look or a single shot, and reports back here. This is the whole conversation that made Harbor Light.',
    target: '[data-testid="director-chat"]',
    when: demo,
  },
  {
    id: 'tabs',
    title: 'Two views of one project',
    body: 'Explore the story and its connected media in Graph Navigator, then edit and render the cut in Video.',
    target: '.phase6-showcase nav',
    when: demo,
  },
  {
    id: 'graph',
    title: 'Graph Navigator',
    body: 'Select a node for source slices and connected media. Use the vertical zoom bar and horizontal story scope to explore without losing your place.',
    target: '.navigator',
    enter: tab('project'),
    when: demo,
  },
  {
    id: 'video',
    title: 'Video: the clips and the cut',
    body: 'Add project media, edit tracks and timing, then save and render your cut locally. Tasks from the project chat appear below the timeline.',
    target: showcasePanel,
    enter: tab('video'),
    when: demo,
  },
  {
    id: 'help',
    title: 'Help is always here',
    body: 'Anytime you need help, click this button to take the tour again.',
    target: '[data-testid="help-button"]',
    enter: (ctx) => { if (ctx.demoReady) ctx.click('[data-testid="showcase-tab-project"]'); },
  },
];

const SEEN_KEY = 'morpheus.tour.v1';

/** Has this person finished or dismissed the tour on this computer? */
export function tourSeen(): boolean {
  try { return localStorage.getItem(SEEN_KEY) === 'done'; } catch { return false; }
}

export function markTourSeen(): void {
  try { localStorage.setItem(SEEN_KEY, 'done'); } catch { /* the tour simply offers itself again */ }
}
