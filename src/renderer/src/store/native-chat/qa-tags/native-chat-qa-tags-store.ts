import { useSyncExternalStore } from 'react'

export type NativeChatQaTagRecord = {
  important: boolean
  tags: readonly string[]
  updatedAt: number
}

export type NativeChatQaTagsMap = Readonly<Record<string, NativeChatQaTagRecord>>

const STORAGE_KEY = 'orca:native-chat-qa-tags:v1'
const MAX_TAG_LENGTH = 32
const MAX_TAGS_PER_MESSAGE = 12
const EMPTY_MAP: NativeChatQaTagsMap = Object.freeze({})

let cachedRaw: string | null | undefined
let cachedSnapshot: NativeChatQaTagsMap = EMPTY_MAP
let cachedKnownTags: readonly string[] = []
const listeners = new Set<() => void>()
let storageListenerAttached = false

function normalizeTag(raw: string): string | null {
  const trimmed = raw.trim().replace(/\s+/g, ' ').slice(0, MAX_TAG_LENGTH).trim()
  return trimmed.length > 0 ? trimmed : null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function parseSnapshot(raw: string | null): NativeChatQaTagsMap {
  if (!raw) {
    return EMPTY_MAP
  }
  try {
    const parsed: unknown = JSON.parse(raw)
    if (!isRecord(parsed)) {
      return EMPTY_MAP
    }
    const next: Record<string, NativeChatQaTagRecord> = {}
    for (const [id, entry] of Object.entries(parsed)) {
      if (!id || !isRecord(entry)) {
        continue
      }
      const important = entry.important === true
      const rawTags = Array.isArray(entry.tags) ? entry.tags : []
      const tags: string[] = []
      const seen = new Set<string>()
      for (const candidate of rawTags) {
        if (typeof candidate !== 'string') {
          continue
        }
        const normalized = normalizeTag(candidate)
        if (!normalized || seen.has(normalized)) {
          continue
        }
        seen.add(normalized)
        tags.push(normalized)
        if (tags.length >= MAX_TAGS_PER_MESSAGE) {
          break
        }
      }
      if (!important && tags.length === 0) {
        continue
      }
      const updatedAt =
        typeof entry.updatedAt === 'number' && Number.isFinite(entry.updatedAt)
          ? entry.updatedAt
          : 0
      next[id] = { important, tags, updatedAt }
    }
    return next
  } catch {
    return EMPTY_MAP
  }
}

function computeKnownTags(map: NativeChatQaTagsMap): readonly string[] {
  const recency = new Map<string, number>()
  for (const record of Object.values(map)) {
    for (const tag of record.tags) {
      const prior = recency.get(tag) ?? -1
      if (record.updatedAt > prior) {
        recency.set(tag, record.updatedAt)
      }
    }
  }
  return Array.from(recency.entries())
    .sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0]))
    .map(([tag]) => tag)
}

function hasBrowserStorage(): boolean {
  try {
    return typeof window !== 'undefined' && Boolean(window.localStorage)
  } catch {
    return false
  }
}

function readRawFromStorage(): string | null {
  try {
    return hasBrowserStorage() ? window.localStorage.getItem(STORAGE_KEY) : null
  } catch {
    return null
  }
}

function refreshCacheFromStorage(): NativeChatQaTagsMap {
  if (!hasBrowserStorage()) {
    return cachedSnapshot
  }
  const raw = readRawFromStorage()
  if (raw !== cachedRaw) {
    cachedRaw = raw
    cachedSnapshot = parseSnapshot(raw)
    cachedKnownTags = computeKnownTags(cachedSnapshot)
  }
  return cachedSnapshot
}

