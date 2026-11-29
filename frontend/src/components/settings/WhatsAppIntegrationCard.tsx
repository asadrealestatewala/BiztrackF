"use client";

import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  Copy,
  Inbox,
  Loader2,
  RefreshCw,
  MessageCircle,
  Save,
  Send,
  Unplug,
  XCircle,
} from "lucide-react";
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
import { Switch } from "@/src/components/ui/switch";
import { Badge } from "@/src/components/ui/badge";
import { Separator } from "@/src/components/ui/separator";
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
import whatsAppSettingsService, {
  WhatsAppSettings,
  WhatsAppSettingsUpdate,
} from "@/src/services/WhatsAppSettingsService";
import { extractErrorMessage } from "@/src/utils/errorUtils";

type TextField =
  | "sender_number"
  | "template_language"
  | "mot_confirmation_template"
  | "mot_reminder_template"
  | "mot_cancellation_template"
  | "mot_expired_template"
  | "job_card_template";

const TEMPLATE_FIELDS: { field: TextField; label: string; hint: string }[] = [
  {
    field: "mot_confirmation_template",
    label: "MOT booking confirmed",
    hint: "mot_reservation",
  },
  { field: "mot_reminder_template", label: "MOT due reminder", hint: "" },
  {
    field: "mot_cancellation_template",
    label: "MOT booking cancelled",
    hint: "",
  },
  { field: "mot_expired_template", label: "MOT expired", hint: "" },
  { field: "job_card_template", label: "Job card update", hint: "" },
];

const EMPTY_FORM: Record<TextField, string> = {
  sender_number: "",
  template_language: "",
  mot_confirmation_template: "",
  mot_reminder_template: "",
  mot_cancellation_template: "",
  mot_expired_template: "",
  job_card_template: "",
};

function formFrom(settings: WhatsAppSettings): Record<TextField, string> {
  const next = { ...EMPTY_FORM };
  (Object.keys(next) as TextField[]).forEach((key) => {
    next[key] = settings[key] || "";
  });
  return next;
}

