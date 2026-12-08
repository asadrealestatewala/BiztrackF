"use client";

import React, { createContext, useContext, useState, useEffect } from "react";
import { User, LoginCredentials } from "@/src/models/auth";
import { apiService } from "@/src/services/ApiService";
import { SessionManager } from "@/src/services/SessionManager";
import { startOfflineOutboxFlush } from "@/src/services/offlineOutboxFlush";
import {
  runTenantFullSync,
  TENANT_FULL_SYNC_TOTAL_STEPS,
  type TenantSyncProgressPayload,
} from "@/src/services/tenantOfflineSync";
import { isTauriApp } from "@/src/lib/isTauriApp";
import { toast } from "sonner";

export interface Tenant {
  id: string;
  name: string;
  domain: string;
  role: string;
  joined_at: string;
  logo_url?: string | null;
  /** Company name from invoice settings, else the workspace name. */
  display_name?: string | null;
  /** Set when this company runs on another (main) company's plan. */
  parent_tenant_id?: string | null;
  parent_name?: string | null;
}

interface AuthContextType {
  user: User | null;
  loading: boolean;
  isAuthenticated: boolean;
  tenants: Tenant[];
  currentTenant: Tenant | null;
  tauriTenantSync: TenantSyncProgressPayload | null;
  login: (credentials: LoginCredentials) => Promise<boolean>;
  logout: () => Promise<void>;
  switchTenant: (tenantId: string) => Promise<boolean>;
  refreshTenants: () => Promise<Tenant[]>;
  addCompany: (name: string) => Promise<Tenant>;
  removeCompany: (tenantId: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [tenants, setTenants] = useState<Tenant[]>([]);
  const [currentTenant, setCurrentTenant] = useState<Tenant | null>(null);
  const [tauriTenantSync, setTauriTenantSync] =
    useState<TenantSyncProgressPayload | null>(null);

  const startTauriTenantDataSync = (
    client: ReturnType<typeof apiService.getClient>,
    tenantId: string,
  ) => {
    if (!isTauriApp() || !tenantId || !navigator.onLine) return;
    void (async () => {
      setTauriTenantSync({
        step: 0,
        total: TENANT_FULL_SYNC_TOTAL_STEPS,
        label: "starting",
      });
      try {
        await runTenantFullSync(client, tenantId, (p) => setTauriTenantSync(p));
      } finally {
        setTauriTenantSync(null);
      }
    })();
  };

  useEffect(() => {
    const initializeAuth = async () => {
      try {
        const sessionManager = new SessionManager();

        if (!sessionManager.isSessionValid()) {
          sessionManager.clearSession();
          setUser(null);
          setTenants([]);
          setCurrentTenant(null);
          setLoading(false);
          return;
        }

        if (sessionManager.isSessionValid()) {
          if (sessionManager.isTokenExpired()) {
            const refreshSuccess = await sessionManager.refreshAccessToken();
            if (!refreshSuccess) {
              sessionManager.clearSession();
              setUser(null);
              setLoading(false);
              return;
            }
          }

          const session = sessionManager.getSession();

          if (session && session.token && session.user) {
            // Ensure user has both id and userId properties
            const userWithId = {
              ...session.user,
              id: session.user.userId || session.user.id,
            };
            setUser(userWithId);

            sessionManager.startProactiveRefresh();

            const storedTenants = apiService.getUserTenants();
            if (storedTenants.length > 0) {
              setTenants(storedTenants);

              const currentTenant = apiService.getCurrentTenant();
              if (currentTenant) {
                setCurrentTenant(currentTenant);
              } else {
                setCurrentTenant(storedTenants[0]);
                apiService.setTenantId(storedTenants[0].id);
              }
            }
            // Pick up companies added since sign-in (e.g. linked from the console).
            void syncTenantList();
            const tidAfter = apiService.getTenantId();
            if (tidAfter) {
              startTauriTenantDataSync(apiService.getClient(), tidAfter);
            }
          } else {
            sessionManager.clearSession();
            setUser(null);
          }
        } else {
          sessionManager.clearSession();
          setUser(null);
        }
      } catch (error) {
        const sessionManager = new SessionManager();
        sessionManager.clearSession();
        setUser(null);
      } finally {
        setLoading(false);
      }
    };

    initializeAuth();
  }, []);

  useEffect(() => {
    const stop = startOfflineOutboxFlush(() => apiService.getClient());
    return stop;
  }, []);

  const login = async (credentials: LoginCredentials): Promise<boolean> => {
    try {
      setLoading(true);
      const response = await apiService.login(credentials);

      if (response.success && response.user) {
        // Ensure user has both id and userId properties
        const userWithId = {
          ...response.user,
          id: response.user.userId || response.user.id,
        };
        setUser(userWithId);

        const sessionManager = new SessionManager();
        sessionManager.startProactiveRefresh();

        const storedTenants = apiService.getUserTenants();
        if (storedTenants.length > 0) {
          setTenants(storedTenants);

          const currentTenant = apiService.getCurrentTenant();
          if (currentTenant) {
            setCurrentTenant(currentTenant);
          }
        }
        const tidLogin = apiService.getTenantId();
        if (tidLogin) {
          startTauriTenantDataSync(apiService.getClient(), tidLogin);
        }

        return true;
      }
      return false;
    } catch (error) {
      throw error;
    } finally {
      setLoading(false);
    }
  };

  const logout = async () => {
    try {
      await apiService.logout();
    } catch (error: any) {
      const errorMessage =
        error?.response?.data?.detail || error?.message || "Failed to logout";
      toast.error(`Logout Error: ${errorMessage}`);
    } finally {
      const sessionManager = new SessionManager();
      setUser(null);
      setTenants([]);
      setCurrentTenant(null);
      sessionManager.clearSession();
      apiService.setTenantId(null);
      if (typeof window !== "undefined") {
        window.location.href = "/login";
      }
    }
  };

  const syncTenantList = async (): Promise<Tenant[]> => {
    try {
      const fresh = (await apiService.refreshTenants()) as Tenant[];
      setTenants(fresh);
      const tid = apiService.getTenantId();
      const current = fresh.find((t) => t.id === tid) || null;
      if (current) {
        setCurrentTenant(current);
      } else if (fresh.length > 0 && tid) {
        // The selected company is gone (access removed): reopen a valid one.
        apiService.setTenantId(fresh[0].id);
        window.location.assign("/dashboard");
      }
      return fresh;
    } catch {
      return apiService.getUserTenants();
    }
  };

  /**
   * Switch company. Every page, cache and in-memory list belongs to one
   * company, so we reload the app on the new company's dashboard rather than
   * risk showing the previous company's records.
   */
  const switchTenant = async (tenantId: string): Promise<boolean> => {
    try {
      if (tenantId === apiService.getTenantId()) return true;
      const tenant = await apiService.switchTenant(tenantId);
      setCurrentTenant(tenant);
      try {
        // The stored logo belongs to the previous company.
        const sm = new SessionManager();
        const session = sm.getSession();
        if (session?.user) {
          sm.setSession(
            session.token,
            { ...session.user, tenantLogoUrl: tenant?.logo_url || undefined },
            session.expiresAt
              ? Math.floor((session.expiresAt - Date.now()) / 1000)
              : undefined,
            session.refreshToken,
          );
        }
      } catch {}
      if (typeof window !== "undefined") {
        window.location.assign("/dashboard");
      }
      return true;
    } catch (error) {
      return false;
    }
  };

  const addCompany = async (name: string): Promise<Tenant> => {
    const res = await apiService.addLinkedCompany(name);
    await syncTenantList();
    return res.tenant as Tenant;
  };

  const removeCompany = async (tenantId: string): Promise<void> => {
    const res = await apiService.removeLinkedCompany(tenantId);
    const wasCurrent = tenantId === apiService.getTenantId();
    const fresh = (await apiService.refreshTenants()) as Tenant[];
    setTenants(fresh);
    if (wasCurrent) {
      // We were inside the removed company: reopen its main company.
      const next =
        fresh.find((t) => t.id === res?.main_tenant_id) || fresh[0] || null;
      if (next) {
        apiService.setTenantId(next.id);
        window.location.assign("/dashboard");
      }
    }
  };

  const value: AuthContextType = {
    user,
    loading,
    isAuthenticated: !!user,
    tenants,
    currentTenant,
    tauriTenantSync,
    login,
    logout,
    switchTenant,
    refreshTenants: syncTenantList,
    addCompany,
    removeCompany,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
