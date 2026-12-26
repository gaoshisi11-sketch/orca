import { describe, expect, it } from 'vitest'
import { AGENT_SESSION_FORKED_FROM_PRESENTATION } from '../../../../../../shared/agent-session/lifecycle/records/agent-session-fork'
import type { AgentSessionConversationOutline } from '../../../../../../shared/agent-session/view/messages/agent-session-conversation-outline'
import { keybindingMatchesAction } from '../../../../../../shared/keybindings/matching'
import { nativeChatPromptClaimsShortcut } from '../../../../../../shared/keybindings/text-input-shortcut-policy'
import type { NativeChatMessage } from '../../../../../../shared/native-chat/native-chat-types'
import type { NativeChatTranscriptSlot } from '../../conversation/slots/native-chat-transcript-slots'
import {
  applyNativeChatRailQaTags,
  buildNativeChatRailItems,
  mergeNativeChatRailOutline
} from './native-chat-message-rail-items'
import { filterNativeChatRailItems } from './native-chat-rail-filter'
import {
  nativeChatRailActiveTickClass,
  nativeChatRailForkBoundaryIds
} from './native-chat-rail-fork-style'
import { selectStructuredRailOutline } from './structured-agent-session-rail-outline'
import {
  addNativeChatQaCategoryTag,
  clearNativeChatQaTagsForTests,
  readNativeChatQaTag,
  removeNativeChatQaCategoryTag,
  toggleNativeChatQaImportant
} from '@/store/native-chat/qa-tags/native-chat-qa-tags-store'

function userSlot(id: string, text: string): NativeChatTranscriptSlot {
  const message: NativeChatMessage = {
    id,
    role: 'user',
    source: 'transcript',
    timestamp: 1000,
    blocks: [{ type: 'text', text }]
  }
  return {
    kind: 'message',
    message,
    turnKey: id,
    activeTurnIsWorking: false,
    trailingRun: false,
    receipt: undefined,
    status: undefined,
    folded: false,
    drawsMessage: true,
    turnFolds: false,
    turnDiff: undefined,
    estimatedHeight: 40
  }
}

function forkDividerSlot(): NativeChatTranscriptSlot {
  const message: NativeChatMessage = {
    id: 'orca:forked-from',
    role: 'system',
    source: 'transcript',
    timestamp: 1500,
    blocks: [
      {
        type: 'text',
        text: 'Forked from Parent Chat',
        presentation: AGENT_SESSION_FORKED_FROM_PRESENTATION,
        forkedFrom: { sessionId: 'parent-session-1' }
      }
    ]
  }
  return {
    kind: 'message',
    message,
    turnKey: undefined,
    activeTurnIsWorking: false,
    trailingRun: false,
    receipt: undefined,
    status: undefined,
    folded: false,
    drawsMessage: true,
    turnFolds: false,
    turnDiff: undefined,
    estimatedHeight: 28
  }
}

