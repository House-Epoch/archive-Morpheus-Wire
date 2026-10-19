"use client"

import { useState, useEffect, useRef } from "react"
import { Entity } from "@/types/entity"
import { generateProposals, selectAndSynthesize, getProposals } from "@/lib/api/proposals"
import { getEntityWithFields } from "@/lib/api/entities"
import { ProposalSet, Proposal } from "@/types/proposal"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { LoadingSpinner } from "@/components/shared/LoadingSpinner"
import { ProposalCard } from "./ProposalCard"

interface FoundationPanelProps {
  entity: Entity
  onComplete: () => void
}

export function FoundationPanel({ entity, onComplete }: FoundationPanelProps) {
  const [step, setStep] = useState<"loading" | "guidance" | "proposals" | "processing">("loading")
  const [guidance, setGuidance] = useState("")
  const [proposals, setProposals] = useState<ProposalSet | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const pollIntervalRef = useRef<NodeJS.Timeout | null>(null)

  // Check for pre-generated proposals on mount
  useEffect(() => {
    checkForProposals()
    return () => {
      if (pollIntervalRef.current) {
        clearInterval(pollIntervalRef.current)
      }
    }
  }, [entity.id])

  const checkForProposals = async () => {
    // If proposals are being generated in background, poll for them
    if (entity.proposal_status === "generating") {
      setStep("loading")
      startPolling()
      return
    }

    // Check if proposals already exist
    try {
      const existing = await getProposals(entity.id)
      if (existing && existing.proposals.length > 0) {
        setProposals(existing)
        setStep("proposals")
        return
      }
    } catch {
      // No existing proposals, that's fine
    }

    // If proposal generation failed or no proposals, show guidance
    setStep("guidance")
  }

  const startPolling = () => {
    if (pollIntervalRef.current) return

    pollIntervalRef.current = setInterval(async () => {
      try {
        // Check entity status
        const updatedEntity = await getEntityWithFields(entity.id)

        if (updatedEntity.proposal_status === "ready") {
          // Proposals are ready, fetch them
          const existing = await getProposals(entity.id)
          if (existing && existing.proposals.length > 0) {
            setProposals(existing)
            setStep("proposals")
            if (pollIntervalRef.current) {
              clearInterval(pollIntervalRef.current)
              pollIntervalRef.current = null
            }
          }
        } else if (updatedEntity.proposal_status === "failed") {
          // Generation failed, show guidance
          setStep("guidance")
          if (pollIntervalRef.current) {
            clearInterval(pollIntervalRef.current)
            pollIntervalRef.current = null
          }
        }
      } catch (err) {
        console.error("Error polling for proposals:", err)
      }
    }, 2000) // Poll every 2 seconds
  }

  const handleGenerate = async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await generateProposals(entity.id, guidance || undefined)
      setProposals(result)
      setStep("proposals")
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate proposals")
    } finally {
      setLoading(false)
    }
  }

  const handleSelect = async (proposalId: string) => {
    setSelectedId(proposalId)
    setStep("processing")
    setLoading(true)
    try {
      await selectAndSynthesize(entity.id, {
        proposal_set_id: proposals!.id,
        selected_id: proposalId,
        selection_type: "select"
      })
      onComplete()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to apply selection")
      setStep("proposals")
    } finally {
      setLoading(false)
    }
  }

  return (
    <Card className="mb-6 border-primary">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          🎯 Foundation Required
        </CardTitle>
        <CardDescription>
          Before building detailed profiles, we need to establish the core identity of {entity.name}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {step === "loading" && (
          <div className="flex flex-col items-center py-8">
            <LoadingSpinner size="lg" />
            <p className="mt-4 text-muted-foreground">
              {entity.proposal_status === "generating"
                ? "Generating proposals in background..."
                : "Loading proposals..."}
            </p>
          </div>
        )}

        {step === "guidance" && (
          <div className="space-y-4">
            <div>
              <p className="text-sm text-muted-foreground mb-2">
                Optionally provide guidance for the AI to consider when generating proposals:
              </p>
              <Textarea
                placeholder="e.g., Make them more mysterious, emphasize their tragic backstory..."
                value={guidance}
                onChange={(e) => setGuidance(e.target.value)}
                className="min-h-[100px]"
              />
            </div>
            {error && <p className="text-sm text-destructive">{error}</p>}
            <Button onClick={handleGenerate} disabled={loading}>
              {loading ? <><LoadingSpinner size="sm" className="mr-2" /> Generating...</> : "Generate Proposals"}
            </Button>
          </div>
        )}

        {step === "proposals" && proposals && (
          <div className="space-y-4">
            <p className="text-sm text-muted-foreground">
              Choose the foundation that best fits your vision for {entity.name}:
            </p>
            <div className="grid gap-4 md:grid-cols-3">
              {proposals.proposals.map((proposal) => (
                <ProposalCard
                  key={proposal.id}
                  proposal={proposal}
                  selected={selectedId === proposal.id}
                  onSelect={() => handleSelect(proposal.id)}
                  disabled={loading}
                />
              ))}
            </div>
            {error && <p className="text-sm text-destructive">{error}</p>}
            <Button variant="outline" onClick={() => setStep("guidance")}>
              ← Back to Guidance
            </Button>
          </div>
        )}

        {step === "processing" && (
          <div className="flex flex-col items-center py-8">
            <LoadingSpinner size="lg" />
            <p className="mt-4 text-muted-foreground">Synthesizing foundation...</p>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

