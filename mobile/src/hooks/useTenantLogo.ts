import { useEffect, useState } from 'react';
import { apiService } from '../services/ApiService';

// Cached for the app session so the sidebar doesn't refetch on every open.
let cachedLogo: string | null | undefined;

/** Forget the cached logo (it belongs to the company we're leaving). */
export function resetTenantLogoCache(next?: string | null) {
  cachedLogo = next === undefined ? undefined : next;
}

/**
 * The current workspace's own logo URL (set in web Settings), or null.
 * The login response doesn't include it, so read it from /auth/me.
 */
export function useTenantLogo(fallback?: string | null): string | null {
  const [logo, setLogo] = useState<string | null>(
    cachedLogo !== undefined ? cachedLogo : fallback || null,
  );

  useEffect(() => {
    let active = true;
    apiService
      .getCurrentUser()
      .then((u: { tenantLogoUrl?: string | null } | null) => {
        cachedLogo = u?.tenantLogoUrl || null;
        if (active) setLogo(cachedLogo);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  return logo;
}
