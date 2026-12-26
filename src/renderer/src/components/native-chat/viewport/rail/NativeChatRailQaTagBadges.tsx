import { Star, Tag } from 'lucide-react'
import { useTranslate } from '@/i18n/use-translate'
import type { NativeChatRailItem } from './native-chat-message-rail-items'

/** Compact importance star + category tags rendered on the rail preview card. */
export function NativeChatRailQaTagBadges({
  item
}: {
  item: Pick<NativeChatRailItem, 'important' | 'tags'>
}): React.JSX.Element | null {
  const t = useTranslate()
  const tags = item.tags ?? []
  if (!item.important && tags.length === 0) {
    return null
  }
  return (
    <span className="flex flex-wrap items-center gap-1">
      {item.important ? (
        <span className="inline-flex items-center gap-0.5 rounded-full bg-rail-important-tick/15 px-1.5 py-0.5 text-2xs font-medium text-rail-important-tick">
          <Star className="size-2.5 fill-current" aria-hidden />
          {t('components.native-chat.qaTags.importantShort', 'Important')}
        </span>
      ) : null}
      {tags.slice(0, 3).map((tag) => (
        <span
          key={tag}
          className="inline-flex items-center gap-0.5 rounded-full border border-border bg-background/70 px-1.5 py-0.5 text-2xs text-muted-foreground"
        >
          <Tag className="size-2 shrink-0 opacity-70" aria-hidden />
          <span className="max-w-24 truncate">{tag}</span>
        </span>
      ))}
    </span>
  )
}
