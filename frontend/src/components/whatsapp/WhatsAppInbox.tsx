"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  Ban,
  Check,
  Loader2,
  MessageSquarePlus,
  Search,
  Send,
  AlertTriangle,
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
import whatsAppInboxService, {
  WhatsAppConversation,
  WhatsAppThread,
  parseServerDate,
} from "@/src/services/WhatsAppInboxService";
import { extractErrorMessage } from "@/src/utils/errorUtils";

function formatWhen(value: string | null): string {
  const d = parseServerDate(value);
  if (!d) return "";
  const now = new Date();
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  return d.toLocaleDateString([], { day: "numeric", month: "short" });
}

function displayName(c: { contact_name: string | null; phone: string }) {
  return c.contact_name || `+${c.phone}`;
}

const KIND_LABELS: Record<string, string> = {
  broadcast: "Broadcast",
  invoice: "Invoice",
  mot: "MOT",
  job_card: "Job card",
  report: "Report",
  notification: "Automatic",
};

type Props = { initialPhone?: string | null };

export default function WhatsAppInbox({ initialPhone }: Props) {
  const [conversations, setConversations] = useState<WhatsAppConversation[]>(
    [],
  );
  const [loadingList, setLoadingList] = useState(true);
  const [search, setSearch] = useState("");
  const [activePhone, setActivePhone] = useState<string | null>(
    initialPhone || null,
  );
  const [thread, setThread] = useState<WhatsAppThread | null>(null);
  const [loadingThread, setLoadingThread] = useState(false);
  const [text, setText] = useState("");
  const [useTemplate, setUseTemplate] = useState(false);
  const [templateName, setTemplateName] = useState("");
  const [templateParams, setTemplateParams] = useState("");
  const [sending, setSending] = useState(false);
  const [newOpen, setNewOpen] = useState(false);
  const [newPhone, setNewPhone] = useState("");
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const loadList = useCallback(async (term: string) => {
    try {
      const data = await whatsAppInboxService.listConversations(term);
      setConversations(data.conversations);
    } catch (error) {
      toast.error(extractErrorMessage(error, "Couldn't load conversations"));
    } finally {
      setLoadingList(false);
    }
  }, []);

  const loadThread = useCallback(async (phone: string, quiet = false) => {
    if (!quiet) setLoadingThread(true);
    try {
      const data = await whatsAppInboxService.getThread(phone);
      setThread(data);
      if (data.messages.some((m) => m.direction === "in" && !m.read_at)) {
        await whatsAppInboxService.markRead(data.phone);
        setConversations((prev) =>
          prev.map((c) => (c.phone === data.phone ? { ...c, unread: 0 } : c)),
        );
      }
    } catch (error) {
      if (!quiet)
        toast.error(extractErrorMessage(error, "Couldn't load messages"));
    } finally {
      if (!quiet) setLoadingThread(false);
    }
  }, []);

  useEffect(() => {
    const handle = setTimeout(() => loadList(search), search ? 300 : 0);
    return () => clearTimeout(handle);
  }, [search, loadList]);

  useEffect(() => {
    const id = setInterval(() => {
      if (document.visibilityState === "visible") loadList(search);
    }, 15000);
    return () => clearInterval(id);
  }, [search, loadList]);

  useEffect(() => {
    if (!activePhone) {
      setThread(null);
      return;
    }
    loadThread(activePhone);
    const id = setInterval(() => {
      if (document.visibilityState === "visible") loadThread(activePhone, true);
    }, 10000);
    return () => clearInterval(id);
  }, [activePhone, loadThread]);

  useEffect(() => {
    if (thread) setUseTemplate(!thread.can_reply_freely);
  }, [thread?.phone, thread?.can_reply_freely]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [thread?.messages.length]);

  const handleSend = async () => {
    if (!thread) return;
    const payload = useTemplate
      ? {
          template: templateName.trim(),
          body_params: templateParams
            .split("|")
            .map((p) => p.trim())
            .filter((p) => p !== ""),
        }
      : { message: text.trim() };
    if (useTemplate ? !payload.template : !payload.message) {
      toast.error(
        useTemplate ? "Enter the template name" : "Write a message first",
      );
      return;
    }
    setSending(true);
    try {
      await whatsAppInboxService.reply(thread.phone, payload);
      setText("");
      setTemplateParams("");
      await loadThread(thread.phone, true);
      loadList(search);
    } catch (error) {
      toast.error(extractErrorMessage(error, "The message wasn't sent"));
    } finally {
      setSending(false);
    }
  };

  const handleOptOut = async () => {
    if (!thread) return;
    try {
      await whatsAppInboxService.setOptOut(thread.phone, !thread.opted_out);
      setThread({ ...thread, opted_out: !thread.opted_out });
      toast.success(
        thread.opted_out
          ? "This number will get marketing messages again"
          : "This number won't get marketing broadcasts",
      );
    } catch (error) {
      toast.error(extractErrorMessage(error));
    }
  };

  const startNew = () => {
    const phone = newPhone.trim();
    if (phone.replace(/\D/g, "").length < 8) {
      toast.error("Enter the number with its country code");
      return;
    }
    setNewOpen(false);
    setNewPhone("");
    setActivePhone(phone);
  };

  const list = (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b p-3">
        <div className="relative flex-1">
          <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-gray-400" />
          <Input
            aria-label="Search conversations"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search name, number or text"
            className="pl-8"
          />
        </div>
        <Button
          variant="outline"
          size="icon"
          onClick={() => setNewOpen(true)}
          title="New message"
          aria-label="New message"
        >
          <MessageSquarePlus className="h-4 w-4" />
        </Button>
      </div>
      <div className="flex-1 overflow-y-auto">
        {loadingList ? (
          <div className="flex items-center gap-2 p-4 text-sm text-gray-500">
            <Loader2 className="h-4 w-4 animate-spin" /> Loading
          </div>
        ) : conversations.length === 0 ? (
          <div className="p-6 text-center text-sm text-gray-500">
            {search
              ? "No conversations match your search."
              : "No WhatsApp messages yet. Messages you send and receive will appear here."}
          </div>
        ) : (
          conversations.map((c) => (
            <button
              key={c.phone}
              type="button"
              onClick={() => setActivePhone(c.phone)}
              className={`flex w-full items-start gap-3 border-b px-3 py-3 text-left hover:bg-gray-50 ${
                thread?.phone === c.phone ? "bg-green-50" : ""
              }`}
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`truncate text-sm ${c.unread ? "font-semibold" : "font-medium"}`}
                  >
                    {displayName(c)}
                  </span>
                  <span className="shrink-0 text-xs text-gray-500">
                    {formatWhen(c.last_at)}
                  </span>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-xs text-gray-600">
                    {c.last_direction === "out" ? "You: " : ""}
                    {c.last_message || ""}
                  </span>
                  {c.unread > 0 && (
                    <span
                      className={
                        "flex h-5 min-w-5 shrink-0 items-center justify-center " +
                        "rounded-full bg-green-600 px-1.5 text-xs text-white"
                      }
                    >
                      {c.unread}
                    </span>
                  )}
                </div>
              </div>
            </button>
          ))
        )}
      </div>
    </div>
  );

  const threadView = !activePhone ? (
    <div className="flex h-full items-center justify-center p-6 text-center text-sm text-gray-500">
      Choose a conversation, or start a new message.
    </div>
  ) : loadingThread && !thread ? (
    <div className="flex h-full items-center justify-center text-sm text-gray-500">
      <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading messages
    </div>
  ) : thread ? (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b p-3">
        <Button
          variant="ghost"
          size="icon"
          className="md:hidden"
          onClick={() => setActivePhone(null)}
          aria-label="Back to conversations"
        >
          <ArrowLeft className="h-4 w-4" />
        </Button>
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium">{displayName(thread)}</p>
          <p className="text-xs text-gray-500">+{thread.phone}</p>
        </div>
        {thread.lead_id && (
          <Button variant="outline" size="sm" asChild>
            <Link href={`/crm/leads/${thread.lead_id}`}>Open lead</Link>
          </Button>
        )}
        {thread.customer_id && (
          <span className="rounded-full bg-blue-50 px-2 py-0.5 text-xs text-blue-700">
            Customer
          </span>
        )}
        <Button
          variant="ghost"
          size="sm"
          onClick={handleOptOut}
          className="gap-1.5"
        >
          {thread.opted_out ? (
            <Check className="h-4 w-4" />
          ) : (
            <Ban className="h-4 w-4" />
          )}
          {thread.opted_out ? "Allow marketing" : "Stop marketing"}
        </Button>
      </div>
      {thread.opted_out && (
        <div className="border-b bg-amber-50 px-3 py-2 text-xs text-amber-800">
          This number opted out of marketing. Broadcasts skip it, but you can
          still reply.
        </div>
      )}
      <div className="flex-1 space-y-2 overflow-y-auto bg-gray-50 p-3">
        {thread.messages.length === 0 && (
          <p className="py-8 text-center text-sm text-gray-500">
            No messages with this number yet.
          </p>
        )}
        {thread.messages.map((m) => (
          <div
            key={m.id}
            className={`flex ${m.direction === "out" ? "justify-end" : "justify-start"}`}
          >
            <div
              className={`max-w-[85%] rounded-lg px-3 py-2 text-sm shadow-sm ${
                m.direction === "out"
                  ? m.status === "failed"
                    ? "border border-red-200 bg-red-50"
                    : "bg-green-100"
                  : "bg-white"
              }`}
            >
              {m.direction === "out" && KIND_LABELS[m.kind] && (
                <p className="mb-0.5 text-[11px] font-medium text-gray-500">
                  {KIND_LABELS[m.kind]}
                </p>
              )}
              <p className="whitespace-pre-wrap break-words">{m.body}</p>
              <p className="mt-1 text-right text-[11px] text-gray-500">
                {formatWhen(m.created_at)}
                {m.status === "failed" && (
                  <span className="ml-1 text-red-600" title={m.error || ""}>
                    Not sent
                  </span>
                )}
              </p>
            </div>
          </div>
        ))}
        <div ref={bottomRef} />
      </div>
      <div className="space-y-2 border-t p-3">
        {!thread.can_reply_freely && (
          <p className="flex items-start gap-1.5 text-xs text-amber-700">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            This contact hasn&apos;t messaged you in the last 24 hours, so
            WhatsApp only allows an approved template.
          </p>
        )}
        {useTemplate ? (
          <div className="grid gap-2 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="wa-reply-template" className="text-xs">
                Approved template name
              </Label>
              <Input
                id="wa-reply-template"
                value={templateName}
                onChange={(e) => setTemplateName(e.target.value)}
                placeholder="e.g. follow_up"
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="wa-reply-params" className="text-xs">
                Template values, separated by |
              </Label>
              <Input
                id="wa-reply-params"
                value={templateParams}
                onChange={(e) => setTemplateParams(e.target.value)}
                placeholder="Ali | Friday 10am"
              />
            </div>
          </div>
        ) : (
          <Textarea
            aria-label="Message"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Type a reply"
            rows={2}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
          />
        )}
        <div className="flex items-center justify-between gap-2">
          {thread.can_reply_freely ? (
            <Button
              variant="link"
              size="sm"
              className="h-auto px-0 text-xs"
              onClick={() => setUseTemplate(!useTemplate)}
            >
              {useTemplate ? "Write a normal reply" : "Send a template instead"}
            </Button>
          ) : (
            <span />
          )}
          <Button onClick={handleSend} disabled={sending} className="gap-2">
            {sending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Send className="h-4 w-4" />
            )}
            Send
          </Button>
        </div>
      </div>
    </div>
  ) : null;

  return (
    <div className="h-[calc(100vh-14rem)] min-h-[480px] overflow-hidden rounded-lg border bg-white">
      <div className="grid h-full md:grid-cols-[320px_1fr]">
        <div
          className={`h-full border-r ${activePhone ? "hidden md:block" : "block"}`}
        >
          {list}
        </div>
        <div className={`h-full ${activePhone ? "block" : "hidden md:block"}`}>
          {threadView}
        </div>
      </div>

      <Dialog open={newOpen} onOpenChange={setNewOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>New WhatsApp message</DialogTitle>
          </DialogHeader>
          <div className="space-y-2">
            <Label htmlFor="wa-new-phone">Phone number</Label>
            <Input
              id="wa-new-phone"
              value={newPhone}
              onChange={(e) => setNewPhone(e.target.value)}
              placeholder="+44 7700 900123"
              onKeyDown={(e) => e.key === "Enter" && startNew()}
            />
            <p className="text-xs text-gray-500">
              To start a conversation, WhatsApp requires an approved template.
            </p>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setNewOpen(false)}>
              Cancel
            </Button>
            <Button onClick={startNew}>Open conversation</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
