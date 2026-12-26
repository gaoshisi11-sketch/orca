import { useState } from 'react'
import { Check, Plus, Star, Tag, X } from 'lucide-react'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { cn } from '@/lib/class-names'
import { useTranslate } from '@/i18n/use-translate'
import {
  addNativeChatQaCategoryTag,
  removeNativeChatQaCategoryTag,
  toggleNativeChatQaCategoryTag,
  toggleNativeChatQaImportant,
  useNativeChatQaKnownTags,
  useNativeChatQaTag
} from '@/store/native-chat/qa-tags/native-chat-qa-tags-store'

const STARTER_CATEGORY_TAGS = ['核心结论', 'Bug', '待核对', '思路'] as const

function QaTagPopoverBody({ messageId }: { messageId: string }): React.JSX.Element {
  const t = useTranslate()
  const record = useNativeChatQaTag(messageId)
  const knownTags = useNativeChatQaKnownTags()
  const [draft, setDraft] = useState('')
  const important = record?.important === true
  const activeTags = record?.tags ?? []
  const suggestions = Array.from(new Set([...knownTags, ...STARTER_CATEGORY_TAGS]))

  const commitDraft = (): void => {
    if (!draft.trim()) {
      return
    }
    addNativeChatQaCategoryTag(messageId, draft)
    setDraft('')
  }

  return (
    <div className="flex w-60 flex-col gap-2.5 text-xs">
      <button
        type="button"
        onClick={() => toggleNativeChatQaImportant(messageId)}
        className={cn(
          'flex w-full cursor-pointer items-center justify-between rounded-md border px-2.5 py-1.5 font-medium transition-colors',
          important
            ? 'border-rail-important-tick/50 bg-rail-important-tick/15 text-foreground'
            : 'border-border bg-transparent text-muted-foreground hover:bg-accent hover:text-accent-foreground'
        )}
      >
        <span className="flex items-center gap-1.5">
          <Star
            className={cn(
              'size-3.5',
              important ? 'fill-current text-rail-important-tick' : 'text-muted-foreground'
            )}
          />
          {important
            ? t('components.native-chat.qaTags.markedImportant', 'Important Q&A')
            : t('components.native-chat.qaTags.markImportant', 'Mark as important')}
        </span>
        {important ? <Check className="size-3.5 text-rail-important-tick" /> : null}
      </button>

      <div className="flex flex-col gap-1.5">
        <span className="text-2xs font-medium text-muted-foreground">
          {t('components.native-chat.qaTags.categoryLabel', 'Category tags')}
        </span>
        <form
          className="flex items-center gap-1"
          onSubmit={(event) => {
            event.preventDefault()
            commitDraft()
          }}
        >
          <input
            type="text"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder={t('components.native-chat.qaTags.inputPlaceholder', 'Add tag…')}
            className="h-7 min-w-0 flex-1 rounded-md border border-border bg-background px-2 text-xs text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
          />
          <button
            type="submit"
            disabled={!draft.trim()}
            aria-label={t('components.native-chat.qaTags.addTag', 'Add tag')}
            className="flex size-7 shrink-0 cursor-pointer items-center justify-center rounded-md border border-border bg-background text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground disabled:cursor-default disabled:opacity-40"
          >
            <Plus className="size-3.5" />
          </button>
        </form>

        {activeTags.length > 0 ? (
          <div className="flex flex-wrap gap-1 pt-0.5">
            {activeTags.map((tag) => (
              <span
                key={tag}
                className="inline-flex items-center gap-1 rounded-full border border-border bg-accent px-2 py-0.5 text-2xs text-accent-foreground"
              >
                <span className="max-w-36 truncate">{tag}</span>
                <button
                  type="button"
                  onClick={() => removeNativeChatQaCategoryTag(messageId, tag)}
                  aria-label={t('components.native-chat.qaTags.removeTag', 'Remove {{tag}}', {
                    tag
                  })}
                  className="cursor-pointer text-muted-foreground hover:text-foreground"
                >
                  <X className="size-2.5" />
                </button>
              </span>
            ))}
          </div>
        ) : null}

        <div className="flex flex-wrap gap-1 pt-0.5">
          {suggestions.map((tag) => {
            const selected = activeTags.includes(tag)
            return (
              <button
                key={tag}
                type="button"
                onClick={() => toggleNativeChatQaCategoryTag(messageId, tag)}
                className={cn(
                  'inline-flex cursor-pointer items-center gap-1 rounded-full border px-2 py-0.5 text-2xs transition-colors',
                  selected
                    ? 'border-foreground/30 bg-foreground/10 text-foreground'
                    : 'border-border/70 bg-transparent text-muted-foreground hover:bg-accent hover:text-accent-foreground'
                )}
              >
                {selected ? <Check className="size-2.5" /> : null}
                <span>{tag}</span>
              </button>
            )
          })}
        </div>
      </div>
    </div>
  )
}

