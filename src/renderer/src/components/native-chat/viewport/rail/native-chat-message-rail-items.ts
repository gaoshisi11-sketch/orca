// Index loaded prompts by virtualizer slots; older outline prompts have no slot until paging loads them.

import {
  isPersonWrittenNativeChatMessage,
  nativeChatTurnReplyPreviews,
  nativeChatUserMessagePreview
} from '../../../../../../shared/agent-session/view/messages/agent-session-conversation-outline'
import { AGENT_SESSION_FORKED_FROM_PRESENTATION } from '../../../../../../shared/agent-session/lifecycle/records/agent-session-fork'
import type { NativeChatMessage } from '../../../../../../shared/native-chat/native-chat-types'
import type { NativeChatTranscriptSlot } from '../../conversation/slots/native-chat-transcript-slots'

/** The rail never draws more ticks than this; a longer thread is sampled and listed. */
export const NATIVE_CHAT_RAIL_MAX_TICKS = 20

/** Each tick's hit height: 4.5px padding either side of a 2px mark. */
export const NATIVE_CHAT_RAIL_TICK_PITCH_PX = 11
const NATIVE_CHAT_RAIL_MIN_TICKS = 3
/** The rail is centered in the list, so this share leaves room above and below it before the composer. */
const NATIVE_CHAT_RAIL_MAX_HEIGHT_SHARE = 0.7

/** Ticks that fit within 70% of the list pane's height, capped at the long-thread maximum. */
export function nativeChatRailTickCapacity(listHeight: number): number {
  const fit = Math.floor(
    (listHeight * NATIVE_CHAT_RAIL_MAX_HEIGHT_SHARE) / NATIVE_CHAT_RAIL_TICK_PITCH_PX
  )
  return Math.min(NATIVE_CHAT_RAIL_MAX_TICKS, Math.max(NATIVE_CHAT_RAIL_MIN_TICKS, fit))
}

export type NativeChatRailItem = {
  id: string
  /** Virtualizer slot index, or null for unloaded outline-only history. */
  slotIndex: number | null
  /** Preview prose, whitespace collapsed. Empty when the message is images only. */
  text: string
  hasImages: boolean
  /** When it was sent; null when the source has no time. */
  timestamp: number | null
  /** The host's preview of the agent's reply, on an outline item only. */
  reply?: string
  /** On an outline item that did not open its turn: the message that did. */
  turnKey?: string
  /** In a forked chat: 'parent' for inherited prompts before the fork divider, 'fork' for new prompts after it. */
  forkSegment?: 'parent' | 'fork'
  /** Marked important by the user: renders yellow in the rail regardless of fork shape. */
  important?: boolean
  /** User-assigned category tags for organizing historical Q&As. */
  tags?: readonly string[]
}

/** A user message older than the loaded window, oldest first. */
export type NativeChatRailOutlineEntry = NativeChatRailItem & { slotIndex: null }

/** Read turn rows before folding so hidden activity still supplies reply previews. */
export type NativeChatRailTurnRows = {
  messages: readonly NativeChatMessage[]
  turnKeys: readonly (string | undefined)[]
}

/** The previewed turn's rows, found on the rows as last saved: ids and turns don't move as text
 *  streams, so only the preview's text needs the newest rows. */
export type NativeChatRailPreviewTurn = {
  turnKey: string | undefined
  /** Every row of the turn, in order; another scope's note can sit between them. */
  rows: readonly number[]
  hostReply: string
}

export function nativeChatRailPreviewTurn(
  { messages, turnKeys }: NativeChatRailTurnRows,
  items: readonly NativeChatRailItem[],
  id: string
): NativeChatRailPreviewTurn {
  const row = messages.findIndex((message) => message.id === id)
  const item = items.find((candidate) => candidate.id === id)
  const turnKey = row === -1 ? (item?.turnKey ?? id) : turnKeys[row]
  const rows: number[] = []
  if (turnKey !== undefined) {
    turnKeys.forEach((key, index) => {
      if (key === turnKey) {
        rows.push(index)
      }
    })
  }
  return { turnKey, rows, hostReply: item?.reply ?? '' }
}

/** The turn's reply from the newest rows, read only within the turn. */
export function nativeChatRailTurnReply(
  rows: NativeChatRailTurnRows,
  turn: NativeChatRailPreviewTurn
): string {
  const { turnKey } = turn
  const loaded =
    turnKey === undefined || turn.rows.length === 0
      ? undefined
      : nativeChatTurnReplyPreviews(
          turn.rows.map((index) => rows.messages[index]!),
          turn.rows.map(() => turnKey),
          turnKey
        ).get(turnKey)
  return loaded ?? turn.hostReply
}

function findForkDividerSlotIndex(slots: readonly NativeChatTranscriptSlot[]): number {
  for (let slotIndex = 0; slotIndex < slots.length; slotIndex++) {
    const slot = slots[slotIndex]!
    if (slot.kind !== 'message' || slot.message.role !== 'system') {
      continue
    }
    for (const block of slot.message.blocks) {
      if (
        block.type === 'text' &&
        block.presentation === AGENT_SESSION_FORKED_FROM_PRESENTATION &&
        block.forkedFrom !== undefined
      ) {
        return slotIndex
      }
    }
  }
  return -1
}

export function hasNativeChatForkDividerSlot(slots: readonly NativeChatTranscriptSlot[]): boolean {
  return findForkDividerSlotIndex(slots) !== -1
}

