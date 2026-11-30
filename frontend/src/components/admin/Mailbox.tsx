"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Archive,
  ArchiveRestore,
  ArrowLeft,
  Copy,
  Download,
  Inbox,
  Loader2,
  Mail,
  MailOpen,
  Paperclip,
  Pencil,
  RefreshCw,
  Reply,
  Search,
  Send,
  Star,
  Trash2,
  Undo2,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/src/components/ui/button";
import { Input } from "@/src/components/ui/input";
import { Label } from "@/src/components/ui/label";
import { Textarea } from "@/src/components/ui/textarea";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/src/components/ui/dialog";
import mailboxService, {
  MailConfig,
  MailFolder,
  MailMessage,
  MailThread,
  MailThreadSummary,
  parseServerDate,
} from "@/src/services/MailboxService";
import { extractErrorMessage } from "@/src/utils/errorUtils";

const FOLDERS: { id: MailFolder; label: string; icon: React.ElementType }[] = [
  { id: "inbox", label: "Inbox", icon: Inbox },
  { id: "starred", label: "Starred", icon: Star },
  { id: "sent", label: "Sent", icon: Send },
  { id: "archived", label: "Archived", icon: Archive },
  { id: "trash", label: "Trash", icon: Trash2 },
];

const MAX_ATTACH_BYTES = 7 * 1024 * 1024;

