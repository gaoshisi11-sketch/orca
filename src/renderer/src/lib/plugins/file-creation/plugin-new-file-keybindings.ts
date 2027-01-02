import {
  getEffectiveKeybindingsForDefinition,
  keybindingIsActiveInContext
} from '../../../../../shared/keybindings/effective'
import { keybindingMatchesInput } from '../../../../../shared/keybindings/matching'
import type {
  KeybindingDefinition,
  KeybindingInput,
  KeybindingMatchOptions,
  KeybindingOverrides,
  PlatformBindings,
  PluginKeybindingActionId
} from '../../../../../shared/keybindings/types'
import type { ActivePluginNewFile } from '@/store/plugins/file-creation/plugin-new-files'

const EMPTY_PLATFORM_BINDINGS: PlatformBindings = {
  darwin: [],
  linux: [],
  win32: []
}

// Why: macOS only — Ctrl+Alt+letter is AltGr text input on Windows/Linux (matches tab.newAgent).
const DEFAULT_PLUGIN_NEW_FILE_BINDINGS: Readonly<Record<string, PlatformBindings>> = {
  'stablyai.orca-excalidraw/drawing': {
    darwin: ['Mod+Alt+E'],
    linux: [],
    win32: []
  }
}

export function pluginNewFileKeybindingActionId(
  pluginKey: string,
  newFileId: string
): PluginKeybindingActionId {
  return `plugin:${pluginKey}/newFile.${newFileId}`
}

export function pluginNewFileDefaultBindings(newFileKey: string): PlatformBindings {
  return DEFAULT_PLUGIN_NEW_FILE_BINDINGS[newFileKey] ?? EMPTY_PLATFORM_BINDINGS
}

export function pluginNewFileKeybindingDefinition(
  newFile: ActivePluginNewFile
): KeybindingDefinition {
  return {
    id: pluginNewFileKeybindingActionId(newFile.pluginKey, newFile.id),
    title: newFile.title,
    group: 'Tabs',
    scope: 'tabs',
    searchKeywords: [
      'plugin',
      'shortcut',
      'tab',
      'new',
      'file',
      newFile.title.toLowerCase(),
      newFile.pluginName.toLowerCase(),
      newFile.extension.toLowerCase()
    ],
    defaultBindings: pluginNewFileDefaultBindings(newFile.key)
  }
}

export function buildPluginNewFileKeybindingDefinitions(
  newFiles: readonly ActivePluginNewFile[]
): KeybindingDefinition[] {
  return newFiles.map(pluginNewFileKeybindingDefinition)
}

export function pluginNewFileMatchesChord(
  newFile: ActivePluginNewFile,
  input: KeybindingInput,
  platform: NodeJS.Platform,
  overrides: KeybindingOverrides | undefined,
  options: KeybindingMatchOptions = {}
): boolean {
  const definition = pluginNewFileKeybindingDefinition(newFile)
  return (
    keybindingIsActiveInContext(definition, options) &&
    getEffectiveKeybindingsForDefinition(definition, platform, overrides).some((binding) =>
      keybindingMatchesInput(binding, input, platform)
    )
  )
}

export function findPluginNewFileForKeybinding(
  newFiles: readonly ActivePluginNewFile[],
  input: KeybindingInput,
  platform: NodeJS.Platform,
  overrides: KeybindingOverrides | undefined,
  options: KeybindingMatchOptions = {}
): ActivePluginNewFile | null {
  return (
    newFiles.find((newFile) =>
      pluginNewFileMatchesChord(newFile, input, platform, overrides, options)
    ) ?? null
  )
}
