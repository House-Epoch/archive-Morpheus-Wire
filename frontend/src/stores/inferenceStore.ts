import { create } from 'zustand'

interface StreamingField {
  path: string
  value: string
  complete: boolean
}

interface InferenceState {
  isInferring: boolean
  inferenceType: 'field' | 'section' | 'all' | null
  currentTab: number | null
  currentField: string | null
  streamedFields: Record<string, StreamingField>
  error: string | null
  
  startInference: (type: 'field' | 'section' | 'all', tab?: number) => void
  updateStreamedField: (field: StreamingField) => void
  setCurrentField: (path: string | null) => void
  completeInference: () => void
  setError: (error: string | null) => void
  reset: () => void
}

export const useInferenceStore = create<InferenceState>((set) => ({
  isInferring: false,
  inferenceType: null,
  currentTab: null,
  currentField: null,
  streamedFields: {},
  error: null,
  
  startInference: (type, tab) => set({
    isInferring: true,
    inferenceType: type,
    currentTab: tab ?? null,
    currentField: null,
    streamedFields: {},
    error: null
  }),
  
  updateStreamedField: (field) => set((state) => ({
    streamedFields: {
      ...state.streamedFields,
      [field.path]: field
    }
  })),
  
  setCurrentField: (path) => set({ currentField: path }),
  
  completeInference: () => set({
    isInferring: false,
    currentField: null
  }),
  
  setError: (error) => set({ error, isInferring: false }),
  
  reset: () => set({
    isInferring: false,
    inferenceType: null,
    currentTab: null,
    currentField: null,
    streamedFields: {},
    error: null
  })
}))

