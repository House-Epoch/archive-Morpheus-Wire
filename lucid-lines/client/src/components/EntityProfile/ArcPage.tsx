/**
 * ENTITY PROFILE — Page 2: Arc
 * Character-scoped Chronograph showing this character's personal narrative
 * thread across the story. Same Chronograph mechanics but scoped to one character.
 */

import React from 'react';
import { TrendingUp, MapPin, MessageCircle, Swords, Heart } from 'lucide-react';

interface ArcEvent {
  id: string;
  sceneId: string;
  sceneTitle: string;
  episodeTitle: string;
  beatType: string;
  verb: string;
  description: string;
  objectName?: string;
  timeOfDay?: string;
  location?: string;
  ordinal: number;
}

interface ArcPageProps {
  entityId: string;
  entityName: string;
  events: ArcEvent[];
}

const BEAT_TYPE_ICONS: Record<string, React.ReactNode> = {
  action: <Swords className="w-3 h-3" />,
  dialogue: <MessageCircle className="w-3 h-3" />,
  relation: <Heart className="w-3 h-3" />,
  state: <TrendingUp className="w-3 h-3" />,
  setting: <MapPin className="w-3 h-3" />,
};

const BEAT_TYPE_COLORS: Record<string, string> = {
  action: 'border-blue-500/40 bg-blue-500/5',
  dialogue: 'border-green-500/40 bg-green-500/5',
  relation: 'border-purple-500/40 bg-purple-500/5',
  state: 'border-red-500/40 bg-red-500/5',
  setting: 'border-amber-500/40 bg-amber-500/5',
};

export default function ArcPage({ entityId, entityName, events }: ArcPageProps) {
  // Group events by episode
  const byEpisode: Record<string, ArcEvent[]> = {};
  for (const event of events) {
    const key = event.episodeTitle || 'Unknown';
    if (!byEpisode[key]) byEpisode[key] = [];
    byEpisode[key].push(event);
  }

  return (
    <div className="p-4 space-y-6">
      <div className="flex items-center gap-2 mb-4">
        <TrendingUp className="w-4 h-4 text-purple-400" />
        <h3 className="text-sm font-medium text-slate-200">{entityName}'s Arc</h3>
        <span className="text-xs text-slate-500 ml-auto">{events.length} events</span>
      </div>

      {events.length === 0 ? (
        <div className="text-center py-12 text-slate-600 text-sm">
          No arc events yet. Write scenes with this character to build their arc.
        </div>
      ) : (
        <div className="relative">
          {/* Timeline line */}
          <div className="absolute left-4 top-0 bottom-0 w-px bg-slate-800" />

          {Object.entries(byEpisode).map(([episode, episodeEvents]) => (
            <div key={episode} className="mb-6">
              <h4 className="text-xs text-slate-500 font-medium uppercase tracking-wider ml-10 mb-2">
                {episode}
              </h4>
              {episodeEvents.map((event, idx) => (
                <div key={event.id} className="relative flex items-start gap-3 mb-2 ml-1">
                  {/* Timeline dot */}
                  <div className={`relative z-10 w-6 h-6 rounded-full border-2 flex items-center justify-center ${
                    BEAT_TYPE_COLORS[event.beatType] || 'border-slate-700 bg-slate-800'
                  }`}>
                    {BEAT_TYPE_ICONS[event.beatType]}
                  </div>

                  {/* Event card */}
                  <div className={`flex-1 border rounded-lg px-3 py-2 ${
                    BEAT_TYPE_COLORS[event.beatType] || 'border-slate-800 bg-slate-900'
                  }`}>
                    <div className="flex items-center gap-2 mb-0.5">
                      <span className="text-xs font-medium text-slate-300">
                        {event.verb}
                        {event.objectName && <span className="text-slate-400"> {event.objectName}</span>}
                      </span>
                      {event.location && (
                        <span className="text-[10px] text-slate-600">
                          <MapPin className="w-2.5 h-2.5 inline mr-0.5" />{event.location}
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-slate-400">{event.description}</p>
                    <p className="text-[10px] text-slate-600 mt-0.5">{event.sceneTitle}</p>
                  </div>
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
