import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";

import { setOnAuthFailure } from "../services/api";
import { authService } from "../services/authService";
import type {
  LoginPayload,
  RegisterPayload,
  UserResponse,
} from "../types/api";

export interface AuthContextType {
  user: UserResponse | null;
  accessToken: string | null;
  isLoading: boolean;
  login: (payload: LoginPayload) => Promise<void>;
  register: (payload: RegisterPayload) => Promise<UserResponse>;
  logout: () => Promise<void>;
  restoreSession: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserResponse | null>(null);
  const [accessToken, setAccessTokenState] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  // Synchronise state when in-memory access token changes
  const updateToken = useCallback((token: string | null) => {
    setAccessTokenState(token);
    authService.setAccessToken(token);
  }, []);

  /**
   * Session restoration on application mount:
   * 1. Call POST /api/v1/auth/refresh using HTTP-only cookie.
   * 2. Store returned access token in memory.
   * 3. Call GET /api/v1/auth/me to fetch authenticated profile.
   * 4. Clear state if refresh fails.
   */
  const restoreSession = useCallback(async () => {
    setIsLoading(true);
    try {
      const tokenResponse = await authService.refresh();
      updateToken(tokenResponse.access_token);

      const me = await authService.getMe();
      setUser(me);
    } catch {
      updateToken(null);
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  }, [updateToken]);

  // Handle failure callbacks triggered from Axios response interceptor
  useEffect(() => {
    setOnAuthFailure(() => {
      updateToken(null);
      setUser(null);
    });

    return () => {
      setOnAuthFailure(null);
    };
  }, [updateToken]);

  // Initial session restoration
  useEffect(() => {
    restoreSession();
  }, [restoreSession]);

  /**
   * Log in user:
   * 1. Call POST /api/v1/auth/login.
   * 2. Store access token in memory.
   * 3. Fetch user profile from /auth/me.
   */
  const login = useCallback(
    async (payload: LoginPayload): Promise<void> => {
      const tokenResponse = await authService.login(payload);
      updateToken(tokenResponse.access_token);

      const me = await authService.getMe();
      setUser(me);
    },
    [updateToken]
  );

  /**
   * Register a new user:
   * 1. Call POST /api/v1/auth/register.
   */
  const register = useCallback(
    async (payload: RegisterPayload): Promise<UserResponse> => {
      return await authService.register(payload);
    },
    []
  );

  /**
   * Log out user:
   * 1. Call POST /api/v1/auth/logout to revoke backend session and clear cookie.
   * 2. Clear in-memory token and user state.
   */
  const logout = useCallback(async (): Promise<void> => {
    try {
      await authService.logout();
    } finally {
      updateToken(null);
      setUser(null);
    }
  }, [updateToken]);

  const value: AuthContextType = {
    user,
    accessToken,
    isLoading,
    login,
    register,
    logout,
    restoreSession,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextType {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}

export default AuthContext;
