import { Plugin, PluginKey, type EditorState } from 'prosemirror-state'
import type { EditorView } from 'prosemirror-view'
import { analyzeTaggerScene } from '../../lib/api'
import {
  extractSceneMappings,
  sceneOffsetToDocPos,
} from './scene-doc'
import { buildBeatDecorations, type BeatDecoration } from './beat-decorations'

interface TaggerPluginState {
  beats: BeatDecoration[]
  charsSinceLastRun: number
  analyzing: boolean
  lastAnalysisAt: number
  manualRunNonce: number
}

interface TaggerConfig {
  apiUrl: string
  projectId: string
  fallbackSceneId?: string
  onBeatsUpdated?: (beats: BeatDecoration[]) => void
  onSceneBoundary?: (position: number, reason: string) => void
}

export const taggerPluginKey = new PluginKey<TaggerPluginState>('tagger')

const CHAR_THRESHOLD = 200
const IDLE_TIMEOUT_MS = 2000
const MIN_TEXT_LENGTH = 10

export function createTaggerPlugin(config: TaggerConfig): Plugin<TaggerPluginState> {
  let idleTimer: ReturnType<typeof setTimeout> | null = null
  let abortController: AbortController | null = null

  const setPluginState = (view: EditorView, nextState: TaggerPluginState) => {
    view.dispatch(view.state.tr.setMeta(taggerPluginKey, nextState))
  }

  const triggerAnalysis = async (view: EditorView) => {
    const state = taggerPluginKey.getState(view.state)
    if (!state || state.analyzing) return

    const scenes = extractSceneMappings(view.state.doc, config.fallbackSceneId)
      .filter((scene) => scene.sceneId && scene.prose.trim().length >= MIN_TEXT_LENGTH)

    if (scenes.length === 0) {
      setPluginState(view, {
        ...state,
        analyzing: false,
        charsSinceLastRun: 0,
        lastAnalysisAt: Date.now(),
      })
      config.onBeatsUpdated?.([])
      return
    }

    setPluginState(view, {
      ...state,
      analyzing: true,
      charsSinceLastRun: 0,
      lastAnalysisAt: Date.now(),
    })

    if (abortController) abortController.abort()
    abortController = new AbortController()

    try {
      const settled = await Promise.allSettled(
        scenes.map(async (scene) => ({
          scene,
          result: await analyzeTaggerScene(
            {
              projectId: config.projectId,
              sceneId: scene.sceneId,
              text: scene.prose,
              offset: 0,
              currentLocationId: scene.locationId,
            },
            abortController?.signal,
          ),
        })),
      )

      const beats: BeatDecoration[] = []

      for (const outcome of settled) {
        if (outcome.status !== 'fulfilled') {
          const reason = outcome.reason
          if (!(reason instanceof Error && reason.name === 'AbortError')) {
            console.error('[Tagger Plugin] Analysis error:', reason)
          }
          continue
        }

        const { scene, result } = outcome.value
        for (const ir of result.ir_records || []) {
          const startOffset = ir.prose_span?.start ?? 0
          const endOffset = ir.prose_span?.end ?? startOffset
          const from = sceneOffsetToDocPos(scene, startOffset)
          const to = Math.max(from + 1, sceneOffsetToDocPos(scene, endOffset, true))

          beats.push({
            beatId: ir.beat_id ?? `${scene.sceneId}:${startOffset}:${endOffset}`,
            sceneId: scene.sceneId,
            type: ir.type ?? 'action',
            from,
            to,
            confidence: ir.item?.confidence ?? 0,
            itemName: ir.item?.name ?? '',
            verb: ir.verb_hint ?? '',
            objectText: ir.object?.text,
            isConfirmed: false,
          })
        }

        for (const boundary of result.scene_boundaries || []) {
          config.onSceneBoundary?.(sceneOffsetToDocPos(scene, boundary.position), boundary.reason)
        }
      }

      const currentState = taggerPluginKey.getState(view.state)
      if (currentState) {
        setPluginState(view, {
          ...currentState,
          beats,
          analyzing: false,
          lastAnalysisAt: Date.now(),
        })
      }

      config.onBeatsUpdated?.(beats)
    } catch (err) {
      if (!(err instanceof Error && err.name === 'AbortError')) {
        console.error('[Tagger Plugin] Analysis error:', err)
      }

      const currentState = taggerPluginKey.getState(view.state)
      if (currentState) {
        setPluginState(view, {
          ...currentState,
          analyzing: false,
          lastAnalysisAt: Date.now(),
        })
      }
    }
  }

  const resetIdleTimer = (view: EditorView) => {
    if (idleTimer) clearTimeout(idleTimer)
    idleTimer = setTimeout(() => {
      void triggerAnalysis(view)
    }, IDLE_TIMEOUT_MS)
  }

  return new Plugin<TaggerPluginState>({
    key: taggerPluginKey,

    state: {
      init(): TaggerPluginState {
        return {
          beats: [],
          charsSinceLastRun: 0,
          analyzing: false,
          lastAnalysisAt: 0,
          manualRunNonce: 0,
        }
      },

      apply(tr, value): TaggerPluginState {
        const meta = tr.getMeta(taggerPluginKey) as TaggerPluginState | undefined
        if (meta) return meta

        if (tr.docChanged) {
          let charsAdded = 0
          tr.steps.forEach(() => { charsAdded += 1 })

          return {
            ...value,
            charsSinceLastRun: value.charsSinceLastRun + charsAdded,
          }
        }

        return value
      },
    },

    props: {
      decorations(state: EditorState) {
        const pluginState = taggerPluginKey.getState(state)
        if (!pluginState || pluginState.beats.length === 0) {
          return null
        }
        return buildBeatDecorations(state, pluginState.beats)
      },
    },

    view(view: EditorView) {
      return {
        update(view: EditorView, prevState: EditorState) {
          const state = taggerPluginKey.getState(view.state)
          const prevPluginState = taggerPluginKey.getState(prevState)
          if (!state) return

          if (state.manualRunNonce !== prevPluginState?.manualRunNonce) {
            void triggerAnalysis(view)
            return
          }

          if (!view.state.doc.eq(prevState.doc)) {
            resetIdleTimer(view)

            if (state.charsSinceLastRun >= CHAR_THRESHOLD) {
              void triggerAnalysis(view)
            }

            const lastChar = view.state.doc.textBetween(
              Math.max(0, view.state.selection.from - 1),
              view.state.selection.from,
            )
            if (lastChar === '\n') {
              void triggerAnalysis(view)
            }
          }
        },

        destroy() {
          if (idleTimer) clearTimeout(idleTimer)
          if (abortController) abortController.abort()
        },
      }
    },
  })
}

export function triggerManualAnalysis(view: EditorView): void {
  const state = taggerPluginKey.getState(view.state)
  if (!state) return

  view.dispatch(view.state.tr.setMeta(taggerPluginKey, {
    ...state,
    manualRunNonce: state.manualRunNonce + 1,
  }))
}
