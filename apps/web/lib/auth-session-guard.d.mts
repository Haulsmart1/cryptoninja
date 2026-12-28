export type SignOutGuard = {
  noteOwner(owner: string | null | undefined): void;
  beginSignOut(owner: string | null | undefined): void;
  endSignOut(): void;
  shouldIgnoreSessionClear(): boolean;
  snapshot(): { signingOutOwner: string | null; currentOwner: string | null };
};

export function createSignOutGuard(): SignOutGuard;
export const browserSignOutGuard: SignOutGuard;