export function buildNativeChatRailItems(
  slots: readonly NativeChatTranscriptSlot[],
  previous: readonly NativeChatRailItem[] = [],
  defaultForkSegment?: 'parent' | 'fork'
): readonly NativeChatRailItem[] {
  const forkDividerSlotIndex = findForkDividerSlotIndex(slots)
  const items: NativeChatRailItem[] = []
  for (let slotIndex = 0; slotIndex < slots.length; slotIndex++) {
    const slot = slots[slotIndex]!
    if (slot.kind !== 'message') {
      continue
    }
    const forkSegment: 'parent' | 'fork' | undefined =
      forkDividerSlotIndex !== -1
        ? slotIndex < forkDividerSlotIndex
          ? 'parent'
          : 'fork'
        : defaultForkSegment
    const updates = slot.updates
    for (let index = 0; index < (updates?.length ?? 1); index++) {
      const message = updates ? updates[index]! : slot.message
      // Exclude withdrawn sends.
      if (!isPersonWrittenNativeChatMessage(message) || message.stoppedBeforeStart === true) {
        continue
      }
      const preview = nativeChatUserMessagePreview(message)
      const hasImages = preview.imageCount > 0
      const prior = previous[items.length]
      items.push(
        prior?.id === message.id &&
          prior.slotIndex === slotIndex &&
          prior.text === preview.text &&
          prior.hasImages === hasImages &&
          prior.timestamp === message.timestamp &&
          prior.forkSegment === forkSegment
          ? prior
          : {
              id: message.id,
              slotIndex,
              text: preview.text,
              hasImages,
              timestamp: message.timestamp,
              ...(forkSegment !== undefined ? { forkSegment } : {})
            }
      )
    }
  }
  return items.length === previous.length && items.every((item, index) => item === previous[index])
    ? previous
    : items
}

/** Merge outline then loaded items, replacing outline copies with jump-capable slot identities. */
export function mergeNativeChatRailOutline(
  outline: readonly NativeChatRailOutlineEntry[] | null,
  loaded: readonly NativeChatRailItem[],
  unloadedDefaultForkSegment?: 'parent' | 'fork'
): readonly NativeChatRailItem[] {
  if (!outline || outline.length === 0) {
    return loaded
  }
  const loadedIds = new Set(loaded.map((item) => item.id))
  const fallbackSegment =
    unloadedDefaultForkSegment ?? (loaded[0]?.forkSegment === 'parent' ? 'parent' : undefined)
  const unloaded = outline
    .filter((entry) => !loadedIds.has(entry.id))
    .map((entry) =>
      fallbackSegment !== undefined && entry.forkSegment === undefined
        ? { ...entry, forkSegment: fallbackSegment }
        : entry
    )
  return unloaded.length === 0 ? loaded : [...unloaded, ...loaded]
}

/** Overlay persisted Q&A importance and category tags onto rail items without rebuilding unchanged entries. */
export function applyNativeChatRailQaTags(
  items: readonly NativeChatRailItem[],
  qaTags: Readonly<Record<string, { important: boolean; tags: readonly string[] }>>
): readonly NativeChatRailItem[] {
  let changed = false
  const next = items.map((item) => {
    const record = qaTags[item.id]
    const important = record?.important === true ? true : undefined
    const tags = record && record.tags.length > 0 ? record.tags : undefined
    if (item.important === important && item.tags === tags) {
      return item
    }
    changed = true
    return {
      ...item,
      ...(important ? { important } : { important: undefined }),
      ...(tags ? { tags } : { tags: undefined })
    }
  })
  return changed ? next : items
}

/** Sample evenly while keeping both ends, the active tick and every focused/previewed tick. */
export function selectNativeChatRailTicks({
  items,
  keepIds = [],
  maxTicks = NATIVE_CHAT_RAIL_MAX_TICKS
}: {
  items: readonly NativeChatRailItem[]
  keepIds?: readonly (string | null)[]
  maxTicks?: number
}): readonly NativeChatRailItem[] {
  if (items.length <= maxTicks) {
    return items
  }

  const maxIndex = items.length - 1
  const sampled = new Set<number>()
  for (let slot = 0; slot < maxTicks; slot += 1) {
    sampled.add(Math.round((slot * maxIndex) / (maxTicks - 1)))
  }

  const kept = new Set<number>([0, maxIndex])
  for (const id of keepIds) {
    const index = id === null ? -1 : items.findIndex((item) => item.id === id)
    if (index >= 0) {
      kept.add(index)
    }
  }
  for (const keep of kept) {
    if (sampled.has(keep)) {
      continue
    }
    sampled.add(keep)
    // Evict only unkept interior neighbors so sampling cannot imply a false thread start/end.
    let evict: number | null = null
    let evictDistance = Number.POSITIVE_INFINITY
    for (const index of sampled) {
      const distance = Math.abs(index - keep)
      if (!kept.has(index) && distance < evictDistance) {
        evict = index
        evictDistance = distance
      }
    }
    if (evict !== null) {
      sampled.delete(evict)
    }
  }

  const ordered: NativeChatRailItem[] = []
  for (const index of Array.from(sampled).sort((left, right) => left - right)) {
    const item = items[index]
    if (item) {
      ordered.push(item)
    }
  }
  return ordered
}
