import { useSyncExternalStore } from 'react'

// The app bar's free middle, where the offers page draws its tabs and search from 1024 px up
// (features/offers/Toolbar.tsx). The bar hands its element over here once it is mounted.
let slot: HTMLElement | null = null
const listeners = new Set<() => void>()

export function setAppBarSlot(element: HTMLElement | null): void {
  slot = element
  for (const listener of listeners) listener()
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function useAppBarSlot(): HTMLElement | null {
  return useSyncExternalStore(subscribe, () => slot, () => null)
}