export default function WhatsAppIntegrationCard() {
  const [settings, setSettings] = useState<WhatsAppSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [appKey, setAppKey] = useState("");
  const [authKey, setAuthKey] = useState("");
  const [enabled, setEnabled] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testPhone, setTestPhone] = useState("");
  const [testing, setTesting] = useState(false);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const [webhookSecret, setWebhookSecret] = useState("");
  const [webhookBusy, setWebhookBusy] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);

  const apply = (data: WhatsAppSettings) => {
    setSettings(data);
    setForm(formFrom(data));
    setEnabled(data.is_enabled);
    setAppKey("");
    setAuthKey("");
    setWebhookSecret("");
  };

  useEffect(() => {
    let cancelled = false;
    whatsAppSettingsService
      .getSettings()
      .then((data) => {
        if (!cancelled) apply(data);
      })
      .catch((error) => {
        if (!cancelled) setLoadError(extractErrorMessage(error));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const hasKeys = !!(settings?.has_app_key && settings?.has_auth_key);
  const willHaveKeys =
    (settings?.has_app_key || appKey.trim() !== "") &&
    (settings?.has_auth_key || authKey.trim() !== "");

  const dirty =
    !!settings &&
    (appKey.trim() !== "" ||
      authKey.trim() !== "" ||
      webhookSecret.trim() !== "" ||
      enabled !== settings.is_enabled ||
      (Object.keys(form) as TextField[]).some(
        (key) => form[key] !== (settings[key] || ""),
      ));

  const handleSave = async () => {
    if (enabled && !willHaveKeys) {
      toast.error("Add both the App Key and the Auth Key to turn this on.");
      return;
    }
    const payload: WhatsAppSettingsUpdate = { ...form, is_enabled: enabled };
    if (appKey.trim()) payload.app_key = appKey.trim();
    if (authKey.trim()) payload.auth_key = authKey.trim();
    if (webhookSecret.trim()) payload.webhook_secret = webhookSecret.trim();
    setSaving(true);
    try {
      const data = await whatsAppSettingsService.updateSettings(payload);
      apply(data);
      toast.success("WhatsApp settings saved");
    } catch (error) {
      toast.error(extractErrorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const copyWebhook = async () => {
    if (!settings?.webhook_url) return;
    try {
      await navigator.clipboard.writeText(settings.webhook_url);
      toast.success("Webhook URL copied");
    } catch {
      toast.error("Couldn't copy. Select the URL and copy it instead.");
    }
  };

  const handleRegenerate = async () => {
    setWebhookBusy(true);
    try {
      const data = await whatsAppSettingsService.regenerateWebhook();
      setSettings(data);
      toast.success(
        settings?.webhook_url
          ? "New URL created. Paste it into BotLinkd, the old one has stopped working."
          : "Webhook URL created",
      );
    } catch (error) {
      toast.error(extractErrorMessage(error));
    } finally {
      setWebhookBusy(false);
    }
  };

  const clearWebhookSecret = async () => {
    setWebhookBusy(true);
    try {
      const data = await whatsAppSettingsService.updateSettings({
        webhook_secret: "",
      });
      apply(data);
      toast.success("Signing secret removed");
    } catch (error) {
      toast.error(extractErrorMessage(error));
    } finally {
      setWebhookBusy(false);
    }
  };

  const handleTest = async () => {
    if (!testPhone.trim()) {
      toast.error("Enter a phone number to send the test to.");
      return;
    }
    setTesting(true);
    try {
      const result = await whatsAppSettingsService.sendTest(testPhone.trim());
      setSettings(result.settings);
      if (result.success) {
        toast.success("Test message sent. Check WhatsApp on that phone.");
      } else {
        toast.error(result.error || "The test message could not be sent.");
      }
    } catch (error) {
      toast.error(extractErrorMessage(error));
    } finally {
      setTesting(false);
    }
  };

  const handleDisconnect = async () => {
    setDisconnecting(true);
    try {
      const data = await whatsAppSettingsService.disconnect();
      apply(data);
      toast.success("WhatsApp disconnected");
    } catch (error) {
      toast.error(extractErrorMessage(error));
    } finally {
      setDisconnecting(false);
      setConfirmDisconnect(false);
    }
  };

  const statusBadge = () => {
    if (!settings) return null;
    if (settings.active_source === "workspace") {
      return (
        <Badge className="bg-green-100 text-green-800 hover:bg-green-100">
          Connected
        </Badge>
      );
    }
    if (settings.active_source === "server") {
      return <Badge variant="outline">Using BizTrack&apos;s shared number</Badge>;
    }
    return <Badge variant="outline">Not connected</Badge>;
  };

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0 flex-1 space-y-1.5">
            <CardTitle className="flex items-center gap-2">
              <MessageCircle className="h-5 w-5" />
              WhatsApp Integration
            </CardTitle>
            <CardDescription className="whitespace-normal">
              Connect your own WhatsApp Business API (BotLinkd) so invoices,
              MOT bookings, job card updates and reports are sent from your
              business number.
            </CardDescription>
          </div>
          {statusBadge()}
        </div>
      </CardHeader>
      <CardContent className="space-y-6">
        {loading ? (
          <div className="flex items-center gap-2 text-sm text-gray-500">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading WhatsApp settings
          </div>
        ) : loadError || !settings ? (
          <p className="text-sm text-red-600">
            Couldn&apos;t load WhatsApp settings. {loadError}
          </p>
        ) : (
          <>
            <div className="flex items-center justify-between gap-4 rounded-lg border p-4">
              <div>
                <Label htmlFor="wa-enabled" className="font-medium">
                  Send WhatsApp from my own number
                </Label>
                <p className="text-sm text-gray-600">
                  {settings.server_fallback_available
                    ? "When this is off, messages go out from BizTrack's shared number."
                    : "When this is off, WhatsApp messages are not sent."}
                </p>
              </div>
              <Switch
                id="wa-enabled"
                checked={enabled}
                onCheckedChange={setEnabled}
              />
            </div>

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="wa-app-key">App Key</Label>
                <Input
                  id="wa-app-key"
                  type="password"
                  autoComplete="off"
                  value={appKey}
                  onChange={(e) => setAppKey(e.target.value)}
                  placeholder={
                    settings.app_key_hint
                      ? `Saved (${settings.app_key_hint})`
                      : ""
                  }
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="wa-auth-key">Auth Key</Label>
                <Input
                  id="wa-auth-key"
                  type="password"
                  autoComplete="off"
                  value={authKey}
                  onChange={(e) => setAuthKey(e.target.value)}
                  placeholder={
                    settings.auth_key_hint
                      ? `Saved (${settings.auth_key_hint})`
                      : ""
                  }
                />
              </div>
              <p className="text-xs text-gray-500 md:col-span-2">
                Find these in your BotLinkd dashboard. They are stored
                encrypted and never shown again. Leave a box empty to keep the
                saved key.
              </p>
              <div className="space-y-2">
                <Label htmlFor="wa-sender">WhatsApp business number</Label>
                <Input
                  id="wa-sender"
                  value={form.sender_number}
                  onChange={(e) =>
                    setForm({ ...form, sender_number: e.target.value })
                  }
                  placeholder="+44 7700 900000"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="wa-language">Template language</Label>
                <Input
                  id="wa-language"
                  value={form.template_language}
                  onChange={(e) =>
                    setForm({ ...form, template_language: e.target.value })
                  }
                  placeholder="en"
                />
              </div>
            </div>

            <div className="space-y-3">
              <div>
                <p className="font-medium">Approved template names</p>
                <p className="text-sm text-gray-600">
                  Automatic messages that you start (MOT reminders, booking
                  confirmations, job card updates) need a template approved on
                  your WhatsApp account. Enter its exact name, or leave it
                  empty to use the default.
                </p>
              </div>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                {TEMPLATE_FIELDS.map(({ field, label, hint }) => (
                  <div className="space-y-2" key={field}>
                    <Label htmlFor={`wa-${field}`}>{label}</Label>
                    <Input
                      id={`wa-${field}`}
                      value={form[field]}
                      onChange={(e) =>
                        setForm({ ...form, [field]: e.target.value })
                      }
                      placeholder={hint}
                    />
                  </div>
                ))}
              </div>
            </div>

            <div className="space-y-3 rounded-lg border p-4">
              <div>
                <p className="flex items-center gap-2 font-medium">
                  <Inbox className="h-4 w-4" />
                  Receive replies in BizTrack
                </p>
                <p className="text-sm text-gray-600">
                  In BotLinkd, open WhatsApp Platform Settings, then Auto Reply
                  Settings, choose <strong>External Webhook</strong> with{" "}
                  <strong>Events Only</strong>, and paste this URL. Customer
                  replies then show up in the WhatsApp inbox.
                </p>
              </div>
              {settings.webhook_url ? (
                <div className="flex flex-col gap-2 sm:flex-row">
                  <Input
                    readOnly
                    aria-label="Webhook URL"
                    value={settings.webhook_url}
                    onFocus={(e) => e.target.select()}
                    className="font-mono text-xs"
                  />
                  <div className="flex gap-2">
                    <Button
                      variant="outline"
                      onClick={copyWebhook}
                      className="gap-2"
                    >
                      <Copy className="h-4 w-4" /> Copy
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={handleRegenerate}
                      disabled={webhookBusy}
                      className="gap-2"
                      title="Create a new URL. The old one stops working."
                    >
                      <RefreshCw className="h-4 w-4" /> New URL
                    </Button>
                  </div>
                </div>
              ) : (
                <Button
                  variant="outline"
                  onClick={handleRegenerate}
                  disabled={webhookBusy}
                  className="gap-2"
                >
                  {webhookBusy ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Inbox className="h-4 w-4" />
                  )}
                  Create webhook URL
                </Button>
              )}
              <div className="space-y-2">
                <Label htmlFor="wa-webhook-secret">
                  Webhook signing secret (optional)
                </Label>
                <div className="flex flex-col gap-2 sm:flex-row">
                  <Input
                    id="wa-webhook-secret"
                    type="password"
                    autoComplete="off"
                    value={webhookSecret}
                    onChange={(e) => setWebhookSecret(e.target.value)}
                    placeholder={
                      settings.has_webhook_secret
                        ? "Saved. Enter a new one to replace it"
                        : "Paste the HMAC secret from BotLinkd"
                    }
                  />
                  {settings.has_webhook_secret && (
                    <Button
                      variant="ghost"
                      onClick={clearWebhookSecret}
                      disabled={webhookBusy}
                    >
                      Remove secret
                    </Button>
                  )}
                </div>
                <p className="text-xs text-gray-500">
                  If you turn on signing in BotLinkd, paste its secret here so
                  BizTrack only accepts messages BotLinkd really sent.
                </p>
              </div>
              {settings.last_inbound_at && (
                <p className="text-xs text-green-700">
                  Last message received{" "}
                  {new Date(settings.last_inbound_at + "Z").toLocaleString()}
                </p>
              )}
            </div>

            <div className="flex flex-wrap justify-end gap-2">
              {hasKeys && (
                <Button
                  variant="outline"
                  onClick={() => setConfirmDisconnect(true)}
                  disabled={saving || disconnecting}
                  className="gap-2"
                >
                  <Unplug className="h-4 w-4" />
                  Disconnect
                </Button>
              )}
              <Button
                onClick={handleSave}
                disabled={!dirty || saving}
                className="gap-2"
              >
                {saving ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Save className="h-4 w-4" />
                )}
                {saving ? "Saving..." : "Save WhatsApp settings"}
              </Button>
            </div>

            {hasKeys && (
              <>
                <Separator />
                <div className="space-y-3">
                  <div>
                    <p className="font-medium">Send a test message</p>
                    <p className="text-sm text-gray-600">
                      Sends a short message with your saved keys so you can
                      check the connection.
                    </p>
                  </div>
                  <div className="flex flex-col gap-2 sm:flex-row">
                    <Input
                      aria-label="Test phone number"
                      value={testPhone}
                      onChange={(e) => setTestPhone(e.target.value)}
                      placeholder="+44 7700 900123"
                      className="sm:max-w-xs"
                    />
                    <Button
                      variant="outline"
                      onClick={handleTest}
                      disabled={testing}
                      className="gap-2"
                    >
                      {testing ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <Send className="h-4 w-4" />
                      )}
                      Send test message
                    </Button>
                  </div>
                  {settings.last_test_at && (
                    <p
                      className={`flex items-start gap-1.5 text-sm ${
                        settings.last_test_ok ? "text-green-700" : "text-red-600"
                      }`}
                    >
                      {settings.last_test_ok ? (
                        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                      ) : (
                        <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
                      )}
                      <span>
                        Last test{" "}
                        {new Date(settings.last_test_at + "Z").toLocaleString()}
                        :{" "}
                        {settings.last_test_ok
                          ? "sent"
                          : settings.last_test_error || "failed"}
                      </span>
                    </p>
                  )}
                </div>
              </>
            )}
          </>
        )}
      </CardContent>

      <AlertDialog open={confirmDisconnect} onOpenChange={setConfirmDisconnect}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Disconnect your WhatsApp number?</AlertDialogTitle>
            <AlertDialogDescription>
              Your saved App Key and Auth Key will be deleted.{" "}
              {settings?.server_fallback_available
                ? "Messages will go out from BizTrack's shared number instead."
                : "WhatsApp messages will stop until you connect again."}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={disconnecting}>
              Keep connected
            </AlertDialogCancel>
            <AlertDialogAction
              onClick={(e) => {
                e.preventDefault();
                handleDisconnect();
              }}
              disabled={disconnecting}
              className="bg-red-600 hover:bg-red-700"
            >
              {disconnecting ? "Disconnecting..." : "Disconnect WhatsApp"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}
