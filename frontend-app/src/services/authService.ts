import api, { getAccessToken, setAccessToken } from "./api";
import type {
  LoginPayload,
  RegisterPayload,
  TokenResponse,
  UserResponse,
} from "../types/api";

export const authService = {
  /**
   * Register a new user account.
   */
  async register(payload: RegisterPayload): Promise<UserResponse> {
    const response = await api.post<UserResponse>("/auth/register", payload);
    return response.data;
  },

  /**
   * Log in with email and password.
   * Stores the returned access token in memory.
   * The backend automatically sets the HTTP-only refresh token cookie.
   */
  async login(payload: LoginPayload): Promise<TokenResponse> {
    const response = await api.post<TokenResponse>("/auth/login", payload);
    setAccessToken(response.data.access_token);
    return response.data;
  },

  /**
   * Retrieve the authenticated user's profile.
   */
  async getMe(): Promise<UserResponse> {
    const response = await api.get<UserResponse>("/auth/me");
    return response.data;
  },

  /**
   * Exchange the HTTP-only refresh cookie for a fresh access token.
   */
  async refresh(): Promise<TokenResponse> {
    const response = await api.post<TokenResponse>("/auth/refresh");
    setAccessToken(response.data.access_token);
    return response.data;
  },

  /**
   * Revoke the current refresh token and clear in-memory state.
   */
  async logout(): Promise<void> {
    try {
      await api.post("/auth/logout");
    } finally {
      setAccessToken(null);
    }
  },

  getAccessToken,
  setAccessToken,
};

export default authService;