function writeSnapshot(next: NativeChatQaTagsMap): void {
  const serialized = Object.keys(next).length > 0 ? JSON.stringify(next) : null
  cachedRaw = serialized
  cachedSnapshot = next
  cachedKnownTags = computeKnownTags(next)
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      if (serialized === null) {
        window.localStorage.removeItem(STORAGE_KEY)
      } else {
        window.localStorage.setItem(STORAGE_KEY, serialized)
      }
    }
  } catch {
    // Keep the in-memory update even if storage is unavailable.
  }
  for (const listener of listeners) {
    listener()
  }
}

function ensureStorageListener(): void {
  if (storageListenerAttached || typeof window === 'undefined') {
    return
  }
  storageListenerAttached = true
  window.addEventListener('storage', (event) => {
    if (event.key !== null && event.key !== STORAGE_KEY) {
      return
    }
    cachedRaw = undefined
    refreshCacheFromStorage()
    for (const listener of listeners) {
      listener()
    }
  })
}

function subscribe(listener: () => void): () => void {
  ensureStorageListener()
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

function updateRecord(
  messageId: string,
  mutate: (current: NativeChatQaTagRecord) => { important: boolean; tags: readonly string[] }
): NativeChatQaTagRecord | null {
  if (!messageId) {
    return null
  }
  const snapshot = refreshCacheFromStorage()
  const current = snapshot[messageId] ?? { important: false, tags: [], updatedAt: 0 }
  const updated = mutate(current)
  const next: Record<string, NativeChatQaTagRecord> = { ...snapshot }
  if (!updated.important && updated.tags.length === 0) {
    delete next[messageId]
    writeSnapshot(next)
    return null
  }
  const record: NativeChatQaTagRecord = {
    important: updated.important,
    tags: updated.tags,
    updatedAt: Date.now()
  }
  next[messageId] = record
  writeSnapshot(next)
  return record
}

export function readNativeChatQaTag(messageId: string): NativeChatQaTagRecord | null {
  return refreshCacheFromStorage()[messageId] ?? null
}

export function toggleNativeChatQaImportant(messageId: string): boolean {
  const result = updateRecord(messageId, (current) => ({
    important: !current.important,
    tags: current.tags
  }))
  return result?.important === true
}

export function addNativeChatQaCategoryTag(messageId: string, rawTag: string): void {
  const normalized = normalizeTag(rawTag)
  if (!normalized) {
    return
  }
  updateRecord(messageId, (current) => {
    if (current.tags.includes(normalized) || current.tags.length >= MAX_TAGS_PER_MESSAGE) {
      return current
    }
    return { important: current.important, tags: [...current.tags, normalized] }
  })
}

export function removeNativeChatQaCategoryTag(messageId: string, tag: string): void {
  updateRecord(messageId, (current) => ({
    important: current.important,
    tags: current.tags.filter((candidate) => candidate !== tag)
  }))
}

export function toggleNativeChatQaCategoryTag(messageId: string, rawTag: string): void {
  const normalized = normalizeTag(rawTag)
  if (!normalized) {
    return
  }
  updateRecord(messageId, (current) => {
    if (current.tags.includes(normalized)) {
      return {
        important: current.important,
        tags: current.tags.filter((candidate) => candidate !== normalized)
      }
    }
    if (current.tags.length >= MAX_TAGS_PER_MESSAGE) {
      return current
    }
    return { important: current.important, tags: [...current.tags, normalized] }
  })
}

export function useNativeChatQaTagsSnapshot(): NativeChatQaTagsMap {
  return useSyncExternalStore(subscribe, refreshCacheFromStorage, () => EMPTY_MAP)
}

export function useNativeChatQaTag(
  messageId: string | null | undefined
): NativeChatQaTagRecord | null {
  const snapshot = useNativeChatQaTagsSnapshot()
  return messageId ? (snapshot[messageId] ?? null) : null
}

export function useNativeChatQaKnownTags(): readonly string[] {
  useNativeChatQaTagsSnapshot()
  return cachedKnownTags
}

export function clearNativeChatQaTagsForTests(): void {
  writeSnapshot(EMPTY_MAP)
}
