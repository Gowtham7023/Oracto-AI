import api from "./api";
import type {
  ConversationDetail,
  ConversationSummary,
} from "../types/api";

export const conversationService = {
  async list(limit = 50): Promise<ConversationSummary[]> {
    const res = await api.get<ConversationSummary[]>("/conversations", {
      params: { limit },
    });
    return res.data;
  },

  async create(title?: string): Promise<ConversationSummary> {
    const res = await api.post<ConversationSummary>("/conversations", {
      title,
    });
    return res.data;
  },

  async get(conversationId: string): Promise<ConversationDetail> {
    const res = await api.get<ConversationDetail>(
      `/conversations/${conversationId}`
    );
    return res.data;
  },

  async remove(conversationId: string): Promise<void> {
    await api.delete(`/conversations/${conversationId}`);
  },
};
