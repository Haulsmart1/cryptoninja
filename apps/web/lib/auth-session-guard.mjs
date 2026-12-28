// auth-js 2.110.0 signOut cannot be cancelled. A late local session clear can
// wipe a session that was written after sign-out started, including an account
// switch in the same browser. This guard ignores those stale clears.

export function createSignOutGuard() {
  let signingOutOwner = null;
  let currentOwner = null;

  return {
    noteOwner(owner) {
      currentOwner = owner ?? null;
    },
    beginSignOut(owner) {
      signingOutOwner = owner ?? null;
    },
    endSignOut() {
      signingOutOwner = null;
    },
    shouldIgnoreSessionClear() {
      return Boolean(
        signingOutOwner &&
          currentOwner &&
          currentOwner !== signingOutOwner,
      );
    },
    snapshot() {
      return { signingOutOwner, currentOwner };
    },
  };
}

export const browserSignOutGuard = createSignOutGuard();
