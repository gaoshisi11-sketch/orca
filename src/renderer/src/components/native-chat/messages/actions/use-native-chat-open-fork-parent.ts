import { useEffect, useMemo, type RefObject } from 'react'
import {
  LOCAL_EXECUTION_HOST_ID,
  toRuntimeExecutionHostId
} from '../../../../../../shared/execution-host/execution-host'
import { keybindingMatchesAction } from '../../../../../../shared/keybindings/matching'
import { AGENT_SESSION_FORKED_FROM_PRESENTATION } from '../../../../../../shared/agent-session/lifecycle/records/agent-session-fork'
import type { NativeChatMessage } from '../../../../../../shared/native-chat/native-chat-types'
import type { RuntimeClientTarget } from '../../../../../../shared/remote-runtime/host-catalog/runtime-client-target'
import type { NativeChatStructuredViewProps } from '../../native-chat-view-types'
import { addAppKeyListener, removeAppKeyListener } from '@/lib/keyboard/app-keyboard-router'
import { getShortcutPlatform } from '@/lib/keyboard/shortcut-platform'
import { openDesktopStructuredSession } from '@/lib/agent-session/open/activate-ai-vault-structured-session'
import { useStructuredChatNaming } from '@/runtime/native-chat/naming/structured-conversation-name'
import { useAppStore } from '@/store/index'
import { readRuntimeStatuses } from '@/store/slices/runtime-status/views/runtime-status-owner'
import { selectNativeChatForkSourceOpenable } from './native-chat-fork-source-openable'

function findLoadedForkSourceId(messages: readonly NativeChatMessage[]): string | null {
  for (const message of messages) {
    if (message.role !== 'system') {
      continue
    }
    for (const block of message.blocks) {
      if (
        block.type === 'text' &&
        block.presentation === AGENT_SESSION_FORKED_FROM_PRESENTATION &&
        block.forkedFrom &&
        block.forkedFrom.sourceMissing !== true
      ) {
        return block.forkedFrom.sessionId
      }
    }
  }
  return null
}

/** Resolves the parent chat opener of a forked session without needing older history loaded. */
export function useNativeChatOpenForkParent({
  sessionId,
  agent,
  target,
  worktreeId,
  messages
}: {
  sessionId: string
  agent: NativeChatStructuredViewProps['agent']
  target: RuntimeClientTarget
  worktreeId: string | null
  messages: readonly NativeChatMessage[]
}): { openForkParent: (() => void) | undefined; isForkedChat: boolean } {
  const executionHostId =
    target.kind === 'environment'
      ? toRuntimeExecutionHostId(target.environmentId)
      : LOCAL_EXECUTION_HOST_ID
  const { forkSourceId: namedForkSourceId } = useStructuredChatNaming(executionHostId, sessionId)
  const loadedForkSourceId = useMemo(
    () => (namedForkSourceId ? null : findLoadedForkSourceId(messages)),
    [namedForkSourceId, messages]
  )
  const forkSourceId = namedForkSourceId ?? loadedForkSourceId
  const openForkParent = useMemo(
    () =>
      forkSourceId && worktreeId
        ? () => {
            if (
              !selectNativeChatForkSourceOpenable(
                useAppStore.getState(),
                readRuntimeStatuses(),
                worktreeId,
                target
              )
            ) {
              return
            }
            void openDesktopStructuredSession(
              {
                kind: 'history',
                structuredSession: { sessionId: forkSourceId, workspaceId: worktreeId },
                agent
              },
              { target, retry: 'open' }
            )
          }
        : undefined,
    [agent, forkSourceId, target, worktreeId]
  )

  return { openForkParent, isForkedChat: forkSourceId !== null }
}

/** Binds `chat.openForkParent` while this chat pane is active and has an openable fork parent. */
export function useNativeChatOpenForkParentShortcut(
  active: boolean,
  rootRef: RefObject<HTMLDivElement | null>,
  onOpenForkParent: (() => void) | undefined
): void {
  useEffect(() => {
    if (!active || !onOpenForkParent) {
      return
    }
    const platform = getShortcutPlatform()
    const onKeyDown = (e: KeyboardEvent): void => {
      const root = rootRef.current
      if (
        e.defaultPrevented ||
        e.repeat ||
        !root ||
        !(e.target instanceof Node) ||
        (!root.contains(e.target) && e.target !== root.ownerDocument.body)
      ) {
        return
      }
      if (
        !keybindingMatchesAction(
          'chat.openForkParent',
          e,
          platform,
          useAppStore.getState().keybindings
        )
      ) {
        return
      }
      e.preventDefault()
      e.stopPropagation()
      onOpenForkParent()
    }
    addAppKeyListener('keydown', onKeyDown)
    return () => removeAppKeyListener('keydown', onKeyDown)
  }, [active, onOpenForkParent, rootRef])
}
