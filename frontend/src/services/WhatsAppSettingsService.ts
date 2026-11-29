import { apiService } from "./ApiService";

export type WhatsAppSource = "workspace" | "server" | "none";

export interface WhatsAppSettings {
  provider: string;
  is_enabled: boolean;
  has_app_key: boolean;
  has_auth_key: boolean;
  app_key_hint: string | null;
  auth_key_hint: string | null;
  sender_number: string | null;
  template_language: string | null;
  mot_confirmation_template: string | null;
  mot_reminder_template: string | null;
  mot_cancellation_template: string | null;
  mot_expired_template: string | null;
  job_card_template: string | null;
  last_test_at: string | null;
  last_test_ok: boolean | null;
  last_test_error: string | null;
  updated_at: string | null;
  webhook_url: string | null;
  has_webhook_secret: boolean;
  last_inbound_at: string | null;
  active_source: WhatsAppSource;
  server_fallback_available: boolean;
}

export interface WhatsAppSettingsUpdate {
  is_enabled?: boolean;
  app_key?: string;
  auth_key?: string;
  sender_number?: string;
  template_language?: string;
  mot_confirmation_template?: string;
  mot_reminder_template?: string;
  mot_cancellation_template?: string;
  mot_expired_template?: string;
  job_card_template?: string;
  webhook_secret?: string;
}

export interface WhatsAppTestResult {
  success: boolean;
  provider_status: string | null;
  error: string | null;
  settings: WhatsAppSettings;
}

class WhatsAppSettingsService {
  private baseUrl = "/whatsapp";

  getSettings(): Promise<WhatsAppSettings> {
    return apiService.get(`${this.baseUrl}/settings`);
  }

  updateSettings(data: WhatsAppSettingsUpdate): Promise<WhatsAppSettings> {
    return apiService.put(`${this.baseUrl}/settings`, data);
  }

  regenerateWebhook(): Promise<WhatsAppSettings> {
    return apiService.post(`${this.baseUrl}/settings/webhook/regenerate`);
  }

  disconnect(): Promise<WhatsAppSettings> {
    return apiService.delete(`${this.baseUrl}/settings`);
  }

  sendTest(phone_number: string, message?: string): Promise<WhatsAppTestResult> {
    return apiService.post(`${this.baseUrl}/settings/test`, {
      phone_number,
      message: message || undefined,
    });
  }
}

const whatsAppSettingsService = new WhatsAppSettingsService();
export default whatsAppSettingsService;
