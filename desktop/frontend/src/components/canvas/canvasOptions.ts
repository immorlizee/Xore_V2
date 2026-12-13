import { SelectionMode } from "@xyflow/react";

/**
 * n8n-like canvas behaviour shared by both canvases:
 * - left-drag on the pane draws a marquee selection box
 * - middle/right-drag pans (right-click without dragging still opens the menu)
 * - partial overlap is enough to select
 * - built-in delete key is disabled: our shortcut hook owns delete so that
 *   nodes AND their edges are removed consistently on both canvases.
 */
export const CANVAS_SELECTION_PROPS = {
  selectionOnDrag: true,
  panOnDrag: [1, 2] as number[],
  selectionMode: SelectionMode.Partial,
  deleteKeyCode: null,
  multiSelectionKeyCode: "Shift",
  selectNodesOnDrag: false,
  elevateNodesOnSelect: true,
} as const;
