import { apiService } from "./ApiService";

export interface WhatsAppConversation {
  phone: string;
  contact_name: string | null;
  last_message: string | null;
  last_direction: "in" | "out";
  last_status: string;
  last_at: string | null;
  unread: number;
  last_inbound_at: string | null;
  can_reply_freely: boolean;
  lead_id: string | null;
  customer_id: string | null;
  opted_out: boolean;
}

export interface WhatsAppMessage {
  id: string;
  direction: "in" | "out";
  phone: string;
  contact_name: string | null;
  body: string | null;
  message_type: string;
  template_name: string | null;
  kind: string;
  status: "sent" | "failed" | "received";
  error: string | null;
  lead_id: string | null;
  customer_id: string | null;
  broadcast_id: string | null;
  read_at: string | null;
  created_at: string | null;
}

export interface WhatsAppThread {
  phone: string;
  contact_name: string | null;
  lead_id: string | null;
  customer_id: string | null;
  last_inbound_at: string | null;
  can_reply_freely: boolean;
  opted_out: boolean;
  messages: WhatsAppMessage[];
}

export type BroadcastAudience = "customers" | "leads" | "both";

export interface WhatsAppBroadcast {
  id: string;
  name: string;
  template_name: string;
  language: string | null;
  body_params: string[];
  audience: BroadcastAudience;
  status: "queued" | "sending" | "completed" | "failed";
  total_recipients: number;
  sent_count: number;
  failed_count: number;
  skipped_count: number;
  error: string | null;
  created_at: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface BroadcastPreview {
  total_with_phone: number;
  opted_out: number;
  will_send: number;
  max_recipients: number;
  sample: { name: string; phone: string }[];
}

export interface ReplyPayload {
  message?: string;
  template?: string;
  language?: string;
  body_params?: string[];
}

/** Server times are UTC without a zone suffix. */
export function parseServerDate(value: string | null): Date | null {
  if (!value) return null;
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : value + "Z");
}

class WhatsAppInboxService {
  private base = "/whatsapp";

  listConversations(search?: string): Promise<{
    conversations: WhatsAppConversation[];
    unread_total: number;
  }> {
    const q = search ? `?search=${encodeURIComponent(search)}` : "";
    return apiService.get(`${this.base}/conversations${q}`);
  }

  getThread(phone: string): Promise<WhatsAppThread> {
    return apiService.get(
      `${this.base}/conversations/${encodeURIComponent(phone)}`,
    );
  }

  reply(phone: string, payload: ReplyPayload) {
    return apiService.post(
      `${this.base}/conversations/${encodeURIComponent(phone)}/reply`,
      payload,
    );
  }

  markRead(phone: string) {
    return apiService.post(
      `${this.base}/conversations/${encodeURIComponent(phone)}/read`,
    );
  }

  setOptOut(phone: string, opted_out: boolean) {
    return apiService.put(
      `${this.base}/conversations/${encodeURIComponent(phone)}/opt-out`,
      { opted_out },
    );
  }

  listBroadcasts(): Promise<{ broadcasts: WhatsAppBroadcast[] }> {
    return apiService.get(`${this.base}/broadcasts`);
  }

  previewBroadcast(audience: BroadcastAudience): Promise<BroadcastPreview> {
    return apiService.post(`${this.base}/broadcasts/preview`, { audience });
  }

  createBroadcast(data: {
    name: string;
    template_name: string;
    language?: string;
    body_params: string[];
    audience: BroadcastAudience;
  }): Promise<WhatsAppBroadcast> {
    return apiService.post(`${this.base}/broadcasts`, data);
  }

  getConfig(): Promise<{ configured: boolean; source: string }> {
    return apiService.get(`${this.base}/config`);
  }
}

const whatsAppInboxService = new WhatsAppInboxService();
export default whatsAppInboxService;
