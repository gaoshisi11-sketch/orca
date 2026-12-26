import { cn } from '@/lib/class-names'
import type { NativeChatRailItem } from './native-chat-message-rail-items'

/** Keep the fork boundary and all important-tagged prompts pinned when sampling long threads. */
export function nativeChatRailForkBoundaryIds(items: readonly NativeChatRailItem[]): string[] {
  const ids: string[] = []
  const firstForkIndex = items.findIndex((item) => item.forkSegment === 'fork')
  if (firstForkIndex !== -1) {
    ids.push(items[firstForkIndex]!.id)
    if (firstForkIndex > 0 && items[firstForkIndex - 1]?.forkSegment === 'parent') {
      ids.push(items[firstForkIndex - 1]!.id)
    }
  }
  for (const item of items) {
    if (item.important && !ids.includes(item.id)) {
      ids.push(item.id)
    }
  }
  return ids
}

export function nativeChatRailActiveTickClass(
  forkSegment: NativeChatRailItem['forkSegment'],
  lit: boolean,
  expanded: boolean,
  important = false
): string {
  const fill = important ? 'bg-rail-important-tick' : 'bg-foreground'
  if (forkSegment === 'parent') {
    return cn(
      'rounded-full transition-[width,height,opacity] duration-150 ease-out motion-reduce:transition-none',
      fill,
      !lit
        ? 'size-[3px] opacity-0'
        : expanded
          ? important
            ? 'size-[5px] opacity-100'
            : 'size-[5px] opacity-75'
          : important
            ? 'size-[4px] opacity-100'
            : 'size-[4px] opacity-45'
    )
  }
  if (forkSegment === 'fork') {
    return cn(
      'h-[2px] rounded-full transition-[width,opacity] duration-150 ease-out motion-reduce:transition-none',
      fill,
      !lit
        ? 'w-2.5 opacity-0'
        : expanded
          ? 'w-5 opacity-100'
          : important
            ? 'w-3.5 opacity-100'
            : 'w-3 opacity-60'
    )
  }
  return cn(
    'h-[2px] rounded-full transition-[width,opacity] duration-150 ease-out motion-reduce:transition-none',
    fill,
    !lit
      ? 'w-2 opacity-0'
      : expanded
        ? 'w-5 opacity-100'
        : important
          ? 'w-3.5 opacity-100'
          : 'w-2.5 opacity-30'
  )
}
