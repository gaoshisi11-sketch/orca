import { cn } from '@/lib/class-names'
import type { NativeChatRailItem } from './native-chat-message-rail-items'

/** Keep the last parent prompt and first fork prompt pinned when sampling long forked threads. */
export function nativeChatRailForkBoundaryIds(items: readonly NativeChatRailItem[]): string[] {
  const firstForkIndex = items.findIndex((item) => item.forkSegment === 'fork')
  if (firstForkIndex === -1) {
    return []
  }
  const ids: string[] = [items[firstForkIndex]!.id]
  if (firstForkIndex > 0 && items[firstForkIndex - 1]?.forkSegment === 'parent') {
    ids.push(items[firstForkIndex - 1]!.id)
  }
  return ids
}

export function nativeChatRailActiveTickClass(
  forkSegment: NativeChatRailItem['forkSegment'],
  lit: boolean,
  expanded: boolean
): string {
  if (forkSegment === 'parent') {
    return cn(
      'rounded-full bg-foreground transition-[width,height,opacity] duration-150 ease-out motion-reduce:transition-none',
      !lit ? 'size-[3px] opacity-0' : expanded ? 'size-[5px] opacity-75' : 'size-[4px] opacity-45'
    )
  }
  if (forkSegment === 'fork') {
    return cn(
      'h-[2px] rounded-full bg-foreground transition-[width,opacity] duration-150 ease-out motion-reduce:transition-none',
      !lit ? 'w-2.5 opacity-0' : expanded ? 'w-5 opacity-100' : 'w-3 opacity-60'
    )
  }
  return cn(
    'h-[2px] rounded-full bg-foreground transition-[width,opacity] duration-150 ease-out motion-reduce:transition-none',
    !lit ? 'w-2 opacity-0' : expanded ? 'w-5' : 'w-2.5 opacity-30'
  )
}
