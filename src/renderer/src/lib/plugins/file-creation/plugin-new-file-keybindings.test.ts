import { describe, expect, it } from 'vitest'
import { isKeybindingActionId } from '../../../../../shared/keybindings/definitions'
import { buildShortcutDefinitionCatalog } from '@/components/settings/shortcuts/shortcut-definition-catalog'
import type { ActivePluginNewFile } from '@/store/plugins/file-creation/plugin-new-files'
import {
  findPluginNewFileForKeybinding,
  pluginNewFileKeybindingActionId,
  pluginNewFileKeybindingDefinition
} from './plugin-new-file-keybindings'

const EXCALIDRAW_NEW_FILE: ActivePluginNewFile = {
  key: 'stablyai.orca-excalidraw/drawing',
  pluginKey: 'stablyai.orca-excalidraw',
  pluginName: 'Excalidraw',
  id: 'drawing',
  title: 'New Excalidraw drawing',
  extension: '.excalidraw'
}

const OTHER_PLUGIN_NEW_FILE: ActivePluginNewFile = {
  key: 'acme.diagram-pack/flow',
  pluginKey: 'acme.diagram-pack',
  pluginName: 'Diagram Pack',
  id: 'flow',
  title: 'New Flow Diagram',
  extension: '.flow'
}

describe('plugin new file keybindings', () => {
  it('produces action ids accepted by persisted keybinding validation', () => {
    const excalidrawId = pluginNewFileKeybindingActionId(
      EXCALIDRAW_NEW_FILE.pluginKey,
      EXCALIDRAW_NEW_FILE.id
    )
    const otherId = pluginNewFileKeybindingActionId(
      OTHER_PLUGIN_NEW_FILE.pluginKey,
      OTHER_PLUGIN_NEW_FILE.id
    )

    expect(excalidrawId).toBe('plugin:stablyai.orca-excalidraw/newFile.drawing')
    expect(isKeybindingActionId(excalidrawId)).toBe(true)
    expect(isKeybindingActionId(otherId)).toBe(true)
  })

  it('defaults Excalidraw to Mod+Alt+E on macOS only and leaves other platforms and plugins unbound', () => {
    const excalidrawDef = pluginNewFileKeybindingDefinition(EXCALIDRAW_NEW_FILE)
    const otherDef = pluginNewFileKeybindingDefinition(OTHER_PLUGIN_NEW_FILE)

    expect(excalidrawDef.defaultBindings).toEqual({
      darwin: ['Mod+Alt+E'],
      linux: [],
      win32: []
    })
    expect(otherDef.defaultBindings).toEqual({
      darwin: [],
      linux: [],
      win32: []
    })

    const macCmdOptE = { key: 'e', code: 'KeyE', metaKey: true, altKey: true }
    expect(
      findPluginNewFileForKeybinding([EXCALIDRAW_NEW_FILE], macCmdOptE, 'darwin', {})?.key
    ).toBe('stablyai.orca-excalidraw/drawing')
    expect(
      findPluginNewFileForKeybinding(
        [EXCALIDRAW_NEW_FILE],
        { key: 'e', code: 'KeyE', ctrlKey: true, altKey: true },
        'linux',
        {}
      )
    ).toBeNull()
  })

  it('respects user overrides, clearing, and terminal-first policy', () => {
    const actionId = pluginNewFileKeybindingActionId(
      EXCALIDRAW_NEW_FILE.pluginKey,
      EXCALIDRAW_NEW_FILE.id
    )
    const macCmdOptE = { key: 'e', code: 'KeyE', metaKey: true, altKey: true }
    const macCmdShiftD = { key: 'd', code: 'KeyD', metaKey: true, shiftKey: true }

    expect(
      findPluginNewFileForKeybinding([EXCALIDRAW_NEW_FILE], macCmdOptE, 'darwin', {
        [actionId]: []
      })
    ).toBeNull()

    expect(
      findPluginNewFileForKeybinding([EXCALIDRAW_NEW_FILE], macCmdShiftD, 'darwin', {
        [actionId]: ['Mod+Shift+D']
      })?.key
    ).toBe('stablyai.orca-excalidraw/drawing')

    expect(
      findPluginNewFileForKeybinding(
        [EXCALIDRAW_NEW_FILE],
        macCmdOptE,
        'darwin',
        {},
        {
          context: 'terminal',
          terminalShortcutPolicy: 'terminal-first'
        }
      )
    ).toBeNull()
    expect(
      findPluginNewFileForKeybinding(
        [EXCALIDRAW_NEW_FILE],
        macCmdOptE,
        'darwin',
        {},
        {
          context: 'terminal',
          terminalShortcutPolicy: 'orca-first'
        }
      )?.key
    ).toBe('stablyai.orca-excalidraw/drawing')
  })

  it('registers plugin new files in the shortcut catalog with conflict detection', () => {
    const actionId = pluginNewFileKeybindingActionId(
      EXCALIDRAW_NEW_FILE.pluginKey,
      EXCALIDRAW_NEW_FILE.id
    )
    const cleanCatalog = buildShortcutDefinitionCatalog({
      disabledTuiAgents: [],
      pluginCommands: [],
      pluginNewFiles: [EXCALIDRAW_NEW_FILE, OTHER_PLUGIN_NEW_FILE],
      keybindings: {},
      platform: 'darwin',
      missionControlConflictMessage: 'Blocked by Mission Control.',
      floatingWorkspaceShortcutsActive: false
    })

    expect(cleanCatalog.definitionsByAction.get(actionId)?.title).toBe('New Excalidraw drawing')
    expect(cleanCatalog.conflictByAction.get(actionId)).toBeUndefined()

    const conflictingCatalog = buildShortcutDefinitionCatalog({
      disabledTuiAgents: [],
      pluginCommands: [],
      pluginNewFiles: [EXCALIDRAW_NEW_FILE],
      keybindings: { [actionId]: ['Mod+Shift+M'] },
      platform: 'darwin',
      missionControlConflictMessage: 'Blocked by Mission Control.',
      floatingWorkspaceShortcutsActive: false
    })

    expect(conflictingCatalog.conflictByAction.get(actionId)?.length).toBeGreaterThan(0)
  })
})
