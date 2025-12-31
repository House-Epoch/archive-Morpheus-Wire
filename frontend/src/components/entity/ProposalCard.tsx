"use client"

import { Proposal } from "@/types/proposal"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

interface ProposalCardProps {
  proposal: Proposal
  selected: boolean
  onSelect: () => void
  disabled?: boolean
}

export function ProposalCard({ proposal, selected, onSelect, disabled }: ProposalCardProps) {
  return (
    <Card className={cn(
      "transition-all cursor-pointer hover:border-primary",
      selected && "border-primary ring-2 ring-primary"
    )}>
      <CardHeader className="pb-2">
        <CardTitle className="text-lg flex items-center justify-between">
          Option {proposal.id}
          {selected && <span className="text-primary text-sm">Selected</span>}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="space-y-2 max-h-48 overflow-y-auto">
          {Object.entries(proposal.fields).map(([key, value]) => (
            <div key={key}>
              <p className="text-xs text-muted-foreground capitalize">{key.replace(/_/g, ' ')}</p>
              <p className="text-sm">{value}</p>
            </div>
          ))}
        </div>
        
        {proposal.reasoning && (
          <div className="pt-2 border-t">
            <p className="text-xs text-muted-foreground">Reasoning</p>
            <p className="text-sm italic">{proposal.reasoning}</p>
          </div>
        )}

        {proposal.style_notes && (
          <div>
            <p className="text-xs text-muted-foreground">Style Notes</p>
            <p className="text-sm italic">{proposal.style_notes}</p>
          </div>
        )}

        <Button 
          onClick={onSelect} 
          disabled={disabled}
          className="w-full"
          variant={selected ? "default" : "outline"}
        >
          {selected ? "Selected" : "Select This Option"}
        </Button>
      </CardContent>
    </Card>
  )
}

