import { apiService } from "./ApiService";

export type MailFolder = "inbox" | "sent" | "starred" | "archived" | "trash";

export interface MailAddress {
  email: string;
  name: string | null;
}

export interface MailAttachment {
  id: string | null;
  filename: string;
  content_type: string | null;
  size: number | null;
}

export interface MailThreadSummary {
  thread_id: string;
  subject: string;
  snippet: string | null;
  with_name: string;
  with_email: string | null;
  last_direction: "in" | "out";
  last_at: string | null;
  count: number;
  unread: number;
  starred: boolean;
  archived: boolean;
  has_attachments: boolean;
}

export interface MailMessage {
  id: string;
  thread_id: string;
  direction: "in" | "out";
  from_email: string;
  from_name: string | null;
  to: MailAddress[];
  cc: MailAddress[];
  subject: string;
  snippet: string | null;
  status: string;
  error: string | null;
  attachments: MailAttachment[];
  is_read: boolean;
  sent_by_name: string | null;
  created_at: string | null;
  text_body?: string | null;
  html_body?: string | null;
}

export interface MailThread {
  thread_id: string;
  subject: string;
  starred: boolean;
  archived: boolean;
  trashed: boolean;
  messages: MailMessage[];
}

export interface MailConfig {
  mailbox: string;
  sending_ready: boolean;
  receiving_ready: boolean;
  webhook_url: string;
}

export interface SendMailInput {
  to: string[];
  cc: string[];
  subject: string;
  text: string;
  thread_id?: string;
  reply_to_message_id?: string;
  attachments: { filename: string; content_type: string; content: string }[];
}

export function parseServerDate(value: string | null): Date | null {
  if (!value) return null;
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : value + "Z");
}

class MailboxService {
  private base = "/admin/mail";

  config(): Promise<MailConfig> {
    return apiService.get(`${this.base}/config`);
  }

  counts(): Promise<{ inbox_unread: number }> {
    return apiService.get(`${this.base}/counts`);
  }

  listThreads(
    folder: MailFolder,
    search?: string,
    offset = 0,
  ): Promise<{ threads: MailThreadSummary[]; has_more: boolean }> {
    const q = new URLSearchParams({ folder, offset: String(offset) });
    if (search) q.set("search", search);
    return apiService.get(`${this.base}/threads?${q.toString()}`);
  }

  getThread(id: string): Promise<MailThread> {
    return apiService.get(`${this.base}/threads/${id}`);
  }

  updateThread(
    id: string,
    flags: {
      is_read?: boolean;
      is_starred?: boolean;
      is_archived?: boolean;
      is_trashed?: boolean;
    },
  ) {
    return apiService.put(`${this.base}/threads/${id}`, flags);
  }

  deleteForever(id: string) {
    return apiService.delete(`${this.base}/threads/${id}`);
  }

  send(input: SendMailInput): Promise<MailMessage> {
    return apiService.post(`${this.base}/send`, input);
  }

  async downloadAttachment(messageId: string, index: number, filename: string) {
    const blob = await apiService.getBlob(
      `${this.base}/messages/${messageId}/attachments/${index}`,
    );
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }
}

const mailboxService = new MailboxService();
export default mailboxService;
