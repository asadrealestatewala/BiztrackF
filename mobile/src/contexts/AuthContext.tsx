import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from 'react';
import { User, LoginCredentials } from '../models/auth';
import { apiService } from '../services/ApiService';
import { SessionManager } from '../services/SessionManager';
import { appCache } from '../services/appCache';
import { resetTenantLogoCache } from '../hooks/useTenantLogo';
import { unregisterStoredPushTokenFromBackend } from '../services/push/expoPush';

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

  useEffect(() => {
    apiService.onUnauthorized = () => {
      setUser(null);
      setTenants([]);
      setCurrentTenant(null);
      appCache.delete('plan_info');
      appCache.delete('dashboard_overview');
    };
    return () => {
      apiService.onUnauthorized = undefined;
    };
  }, []);

  useEffect(() => {
    const initializeAuth = async () => {
      const sessionManager = new SessionManager();
      try {
        if (!(await sessionManager.isSessionValid())) {
          await sessionManager.clearSession();
          setUser(null);
          setTenants([]);
          setCurrentTenant(null);
          return;
        }

        if (await sessionManager.isTokenExpired()) {
          const refreshSuccess = await sessionManager.refreshAccessToken();
          if (!refreshSuccess) {
            await sessionManager.clearSession();
            setUser(null);
            return;
          }
        }

        const sessionUser = await sessionManager.getUser();

        if (sessionUser) {
          const userWithId = {
            ...sessionUser,
            id: sessionUser.userId || sessionUser.id,
          };
          setUser(userWithId as User);

          const storedTenants = apiService.getUserTenants();
          if (storedTenants.length > 0) {
            setTenants(storedTenants);

            const ct = apiService.getCurrentTenant();
            if (ct) {
              setCurrentTenant(ct);
            } else {
              setCurrentTenant(storedTenants[0]);
              apiService.setTenantId(storedTenants[0].id);
            }
          }
          // Pick up companies added since sign-in (e.g. linked from the console).
          void syncTenantList();
        } else {
          await sessionManager.clearSession();
          setUser(null);
        }
      } catch {
        const sessionManagerInner = new SessionManager();
        await sessionManagerInner.clearSession();
        setUser(null);
      } finally {
        setLoading(false);
      }
    };

    initializeAuth();
  }, []);

  const login = async (credentials: LoginCredentials): Promise<boolean> => {
    const response = await apiService.login(credentials);

    if (response.success && response.user) {
      const userWithId = {
        ...response.user,
        id: response.user.userId || response.user.id,
      };
      setUser(userWithId as User);

      const storedTenants = apiService.getUserTenants();
      if (storedTenants.length > 0) {
        setTenants(storedTenants);

        const ct = apiService.getCurrentTenant();
        if (ct) {
          setCurrentTenant(ct);
        }
      }

      return true;
    }
    return false;
  };

  const logout = useCallback(async () => {
    try {
      await unregisterStoredPushTokenFromBackend();
      await apiService.logout();
    } catch {
    } finally {
      const sessionManager = new SessionManager();
      setUser(null);
      setTenants([]);
      setCurrentTenant(null);
      await sessionManager.clearSession();
      apiService.setTenantId(null);
      appCache.delete('plan_info');
      appCache.delete('dashboard_overview');
    }
  }, []);

  const syncTenantList = async (): Promise<Tenant[]> => {
    try {
      const fresh = (await apiService.refreshTenants()) as Tenant[];
      setTenants(fresh);
      const tid = apiService.getTenantId();
      const current = fresh.find((t) => t.id === tid);
      if (current) {
        setCurrentTenant(current);
      } else if (fresh.length > 0) {
        // The selected company is gone (access removed): open a valid one.
        appCache.clear();
        resetTenantLogoCache();
        apiService.setTenantId(fresh[0].id);
        setCurrentTenant(fresh[0]);
      }
      return fresh;
    } catch {
      return apiService.getUserTenants();
    }
  };

  /**
   * Switch company. Cached lists belong to one company, so clear them all; the
   * app remounts its screens for the new company (keyed on the company id).
   */
  const switchTenant = async (tenantId: string): Promise<boolean> => {
    try {
      if (tenantId === apiService.getTenantId()) return true;
      const tenant = await apiService.switchTenant(tenantId);
      appCache.clear();
      resetTenantLogoCache(tenant?.logo_url ?? undefined);
      setCurrentTenant(tenant);
      return true;
    } catch {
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
      const next = fresh.find((t) => t.id === res?.main_tenant_id) || fresh[0];
      if (next) {
        appCache.clear();
        resetTenantLogoCache(next.logo_url ?? undefined);
        apiService.setTenantId(next.id);
        setCurrentTenant(next);
      }
    }
  };

  const value: AuthContextType = {
    user,
    loading,
    isAuthenticated: !!user,
    tenants,
    currentTenant,
    login,
    logout,
    switchTenant,
    refreshTenants: syncTenantList,
    addCompany,
    removeCompany,
  };

  return (
    <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
