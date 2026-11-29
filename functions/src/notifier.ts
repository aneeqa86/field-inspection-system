// Notifier abstraction. NOTIFIER=log (default) | teams | email. A failed notification is logged and never fails
// the webhook: the work order already exists, the message is a courtesy. No service is signed up for by this project.
import type { Config } from './config.js'
import type { FetchLike } from './arcgis.js'
import type { Logger } from './log.js'

export interface WorkOrderEvent {
  workOrderId: string
  inspectionId: string
  assetId: string
  assetType: string
  priority: string
  score: number
  result: string
  defects: string[]
  dueOn: number
  demo: boolean
}

export interface Notifier {
  kind: string
  notify: (e: WorkOrderEvent) => Promise<void>
}

export function summary (e: WorkOrderEvent): { title: string, text: string } {
  const tag = e.demo ? '[DEMO] ' : ''
  return {
    title: `${tag}${e.priority} work order ${e.workOrderId} for ${e.assetId}`,
    text: `${e.assetType} ${e.assetId}: condition ${e.score}/5, ${e.result}. Defects: ${e.defects.join(', ') || 'none'}. ` +
      `Due ${new Date(e.dueOn).toISOString().slice(0, 10)}. From inspection ${e.inspectionId}. Demo data.`
  }
}

export class LogNotifier implements Notifier {
  kind = 'log'
  constructor (private readonly log: Logger) {}
  async notify (e: WorkOrderEvent): Promise<void> {
    this.log.info('notification', { channel: 'log', ...summary(e) })
  }
}

/** Teams incoming webhook or Workflows webhook URL. Both accept a message with an Adaptive Card attachment. */
export class TeamsNotifier implements Notifier {
  kind = 'teams'
  constructor (private readonly url: string, private readonly fetchFn: FetchLike) {}

  static body (e: WorkOrderEvent): unknown {
    const s = summary(e)
    return {
      type: 'message',
      attachments: [{
        contentType: 'application/vnd.microsoft.card.adaptive',
        content: {
          $schema: 'http://adaptivecards.io/schemas/adaptive-card.json', type: 'AdaptiveCard', version: '1.4',
          body: [
            { type: 'TextBlock', size: 'Medium', weight: 'Bolder', text: s.title, wrap: true },
            { type: 'TextBlock', text: s.text, wrap: true },
            { type: 'FactSet', facts: [
              { title: 'Priority', value: e.priority }, { title: 'Asset', value: e.assetId },
              { title: 'Score', value: `${e.score}/5` }, { title: 'Due', value: new Date(e.dueOn).toISOString().slice(0, 10) }
            ] }
          ]
        }
      }]
    }
  }

  async notify (e: WorkOrderEvent): Promise<void> {
    const res = await this.fetchFn(this.url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(TeamsNotifier.body(e)) })
    if (!res.ok) throw new Error(`Teams webhook HTTP ${res.status}`)
  }
}

export class EmailNotifier implements Notifier {
  kind = 'email'
  constructor (private readonly cfg: NonNullable<Config['email']>, private readonly fetchFn: FetchLike) {}

  request (e: WorkOrderEvent): { url: string, init: RequestInit } {
    const s = summary(e)
    const to = this.cfg.to.split(',').map(x => x.trim()).filter(Boolean)
    if (this.cfg.provider === 'resend') {
      return { url: 'https://api.resend.com/emails', init: {
        method: 'POST', headers: { authorization: `Bearer ${this.cfg.apiKey}`, 'content-type': 'application/json' },
        body: JSON.stringify({ from: this.cfg.from, to, subject: s.title, text: s.text })
      } }
    }
    return { url: 'https://api.sendgrid.com/v3/mail/send', init: {
      method: 'POST', headers: { authorization: `Bearer ${this.cfg.apiKey}`, 'content-type': 'application/json' },
      body: JSON.stringify({ personalizations: [{ to: to.map(email => ({ email })) }], from: { email: this.cfg.from }, subject: s.title,
        content: [{ type: 'text/plain', value: s.text }] })
    } }
  }

  async notify (e: WorkOrderEvent): Promise<void> {
    const { url, init } = this.request(e)
    const res = await this.fetchFn(url, init)
    if (!res.ok) throw new Error(`${this.cfg.provider} HTTP ${res.status}`)
  }
}

export function selectNotifier (cfg: Pick<Config, 'notifier' | 'teamsWebhookUrl' | 'email'>, fetchFn: FetchLike, log: Logger): Notifier {
  if (cfg.notifier === 'teams' && cfg.teamsWebhookUrl) return new TeamsNotifier(cfg.teamsWebhookUrl, fetchFn)
  if (cfg.notifier === 'email' && cfg.email) return new EmailNotifier(cfg.email, fetchFn)
  return new LogNotifier(log)
}

/** Notify without ever throwing. */
export async function notifySafely (n: Notifier, e: WorkOrderEvent, log: Logger): Promise<boolean> {
  try {
    await n.notify(e)
    return true
  } catch (err) {
    log.warn('notification failed (work order is saved)', { channel: n.kind, error: String(err), workOrderId: e.workOrderId })
    return false
  }
}