/** Hover action buttons for toggling importance and managing category tags on a user prompt. */
export function NativeChatQaTagActions({ messageId }: { messageId: string }): React.JSX.Element {
  const t = useTranslate()
  const record = useNativeChatQaTag(messageId)
  const important = record?.important === true
  const tagCount = record?.tags.length ?? 0
  const importantLabel = important
    ? t('components.native-chat.qaTags.unmarkImportant', 'Remove important mark')
    : t('components.native-chat.qaTags.markImportant', 'Mark as important')
  const tagLabel = t('components.native-chat.qaTags.editTags', 'Edit category tags')

  return (
    <>
      <button
        type="button"
        data-native-chat-qa-important-action=""
        onClick={() => toggleNativeChatQaImportant(messageId)}
        aria-label={importantLabel}
        aria-pressed={important}
        title={importantLabel}
        className={cn(
          'flex size-6 shrink-0 cursor-pointer items-center justify-center rounded-md transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          important
            ? 'text-rail-important-tick'
            : 'text-chat-foreground-faint hover:text-accent-foreground'
        )}
      >
        <Star className={cn('size-3.5', important && 'fill-current')} />
      </button>
      <Popover>
        <PopoverTrigger asChild>
          <button
            type="button"
            data-native-chat-qa-tag-action=""
            aria-label={tagLabel}
            title={tagLabel}
            className={cn(
              'flex size-6 shrink-0 cursor-pointer items-center justify-center rounded-md transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
              tagCount > 0
                ? 'text-foreground'
                : 'text-chat-foreground-faint hover:text-accent-foreground'
            )}
          >
            <Tag className="size-3.5" />
          </button>
        </PopoverTrigger>
        <PopoverContent align="end" sideOffset={6} className="w-auto">
          <QaTagPopoverBody messageId={messageId} />
        </PopoverContent>
      </Popover>
    </>
  )
}

/** Always-visible compact strip showing the Q&A's importance badge and category tags under the bubble. */
export function NativeChatQaTagStrip({
  messageId
}: {
  messageId: string
}): React.JSX.Element | null {
  const t = useTranslate()
  const record = useNativeChatQaTag(messageId)
  if (!record || (!record.important && record.tags.length === 0)) {
    return null
  }
  return (
    <div
      data-native-chat-find-skip
      data-native-chat-qa-tag-strip=""
      className="mt-0.5 flex max-w-[85%] flex-wrap items-center justify-end gap-1"
    >
      {record.important ? (
        <button
          type="button"
          onClick={() => toggleNativeChatQaImportant(messageId)}
          title={t('components.native-chat.qaTags.unmarkImportant', 'Remove important mark')}
          className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-rail-important-tick/40 bg-rail-important-tick/15 px-1.5 py-0.5 text-2xs font-medium text-rail-important-tick transition-colors hover:bg-rail-important-tick/25"
        >
          <Star className="size-2.5 fill-current" />
          <span>{t('components.native-chat.qaTags.importantShort', 'Important')}</span>
        </button>
      ) : null}
      {record.tags.map((tag) => (
        <Popover key={tag}>
          <PopoverTrigger asChild>
            <button
              type="button"
              className="inline-flex cursor-pointer items-center gap-0.5 rounded-full border border-border bg-foreground/5 px-1.5 py-0.5 text-2xs text-chat-foreground-faint transition-colors hover:bg-foreground/10 hover:text-foreground"
            >
              <Tag className="size-2.5 shrink-0 opacity-70" />
              <span className="max-w-32 truncate">{tag}</span>
            </button>
          </PopoverTrigger>
          <PopoverContent align="end" sideOffset={6} className="w-auto">
            <QaTagPopoverBody messageId={messageId} />
          </PopoverContent>
        </Popover>
      ))}
    </div>
  )
}
