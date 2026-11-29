"use client";

import { useCallback, useEffect, useState } from "react";
import { apiService } from "@/src/services/ApiService";
import { SessionManager } from "@/src/services/SessionManager";

export const TENANT_LOGO_EVENT = "biztrack:tenant-logo-changed";

// Tenant id we last fetched the logo for, so a tenant switch refetches.
let fetchedFor: string | null = null;

function currentTenantId(): string {
  try {
    return localStorage.getItem("currentTenantId") || "";
  } catch {
    return "";
  }
}

export function readStoredTenantLogo(): string | null {
  try {
    const session = new SessionManager().getSession();
    return session?.user?.tenantLogoUrl || null;
  } catch {
    return null;
  }
}

function readSessionToken(): string | null {
  try {
    return new SessionManager().getSession()?.token || null;
  } catch {
    return null;
  }
}

/** Notify every mounted useTenantLogo() that the logo changed. */
export function announceTenantLogo(url: string | null) {
  try {
    const sm = new SessionManager();
    const session = sm.getSession();
    if (session?.user) {
      sm.setSession(
        session.token,
        { ...session.user, tenantLogoUrl: url || undefined },
        session.expiresAt
          ? Math.floor((session.expiresAt - Date.now()) / 1000)
          : undefined,
        session.refreshToken,
      );
    }
  } catch {
    // ignore storage problems
  }
  window.dispatchEvent(new CustomEvent(TENANT_LOGO_EVENT, { detail: url }));
}

/** The current workspace's own logo URL, or null to fall back to BizTrack's. */
export function useTenantLogo(enabled = true): string | null {
  const [logo, setLogo] = useState<string | null>(null);

  const sync = useCallback(() => setLogo(readStoredTenantLogo()), []);

  useEffect(() => {
    if (!enabled) return;
    sync();
    // Only signed-in pages fetch; public pages have no session.
    if (fetchedFor !== currentTenantId() && readSessionToken()) {
      fetchedFor = currentTenantId();
      apiService
        .getCurrentUser()
        .then((u: { tenantLogoUrl?: string | null } | null) => {
          const url = u?.tenantLogoUrl || null;
          if (url !== readStoredTenantLogo()) announceTenantLogo(url);
        })
        .catch(() => {});
    }
    window.addEventListener(TENANT_LOGO_EVENT, sync);
    return () => window.removeEventListener(TENANT_LOGO_EVENT, sync);
  }, [sync, enabled]);

  return logo;
}
