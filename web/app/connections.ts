import type { Position } from './Positioning'
import type { RequestFn as ApiRequestFn } from './api'
export const channels: Record<string, string> = {
  unknown: 'Sin registrar',
  direct: 'Postulación directa',
  referral: 'Referencia interna',
  recruiter: 'Reclutador',
  linkedin: 'LinkedIn',
  community: 'Comunidad',
  inbound: 'Contacto entrante',
  event: 'Evento',
  open_source: 'Código abierto',
  other: 'Otro',
}
export const referrals: Record<string, string> = {
  none: 'Sin referencia',
  requested: 'Solicitada',
  confirmed: 'Confirmada',
  declined: 'Declinada',
}
export const kinds: Record<string, string> = {
  recruiter: 'Reclutador',
  peer: 'Colega',
  manager: 'Responsable de equipo',
  other: 'Otro',
}
export const interactions: Record<string, string> = {
  conversation: 'Conversación',
  outreach: 'Primer contacto',
  response: 'Respuesta',
  meeting: 'Reunión',
  followup: 'Seguimiento',
  completed: 'Acción completada',
}
export type Contact = {
  id: number
  alias: string
  company: string
  role: string
  kind: string
  revision: number
  next_action: string
  due: string | null
}
export type Link = {
  job_id: number
  channel: string
  contact_id: number | null
  referral: string
  revision: number
}
export type Role = {
  analysis?: { cv_report?: { positioning?: Position } }
  id: number
  company: string
  title: string
  status: string
}
export type RequestFn = ApiRequestFn

export function draft(c: Contact, role: Role | undefined, style: string, en: boolean, proof: string) {
  const company = role?.company || c.company
  const target = role
    ? (en ? 'the ' + role.title + ' role at ' : 'la vacante de ' + role.title + ' en ') + company
    : company
  const intro = en ? 'Hi ' + c.alias + ',' : 'Hola, ' + c.alias + '.'
  const message: Record<string, string> = en
    ? {
        intro: 'I’m interested in ' + target + '. What does the team look for when evaluating candidates?',
        referral:
          'I’m considering applying to ' +
          target +
          '. Would you be open to reviewing my fit and, if appropriate, referring me? No pressure at all.',
        followup:
          'I wanted to follow up about ' + target + '. Is there any additional information I can share?',
        thanks: 'Thank you for your time and guidance about ' + target + '. I appreciate your help.',
      }
    : {
        intro: 'Me interesa ' + target + '. ¿Qué suele valorar el equipo al evaluar candidaturas?',
        referral:
          'Estoy considerando postularme a ' +
          target +
          '. ¿Podrías comentar si mi perfil encaja y, si lo ves adecuado, recomendarme? Entiendo si no es posible.',
        followup:
          'Quería retomar nuestra conversación sobre ' +
          target +
          '. ¿Hay alguna información adicional que pueda compartir?',
        thanks: 'Gracias por tu tiempo y orientación sobre ' + target + '. Aprecio mucho tu ayuda.',
      }
  const pitch = role?.analysis?.cv_report?.positioning
  const context = pitch && ['intro', 'referral'].includes(style) ? (en ? pitch.pitch_en : pitch.pitch_es) : ''
  return [intro, proof.trim() || context, message[style]].filter(Boolean).join(' ')
}