function formatWhen(value: string | null, long = false): string {
  const d = parseServerDate(value);
  if (!d) return "";
  const now = new Date();
  if (long) {
    return d.toLocaleString([], {
      day: "numeric",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  return d.toLocaleDateString([], { day: "numeric", month: "short" });
}

function formatSize(bytes: number | null): string {
  if (!bytes) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function senderLabel(m: MailMessage): string {
  return m.from_name ? `${m.from_name} <${m.from_email}>` : m.from_email;
}

function parseRecipients(value: string): string[] {
  return value
    .split(/[,;\s]+/)
    .map((v) => v.trim())
    .filter(Boolean);
}

function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      resolve(result.slice(result.indexOf(",") + 1));
    };
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

// ---------------------------------------------------------------------------
// Message body: HTML mail is shown in a sandboxed frame with no scripts.
// ---------------------------------------------------------------------------

function MessageBody({ message }: { message: MailMessage }) {
  const [showImages, setShowImages] = useState(false);
  const [height, setHeight] = useState(240);
  const frame = useRef<HTMLIFrameElement>(null);

  const doc = useMemo(() => {
    if (!message.html_body) return null;
    const img = showImages ? "https: data:" : "data:";
    return `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src ${img}; style-src 'unsafe-inline'; font-src data:">
<base target="_blank">
<style>body{margin:0;font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.5;color:#111;word-wrap:break-word}img{max-width:100%;height:auto}a{color:#2563eb}blockquote{margin:0 0 0 4px;padding-left:10px;border-left:3px solid #ddd;color:#555}</style>
</head><body>${message.html_body}</body></html>`;
  }, [message.html_body, showImages]);

  const resize = () => {
    const body = frame.current?.contentDocument?.body;
    if (body) setHeight(Math.min(Math.max(body.scrollHeight + 8, 80), 4000));
  };

  if (!doc) {
    return (
      <pre className="whitespace-pre-wrap break-words font-sans text-sm text-gray-900">
        {message.text_body || "(no content)"}
      </pre>
    );
  }
  return (
    <div className="space-y-2">
      {!showImages && /<img/i.test(message.html_body || "") && (
        <button
          type="button"
          onClick={() => setShowImages(true)}
          className="text-xs text-blue-600 hover:underline"
        >
          Images are hidden to protect your privacy. Show images
        </button>
      )}
      <iframe
        ref={frame}
        title={`Email from ${message.from_email}`}
        sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
        srcDoc={doc}
        onLoad={resize}
        style={{ height }}
        className="w-full border-0 bg-white"
      />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Compose / reply dialog
// ---------------------------------------------------------------------------

type ComposeState = {
  to: string;
  cc: string;
  subject: string;
  text: string;
  thread_id?: string;
  reply_to_message_id?: string;
  heading: string;
};

function ComposeDialog({
  state,
  onClose,
  onSent,
}: {
  state: ComposeState | null;
  onClose: () => void;
  onSent: (threadId: string) => void;
}) {
  const [form, setForm] = useState<ComposeState | null>(state);
  const [files, setFiles] = useState<File[]>([]);
  const [showCc, setShowCc] = useState(false);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    setForm(state);
    setFiles([]);
    setShowCc(!!state?.cc);
  }, [state]);

  if (!state || !form) return null;

  const set = (patch: Partial<ComposeState>) => setForm({ ...form, ...patch });

  const addFiles = (list: FileList | null) => {
    if (!list) return;
    const next = [...files, ...Array.from(list)];
    if (next.reduce((n, f) => n + f.size, 0) > MAX_ATTACH_BYTES) {
      toast.error("Attachments can be 7 MB in total at most");
      return;
    }
    setFiles(next);
  };

  const send = async () => {
    const to = parseRecipients(form.to);
    if (!to.length) {
      toast.error("Add at least one recipient");
      return;
    }
    if (!form.text.trim()) {
      toast.error("Write a message before sending");
      return;
    }
    try {
      setSending(true);
      const attachments = await Promise.all(
        files.map(async (f) => ({
          filename: f.name,
          content_type: f.type || "application/octet-stream",
          content: await readAsBase64(f),
        })),
      );
      const sent = await mailboxService.send({
        to,
        cc: parseRecipients(form.cc),
        subject: form.subject,
        text: form.text,
        thread_id: form.thread_id,
        reply_to_message_id: form.reply_to_message_id,
        attachments,
      });
      toast.success("Email sent");
      onSent(sent.thread_id);
    } catch (e) {
      toast.error(extractErrorMessage(e, "The email could not be sent"));
    } finally {
      setSending(false);
    }
  };

  return (
    <Dialog open onOpenChange={(open) => !open && !sending && onClose()}>
      <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{form.heading}</DialogTitle>
        </DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1">
            <div className="flex items-center justify-between">
              <Label htmlFor="mail-to">To</Label>
              {!showCc && (
                <button
                  type="button"
                  className="text-xs text-blue-600 hover:underline"
                  onClick={() => setShowCc(true)}
                >
                  Add Cc
                </button>
              )}
            </div>
            <Input
              id="mail-to"
              value={form.to}
              onChange={(e) => set({ to: e.target.value })}
              placeholder="name@example.com, another@example.com"
            />
          </div>
          {showCc && (
            <div className="space-y-1">
              <Label htmlFor="mail-cc">Cc</Label>
              <Input
                id="mail-cc"
                value={form.cc}
                onChange={(e) => set({ cc: e.target.value })}
              />
            </div>
          )}
          <div className="space-y-1">
            <Label htmlFor="mail-subject">Subject</Label>
            <Input
              id="mail-subject"
              value={form.subject}
              onChange={(e) => set({ subject: e.target.value })}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="mail-body">Message</Label>
            <Textarea
              id="mail-body"
              rows={12}
              value={form.text}
              onChange={(e) => set({ text: e.target.value })}
            />
          </div>
          <div className="space-y-2">
            <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-blue-600 hover:underline">
              <Paperclip className="h-4 w-4" /> Attach files
              <input
                type="file"
                multiple
                className="hidden"
                onChange={(e) => {
                  addFiles(e.target.files);
                  e.target.value = "";
                }}
              />
            </label>
            {files.map((f, i) => (
              <div
                key={`${f.name}-${i}`}
                className="flex items-center justify-between rounded border bg-gray-50 px-2 py-1 text-sm"
              >
                <span className="truncate">
                  {f.name}{" "}
                  <span className="text-gray-500">({formatSize(f.size)})</span>
                </span>
                <button
                  type="button"
                  aria-label={`Remove ${f.name}`}
                  onClick={() => setFiles(files.filter((_, j) => j !== i))}
                >
                  <X className="h-4 w-4 text-gray-500" />
                </button>
              </div>
            ))}
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={sending}>
            Cancel
          </Button>
          <Button onClick={send} disabled={sending} className="gap-2">
            {sending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Send className="h-4 w-4" />
            )}
            Send email
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------
// Mailbox
// ---------------------------------------------------------------------------

export default function Mailbox() {
  const [config, setConfig] = useState<MailConfig | null>(null);
  const [folder, setFolder] = useState<MailFolder>("inbox");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [threads, setThreads] = useState<MailThreadSummary[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [inboxUnread, setInboxUnread] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [thread, setThread] = useState<MailThread | null>(null);
  const [threadLoading, setThreadLoading] = useState(false);
  const [compose, setCompose] = useState<ComposeState | null>(null);

  const loadList = useCallback(
    async (opts?: { quiet?: boolean; append?: boolean }) => {
      try {
        if (!opts?.quiet) setLoading(true);
        const res = await mailboxService.listThreads(
          folder,
          query || undefined,
          opts?.append ? threads.length : 0,
        );
        setThreads((prev) =>
          opts?.append ? [...prev, ...res.threads] : res.threads,
        );
        setHasMore(res.has_more);
        mailboxService
          .counts()
          .then((c) => setInboxUnread(c.inbox_unread))
          .catch(() => undefined);
      } catch (e) {
        if (!opts?.quiet) toast.error(extractErrorMessage(e, "Failed to load mail"));
      } finally {
        setLoading(false);
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [folder, query],
  );

  useEffect(() => {
    mailboxService.config().then(setConfig).catch(() => undefined);
  }, []);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
    const t = setInterval(() => {
      if (document.visibilityState === "visible") loadList({ quiet: true });
    }, 60000);
    return () => clearInterval(t);
  }, [loadList]);

  useEffect(() => {
    const t = setTimeout(() => setQuery(search.trim()), 350);
    return () => clearTimeout(t);
  }, [search]);

  const openThread = useCallback(
    async (id: string) => {
      setSelectedId(id);
      setThreadLoading(true);
      try {
        const t = await mailboxService.getThread(id);
        setThread(t);
        setThreads((prev) =>
          prev.map((x) => (x.thread_id === id ? { ...x, unread: 0 } : x)),
        );
        mailboxService
          .counts()
          .then((c) => setInboxUnread(c.inbox_unread))
          .catch(() => undefined);
      } catch (e) {
        toast.error(extractErrorMessage(e, "Failed to open the conversation"));
        setSelectedId(null);
      } finally {
        setThreadLoading(false);
      }
    },
    [],
  );

  const closeThread = () => {
    setSelectedId(null);
    setThread(null);
  };

  const act = async (
    flags: Parameters<typeof mailboxService.updateThread>[1],
    opts?: { close?: boolean; message?: string },
  ) => {
    if (!selectedId) return;
    try {
      await mailboxService.updateThread(selectedId, flags);
      if (opts?.message) toast.success(opts.message);
      if (opts?.close) closeThread();
      else await openThread(selectedId);
      loadList({ quiet: true });
    } catch (e) {
      toast.error(extractErrorMessage(e, "That didn't work"));
    }
  };

  const deleteForever = async () => {
    if (!selectedId) return;
    if (!window.confirm("Delete this conversation permanently? This can't be undone.")) return;
    try {
      await mailboxService.deleteForever(selectedId);
      toast.success("Conversation deleted");
      closeThread();
      loadList({ quiet: true });
    } catch (e) {
      toast.error(extractErrorMessage(e, "Could not delete the conversation"));
    }
  };

  const startReply = () => {
    if (!thread) return;
    const mailbox = (config?.mailbox || "").toLowerCase();
    const last = thread.messages[thread.messages.length - 1];
    const target =
      last.direction === "in"
        ? [last.from_email]
        : last.to.map((a) => a.email);
    const cc =
      last.direction === "in"
        ? [...last.to, ...last.cc]
            .map((a) => a.email)
            .filter((e) => e.toLowerCase() !== mailbox && e !== last.from_email)
        : [];
    const subject = /^re:/i.test(thread.subject)
      ? thread.subject
      : `Re: ${thread.subject}`;
    const quoted = (last.text_body || "")
      .split("\n")
      .map((l) => `> ${l}`)
      .join("\n");
    setCompose({
      heading: "Reply",
      to: target.join(", "),
      cc: cc.join(", "),
      subject,
      text: `\n\nOn ${formatWhen(last.created_at, true)}, ${senderLabel(last)} wrote:\n${quoted}`,
      thread_id: thread.thread_id,
      reply_to_message_id: last.id,
    });
  };

  const startCompose = () =>
    setCompose({ heading: "New email", to: "", cc: "", subject: "", text: "" });

  const showSetup =
    config && (!config.sending_ready || !config.receiving_ready);

  const listPane = (
    <div
      className={`${selectedId ? "hidden md:flex" : "flex"} min-h-[60vh] flex-col rounded-lg border bg-white md:w-80 lg:w-96 md:shrink-0`}
    >
      <div className="flex items-center gap-2 border-b p-2">
        <div className="relative flex-1">
          <Search className="absolute left-2 top-2.5 h-4 w-4 text-gray-400" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search mail"
            aria-label="Search mail"
            className="pl-8"
          />
        </div>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Refresh"
          onClick={() => loadList()}
        >
          <RefreshCw className="h-4 w-4" />
        </Button>
      </div>
      <div className="flex-1 overflow-y-auto">
        {loading ? (
          <div className="flex justify-center p-8">
            <Loader2 className="h-5 w-5 animate-spin text-gray-400" />
          </div>
        ) : threads.length === 0 ? (
          <div className="p-8 text-center text-sm text-gray-500">
            {query
              ? "No conversations match your search."
              : folder === "inbox"
                ? "Your inbox is empty. New mail to the address above shows up here."
                : "Nothing here yet."}
          </div>
        ) : (
          <ul>
            {threads.map((t) => (
              <li key={t.thread_id}>
                <button
                  type="button"
                  onClick={() => openThread(t.thread_id)}
                  className={`block w-full border-b px-3 py-2.5 text-left hover:bg-gray-50 ${
                    selectedId === t.thread_id ? "bg-blue-50" : ""
                  }`}
                >
                  <div className="flex items-baseline justify-between gap-2">
                    <span
                      className={`truncate text-sm ${t.unread ? "font-bold text-gray-900" : "text-gray-800"}`}
                    >
                      {t.last_direction === "out" && folder !== "sent" ? "You · " : ""}
                      {t.with_name}
                      {t.count > 1 && (
                        <span className="ml-1 font-normal text-gray-500">
                          ({t.count})
                        </span>
                      )}
                    </span>
                    <span className="shrink-0 text-xs text-gray-500">
                      {formatWhen(t.last_at)}
                    </span>
                  </div>
                  <div
                    className={`truncate text-sm ${t.unread ? "font-semibold text-gray-900" : "text-gray-700"}`}
                  >
                    {t.starred && (
                      <Star className="mr-1 inline h-3 w-3 fill-amber-400 text-amber-400" />
                    )}
                    {t.has_attachments && (
                      <Paperclip className="mr-1 inline h-3 w-3 text-gray-500" />
                    )}
                    {t.subject}
                  </div>
                  <div className="truncate text-xs text-gray-500">{t.snippet}</div>
                </button>
              </li>
            ))}
            {hasMore && (
              <li className="p-2 text-center">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => loadList({ append: true })}
                >
                  Load more
                </Button>
              </li>
            )}
          </ul>
        )}
      </div>
    </div>
  );

  const viewPane = (
    <div
      className={`${selectedId ? "flex" : "hidden md:flex"} min-h-[60vh] min-w-0 flex-1 flex-col rounded-lg border bg-white`}
    >
      {!selectedId ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-2 p-8 text-center text-gray-500">
          <Mail className="h-10 w-10 text-gray-300" />
          Select a conversation to read it.
        </div>
      ) : threadLoading || !thread ? (
        <div className="flex flex-1 items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin text-gray-400" />
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-1 border-b p-2">
            <Button
              variant="ghost"
              size="icon"
              className="md:hidden"
              aria-label="Back to the list"
              onClick={closeThread}
            >
              <ArrowLeft className="h-4 w-4" />
            </Button>
            <h2 className="min-w-0 flex-1 truncate px-1 text-base font-semibold">
              {thread.subject}
            </h2>
            {thread.trashed ? (
              <>
                <Button
                  variant="outline"
                  size="sm"
                  className="gap-1"
                  onClick={() =>
                    act({ is_trashed: false }, { close: true, message: "Restored" })
                  }
                >
                  <Undo2 className="h-4 w-4" /> Restore
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  className="gap-1 text-red-600"
                  onClick={deleteForever}
                >
                  <Trash2 className="h-4 w-4" /> Delete forever
                </Button>
              </>
            ) : (
              <>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={thread.starred ? "Remove star" : "Star"}
                  title={thread.starred ? "Remove star" : "Star"}
                  onClick={() => act({ is_starred: !thread.starred })}
                >
                  <Star
                    className={`h-4 w-4 ${thread.starred ? "fill-amber-400 text-amber-400" : ""}`}
                  />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Mark as unread"
                  title="Mark as unread"
                  onClick={() =>
                    act({ is_read: false }, { close: true })
                  }
                >
                  <MailOpen className="h-4 w-4" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={thread.archived ? "Move to inbox" : "Archive"}
                  title={thread.archived ? "Move to inbox" : "Archive"}
                  onClick={() =>
                    act(
                      { is_archived: !thread.archived },
                      {
                        close: true,
                        message: thread.archived ? "Moved to inbox" : "Archived",
                      },
                    )
                  }
                >
                  {thread.archived ? (
                    <ArchiveRestore className="h-4 w-4" />
                  ) : (
                    <Archive className="h-4 w-4" />
                  )}
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Move to trash"
                  title="Move to trash"
                  onClick={() =>
                    act({ is_trashed: true }, { close: true, message: "Moved to trash" })
                  }
                >
                  <Trash2 className="h-4 w-4" />
                </Button>
              </>
            )}
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto p-4">
            {thread.messages.map((m) => (
              <article key={m.id} className="rounded-lg border">
                <header className="flex flex-wrap items-start justify-between gap-2 border-b bg-gray-50 px-3 py-2">
                  <div className="min-w-0 text-sm">
                    <div className="truncate font-semibold text-gray-900">
                      {m.direction === "out"
                        ? `${m.sent_by_name || "BizTrack"} (sent)`
                        : m.from_name || m.from_email}
                    </div>
                    <div className="truncate text-xs text-gray-600">
                      {m.direction === "in" && m.from_name ? `${m.from_email} · ` : ""}
                      to {m.to.map((a) => a.name || a.email).join(", ") || "—"}
                      {m.cc.length > 0 &&
                        ` · cc ${m.cc.map((a) => a.name || a.email).join(", ")}`}
                    </div>
                  </div>
                  <div className="text-xs text-gray-500">
                    {formatWhen(m.created_at, true)}
                  </div>
                </header>
                <div className="p-3">
                  <MessageBody message={m} />
                  {m.attachments.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2 border-t pt-3">
                      {m.attachments.map((a, i) =>
                        m.direction === "in" && a.id ? (
                          <button
                            key={`${a.filename}-${i}`}
                            type="button"
                            className="inline-flex items-center gap-1 rounded border bg-gray-50 px-2 py-1 text-xs hover:bg-gray-100"
                            onClick={() =>
                              mailboxService
                                .downloadAttachment(m.id, i, a.filename)
                                .catch((e) =>
                                  toast.error(
                                    extractErrorMessage(e, "Could not download the file"),
                                  ),
                                )
                            }
                          >
                            <Download className="h-3 w-3" />
                            {a.filename}
                            {a.size ? ` (${formatSize(a.size)})` : ""}
                          </button>
                        ) : (
                          <span
                            key={`${a.filename}-${i}`}
                            className="inline-flex items-center gap-1 rounded border bg-gray-50 px-2 py-1 text-xs text-gray-600"
                          >
                            <Paperclip className="h-3 w-3" />
                            {a.filename}
                            {a.size ? ` (${formatSize(a.size)})` : ""}
                          </span>
                        ),
                      )}
                    </div>
                  )}
                </div>
              </article>
            ))}
          </div>

          {!thread.trashed && (
            <div className="border-t p-3">
              <Button onClick={startReply} className="gap-2">
                <Reply className="h-4 w-4" /> Reply
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-gray-900 md:text-3xl">
            <Mail className="h-7 w-7 text-blue-600" />
            Mailbox
          </h1>
          <p className="text-gray-600">
            {config?.mailbox || "hello@biztrack.uk"} — read, reply and send
            email as BizTrack.
          </p>
        </div>
        <Button onClick={startCompose} className="gap-2">
          <Pencil className="h-4 w-4" /> Compose
        </Button>
      </div>

      {showSetup && config && (
        <div className="space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
          {!config.sending_ready && (
            <p>
              Sending isn&apos;t set up yet: the server has no Resend API key.
            </p>
          )}
          {!config.receiving_ready && (
            <div>
              <p>
                Receiving isn&apos;t set up yet. In Resend, turn on Receiving
                for biztrack.uk, add the MX record, then add a webhook for the
                <code className="mx-1 rounded bg-amber-100 px-1">
                  email.received
                </code>
                event pointing to:
              </p>
              <p className="mt-1 flex flex-wrap items-center gap-2">
                <code className="break-all rounded bg-amber-100 px-1">
                  {config.webhook_url}
                </code>
                <button
                  type="button"
                  className="inline-flex items-center gap-1 text-xs text-amber-900 underline"
                  onClick={() => {
                    navigator.clipboard
                      ?.writeText(config.webhook_url)
                      .then(() => toast.success("Copied"))
                      .catch(() => undefined);
                  }}
                >
                  <Copy className="h-3 w-3" /> Copy
                </button>
              </p>
              <p className="mt-1">
                Then save the webhook&apos;s signing secret as the
                RESEND_WEBHOOK_SECRET secret on GitHub and run a deploy.
              </p>
            </div>
          )}
        </div>
      )}

      <nav
        aria-label="Mail folders"
        className="flex gap-1 overflow-x-auto rounded-lg border bg-white p-1"
      >
        {FOLDERS.map((f) => {
          const Icon = f.icon;
          const active = folder === f.id;
          return (
            <button
              key={f.id}
              type="button"
              onClick={() => {
                setFolder(f.id);
                closeThread();
              }}
              className={`inline-flex shrink-0 items-center gap-2 rounded-md px-3 py-1.5 text-sm ${
                active
                  ? "bg-blue-50 font-semibold text-blue-700"
                  : "text-gray-700 hover:bg-gray-50"
              }`}
            >
              <Icon className="h-4 w-4" />
              {f.label}
              {f.id === "inbox" && inboxUnread > 0 && (
                <span className="rounded-full bg-blue-600 px-1.5 text-xs text-white">
                  {inboxUnread}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      <div className="flex flex-col gap-4 md:flex-row">
        {listPane}
        {viewPane}
      </div>

      <ComposeDialog
        state={compose}
        onClose={() => setCompose(null)}
        onSent={(threadId) => {
          setCompose(null);
          loadList({ quiet: true });
          if (selectedId === threadId) openThread(threadId);
        }}
      />
    </div>
  );
}
