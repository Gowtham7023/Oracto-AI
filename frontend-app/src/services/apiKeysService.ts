import api from "./api";
import type {
  ApiKeyProvider,
  ApiKeyStatus,
  ApiKeyTestPayload,
  ApiKeyTestResponse,
  ApiKeyUpsertPayload,
} from "../types/api";

export const apiKeysService = {
  async listKeys(): Promise<ApiKeyStatus[]> {
    const response = await api.get<ApiKeyStatus[]>("/api-keys");
    return response.data;
  },

  async saveKey(
    provider: ApiKeyProvider,
    payload: ApiKeyUpsertPayload
  ): Promise<ApiKeyStatus> {
    const response = await api.put<ApiKeyStatus>(
      `/api-keys/${provider}`,
      payload
    );
    return response.data;
  },

  async deleteKey(provider: ApiKeyProvider): Promise<void> {
    await api.delete(`/api-keys/${provider}`);
  },

  async testConnection(
    provider: ApiKeyProvider,
    payload?: ApiKeyTestPayload
  ): Promise<ApiKeyTestResponse> {
    const response = await api.post<ApiKeyTestResponse>(
      `/api-keys/${provider}/test`,
      payload ?? {}
    );
    return response.data;
  },
};
