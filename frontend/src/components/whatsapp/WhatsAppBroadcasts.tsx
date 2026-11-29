"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Loader2, Megaphone, Plus, Send, Users, X } from "lucide-react";
import { toast } from "sonner";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/src/components/ui/card";
import { Button } from "@/src/components/ui/button";
import { Input } from "@/src/components/ui/input";
import { Label } from "@/src/components/ui/label";
import { Badge } from "@/src/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/src/components/ui/select";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/src/components/ui/alert-dialog";
import whatsAppInboxService, {
  BroadcastAudience,
  BroadcastPreview,
  WhatsAppBroadcast,
  parseServerDate,
} from "@/src/services/WhatsAppInboxService";
import { extractErrorMessage } from "@/src/utils/errorUtils";

const AUDIENCE_LABELS: Record<BroadcastAudience, string> = {
  customers: "All customers",
  leads: "All leads",
  both: "Customers and leads",
};

const STATUS_STYLES: Record<WhatsAppBroadcast["status"], string> = {
  queued: "bg-gray-100 text-gray-700",
  sending: "bg-blue-100 text-blue-800",
  completed: "bg-green-100 text-green-800",
  failed: "bg-red-100 text-red-800",
};

export default function WhatsAppBroadcasts() {
  const [broadcasts, setBroadcasts] = useState<WhatsAppBroadcast[]>([]);
  const [loading, setLoading] = useState(true);
  const [name, setName] = useState("");
  const [audience, setAudience] = useState<BroadcastAudience>("customers");
  const [templateName, setTemplateName] = useState("");
  const [language, setLanguage] = useState("");
  const [params, setParams] = useState<string[]>([]);
  const [preview, setPreview] = useState<BroadcastPreview | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [sending, setSending] = useState(false);

  const load = useCallback(async () => {
    try {
      const data = await whatsAppInboxService.listBroadcasts();
      setBroadcasts(data.broadcasts);
    } catch (error) {
      toast.error(extractErrorMessage(error, "Couldn't load broadcasts"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const active = broadcasts.some(
    (b) => b.status === "queued" || b.status === "sending",
  );
  useEffect(() => {
    if (!active) return;
    const id = setInterval(load, 4000);
    return () => clearInterval(id);
  }, [active, load]);

  useEffect(() => {
    setPreview(null);
  }, [audience]);

  const handleReview = async () => {
    if (!name.trim() || !templateName.trim()) {
      toast.error("Give the broadcast a name and enter the template name.");
      return;
    }
    setPreviewing(true);
    try {
      const data = await whatsAppInboxService.previewBroadcast(audience);
      setPreview(data);
      if (data.will_send === 0) {
        toast.error("No contacts in this audience have a phone number.");
        return;
      }
      setConfirmOpen(true);
    } catch (error) {
      toast.error(extractErrorMessage(error));
    } finally {
      setPreviewing(false);
    }
  };

  const handleSend = async () => {
    setSending(true);
    try {
      await whatsAppInboxService.createBroadcast({
        name: name.trim(),
        template_name: templateName.trim(),
        language: language.trim() || undefined,
        body_params: params.map((p) => p.trim()),
        audience,
      });
      toast.success("Broadcast started. You can follow its progress below.");
      setName("");
      setParams([]);
      setPreview(null);
      setConfirmOpen(false);
      load();
    } catch (error) {
      toast.error(extractErrorMessage(error, "The broadcast didn't start"));
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Megaphone className="h-5 w-5" />
            New broadcast
          </CardTitle>
          <CardDescription className="whitespace-normal">
            Send a marketing message to your customers or leads. WhatsApp
            only allows templates approved on your WhatsApp account for this.
            People who replied STOP, or who you marked as opted out, are
            skipped.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="bc-name">Broadcast name</Label>
              <Input
                id="bc-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Winter MOT offer"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="bc-audience">Send to</Label>
              <Select
                value={audience}
                onValueChange={(v) => setAudience(v as BroadcastAudience)}
              >
                <SelectTrigger id="bc-audience">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {(Object.keys(AUDIENCE_LABELS) as BroadcastAudience[]).map(
                    (key) => (
                      <SelectItem key={key} value={key}>
                        {AUDIENCE_LABELS[key]}
                      </SelectItem>
                    ),
                  )}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="bc-template">Approved template name</Label>
              <Input
                id="bc-template"
                value={templateName}
                onChange={(e) => setTemplateName(e.target.value)}
                placeholder="winter_offer"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="bc-language">Template language</Label>
              <Input
                id="bc-language"
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                placeholder="Same as in Settings (e.g. en)"
              />
            </div>
          </div>

          <div className="space-y-2">
            <div>
              <p className="text-sm font-medium">Template values</p>
              <p className="text-xs text-gray-500">
                One box for each {"{{1}}, {{2}}"} in your template, in order.
                You can use {"{first_name}"}, {"{last_name}"}, {"{name}"} and{" "}
                {"{company}"} to personalise each message.
              </p>
            </div>
            {params.map((value, index) => (
              <div key={index} className="flex items-center gap-2">
                <span className="w-10 shrink-0 text-xs text-gray-500">
                  {`{{${index + 1}}}`}
                </span>
                <Input
                  aria-label={`Template value ${index + 1}`}
                  value={value}
                  onChange={(e) =>
                    setParams(
                      params.map((p, i) => (i === index ? e.target.value : p)),
                    )
                  }
                  placeholder={index === 0 ? "{first_name}" : ""}
                />
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Remove value ${index + 1}`}
                  onClick={() => setParams(params.filter((_, i) => i !== index))}
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>
            ))}
            {params.length < 10 && (
              <Button
                variant="outline"
                size="sm"
                className="gap-1.5"
                onClick={() => setParams([...params, ""])}
              >
                <Plus className="h-4 w-4" /> Add value
              </Button>
            )}
          </div>

          <div className="flex justify-end">
            <Button
              onClick={handleReview}
              disabled={previewing || active}
              className="gap-2"
            >
              {previewing ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Users className="h-4 w-4" />
              )}
              Review and send
            </Button>
          </div>
          {active && (
            <p className="text-right text-xs text-gray-500">
              A broadcast is sending. You can start another when it finishes.
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Past broadcasts</CardTitle>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex items-center gap-2 text-sm text-gray-500">
              <Loader2 className="h-4 w-4 animate-spin" /> Loading
            </div>
          ) : broadcasts.length === 0 ? (
            <p className="text-sm text-gray-500">
              No broadcasts yet. Your first one will show up here with how many
              messages were sent.
            </p>
          ) : (
            <div className="divide-y">
              {broadcasts.map((b) => {
                const done = b.sent_count + b.failed_count + b.skipped_count;
                return (
                  <div
                    key={b.id}
                    className="flex flex-col gap-1 py-3 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-medium">{b.name}</p>
                      <p className="text-xs text-gray-500">
                        {AUDIENCE_LABELS[b.audience]} · {b.template_name} ·{" "}
                        {parseServerDate(b.created_at)?.toLocaleString() || ""}
                      </p>
                      {b.error && (
                        <p className="text-xs text-red-600">{b.error}</p>
                      )}
                    </div>
                    <div className="flex shrink-0 items-center gap-3 text-sm">
                      <span className="text-gray-600">
                        {b.status === "sending"
                          ? `${done} of ${b.total_recipients}`
                          : `${b.sent_count} sent`}
                        {b.failed_count > 0 && `, ${b.failed_count} failed`}
                        {b.skipped_count > 0 &&
                          `, ${b.skipped_count} opted out`}
                      </span>
                      <Badge className={STATUS_STYLES[b.status]}>
                        {b.status}
                      </Badge>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              Send &quot;{name}&quot; to {preview?.will_send ?? 0} contacts?
            </AlertDialogTitle>
            <AlertDialogDescription>
              {AUDIENCE_LABELS[audience]} with a phone number, using the{" "}
              <strong>{templateName}</strong> template.
              {preview && preview.opted_out > 0
                ? ` ${preview.opted_out} opted-out numbers will be skipped.`
                : ""}
              {preview && preview.total_with_phone - preview.opted_out >
              preview.max_recipients
                ? ` Only the first ${preview.max_recipients} will be sent in this broadcast.`
                : ""}{" "}
              Messages can&apos;t be recalled once sent, and WhatsApp may
              charge your account for each one.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {preview && preview.sample.length > 0 && (
            <div className="rounded-md bg-gray-50 p-3 text-xs text-gray-600">
              <p className="mb-1 font-medium">First recipients</p>
              {preview.sample.map((p) => (
                <p key={p.phone}>
                  {p.name || "No name"} · +{p.phone}
                </p>
              ))}
            </div>
          )}
          <AlertDialogFooter>
            <AlertDialogCancel disabled={sending}>Go back</AlertDialogCancel>
            <AlertDialogAction
              onClick={(e) => {
                e.preventDefault();
                handleSend();
              }}
              disabled={sending}
              className="gap-2"
            >
              {sending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Send className="h-4 w-4" />
              )}
              Send broadcast
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