describe('forked chat rail segments and parent shortcut', () => {
  it('tags loaded prompts before and after the forked-from divider', () => {
    const slots = [
      userSlot('u1', 'Parent question 1'),
      userSlot('u2', 'Parent question 2'),
      forkDividerSlot(),
      userSlot('u3', 'Fork question 1'),
      userSlot('u4', 'Fork question 2')
    ]
    const items = buildNativeChatRailItems(slots)
    expect(items.map((item) => [item.id, item.forkSegment])).toEqual([
      ['u1', 'parent'],
      ['u2', 'parent'],
      ['u3', 'fork'],
      ['u4', 'fork']
    ])
  })

  it('leaves forkSegment undefined in non-forked chats', () => {
    const items = buildNativeChatRailItems([userSlot('u1', 'Normal question')])
    expect(items[0]?.forkSegment).toBeUndefined()
  })

  it('tags unloaded outline entries using forkBoundarySequence and loaded tail as fork', () => {
    const outline: AgentSessionConversationOutline = {
      sessionId: 'fork-1',
      humanMessagesOnly: true,
      cursor: { epoch: 'e1', sequence: 10 },
      omittedEntries: 0,
      forkBoundarySequence: 4,
      entries: [
        { itemId: 'u1', sequence: 1, preview: 'P1', imageCount: 0 },
        { itemId: 'u2', sequence: 3, preview: 'P2', imageCount: 0 },
        { itemId: 'u3', sequence: 6, preview: 'F1', imageCount: 0 }
      ]
    }
    const view = selectStructuredRailOutline(outline, {
      epoch: 'e1',
      oldestLoadedSequence: 8,
      hasOlder: true,
      contextFloor: 0
    })
    expect(view.kind).toBe('fresh')
    if (view.kind === 'fresh') {
      const loaded = buildNativeChatRailItems([userSlot('u4', 'F2')], [], 'fork')
      const merged = mergeNativeChatRailOutline(view.entries, loaded, 'parent')
      expect(merged.map((item) => [item.id, item.forkSegment])).toEqual([
        ['u1', 'parent'],
        ['u2', 'parent'],
        ['u3', 'fork'],
        ['u4', 'fork']
      ])
    }
  })

  it('tags unloaded outline entries as parent when host outline omits forkBoundarySequence', () => {
    const outline: AgentSessionConversationOutline = {
      sessionId: 'fork-remote',
      humanMessagesOnly: true,
      cursor: { epoch: 'e1', sequence: 10 },
      omittedEntries: 0,
      entries: [
        { itemId: 'u1', sequence: 1, preview: 'P1', imageCount: 0 },
        { itemId: 'u2', sequence: 3, preview: 'P2', imageCount: 0 }
      ]
    }
    const view = selectStructuredRailOutline(outline, {
      epoch: 'e1',
      oldestLoadedSequence: 5,
      hasOlder: true,
      contextFloor: 0
    })
    expect(view.kind).toBe('fresh')
    if (view.kind === 'fresh') {
      const loaded = buildNativeChatRailItems([forkDividerSlot(), userSlot('u3', 'F1')])
      const merged = mergeNativeChatRailOutline(view.entries, loaded, 'parent')
      expect(merged.map((item) => [item.id, item.forkSegment])).toEqual([
        ['u1', 'parent'],
        ['u2', 'parent'],
        ['u3', 'fork']
      ])
    }
  })

  it('matches chat.openForkParent on Cmd+Option+Up and runs inside the chat prompt', () => {
    const input = {
      key: 'ArrowUp',
      code: 'ArrowUp',
      metaKey: true,
      altKey: true,
      ctrlKey: false,
      shiftKey: false
    }
    expect(keybindingMatchesAction('chat.openForkParent', input, 'darwin')).toBe(true)
    expect(nativeChatPromptClaimsShortcut(input, 'darwin', 'chat.openForkParent', true)).toBe(false)
  })

  it('persists Q&A importance and category tags, highlights both parent dots and fork bars in yellow, and filters by tag', () => {
    clearNativeChatQaTagsForTests()
    expect(toggleNativeChatQaImportant('u1')).toBe(true)
    addNativeChatQaCategoryTag('u3', '核心结论')
    expect(toggleNativeChatQaImportant('u3')).toBe(true)
    expect(readNativeChatQaTag('u3')).toMatchObject({ important: true, tags: ['核心结论'] })

    const slots = [
      userSlot('u1', 'Parent question'),
      forkDividerSlot(),
      userSlot('u2', 'Fork normal question'),
      userSlot('u3', 'Fork important question')
    ]
    const base = buildNativeChatRailItems(slots)
    const tagged = applyNativeChatRailQaTags(base, {
      u1: readNativeChatQaTag('u1')!,
      u3: readNativeChatQaTag('u3')!
    })
    expect(tagged.map((item) => [item.id, item.forkSegment, item.important, item.tags])).toEqual([
      ['u1', 'parent', true, undefined],
      ['u2', 'fork', undefined, undefined],
      ['u3', 'fork', true, ['核心结论']]
    ])
    expect(nativeChatRailForkBoundaryIds(tagged)).toEqual(['u2', 'u1', 'u3'])
    expect(nativeChatRailActiveTickClass('parent', true, false, true)).toContain(
      'bg-rail-important-tick'
    )
    expect(nativeChatRailActiveTickClass('fork', true, false, true)).toContain(
      'bg-rail-important-tick'
    )
    expect(nativeChatRailActiveTickClass('fork', true, false, false)).not.toContain(
      'bg-rail-important-tick'
    )

    expect(filterNativeChatRailItems(tagged, '核心结论').map((r) => r.item.id)).toEqual(['u3'])
    expect(filterNativeChatRailItems(tagged, '重要').map((r) => r.item.id)).toEqual(['u1', 'u3'])

    removeNativeChatQaCategoryTag('u3', '核心结论')
    expect(toggleNativeChatQaImportant('u3')).toBe(false)
    expect(readNativeChatQaTag('u3')).toBeNull()
    clearNativeChatQaTagsForTests()
  })
})
