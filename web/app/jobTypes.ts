import type { Strategy } from './agenda'
import type { Assessment } from './Requirements'
import type { Saved } from './FormAnswers'
import type { Report } from './CVReport'
export type Job = {
  saved?: boolean
  id: number
  availability: string
  checked_at?: string
  company: string
  ats: string
  title: string
  location: string
  first_seen_at: string
  published_at: string
  match_score: number | null
  remote_eligible: string | null
  status: string
  analysis: Assessment & {
    narrative_mode?: string
    strategy?: Strategy
    cv_report?: Report
    track?: string
    suggested_track?: string
    band?: string
    geo_evidence?: string
    core_stack_match?: number
    domain_and_systems_match?: number
    seniority_and_scope_fit?: number
    nice_to_have_and_bonus?: number
    summary: string
    red_flags?: string[]
    missing_keywords?: string[]
  }
}
export type Detail = Job & {
  cause?: string
  closed_at?: string
  last_seen?: string
  revision: string
  url: string
  description: string
  notes: string
  answers: Saved[]
  answers_revision: string
  pdf: boolean
  can_open: boolean
}
export type Board = { name: string; ats: string; board_token: string; active: boolean }
