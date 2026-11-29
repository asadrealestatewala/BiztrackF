"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { MessageCircle, Settings } from "lucide-react";
import { DashboardLayout } from "@/src/components/layout";
import {
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/src/components/ui/tabs";
import { Button } from "@/src/components/ui/button";
import WhatsAppInbox from "@/src/components/whatsapp/WhatsAppInbox";
import WhatsAppBroadcasts from "@/src/components/whatsapp/WhatsAppBroadcasts";
import whatsAppInboxService from "@/src/services/WhatsAppInboxService";
import { usePermissions } from "@/src/hooks/usePermissions";

export default function WhatsAppPage() {
  const { isOwner, hasPermission } = usePermissions();
  const [initialPhone, setInitialPhone] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [connected, setConnected] = useState<boolean | null>(null);
  const [tab, setTab] = useState("inbox");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    setInitialPhone(params.get("phone"));
    if (params.get("tab") === "broadcasts") setTab("broadcasts");
    setReady(true);
    whatsAppInboxService
      .getConfig()
      .then((c) => setConnected(c.configured))
      .catch(() => setConnected(null));
  }, []);

  const canBroadcast =
    isOwner() || hasPermission("crm:whatsapp_broadcasts:view");

  return (
    <DashboardLayout>
      <div className="container mx-auto px-4 py-6 md:px-6 md:py-8">
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="flex items-center gap-2 text-2xl font-bold text-gray-900 md:text-3xl">
                <MessageCircle className="h-7 w-7 text-green-600" />
                WhatsApp
              </h1>
              <p className="text-gray-600">
                Reply to customers and leads, and send marketing broadcasts.
              </p>
            </div>
            {isOwner() && (
              <Button variant="outline" asChild className="gap-2">
                <Link href="/settings">
                  <Settings className="h-4 w-4" /> WhatsApp settings
                </Link>
              </Button>
            )}
          </div>

          {connected === false && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
              WhatsApp isn&apos;t connected for this workspace yet, so messages
              can&apos;t be sent.{" "}
              {isOwner()
                ? "Connect your WhatsApp API in Settings."
                : "Ask the workspace owner to connect it in Settings."}
            </div>
          )}

          <Tabs value={tab} onValueChange={setTab}>
            <TabsList>
              <TabsTrigger value="inbox">Inbox</TabsTrigger>
              {canBroadcast && (
                <TabsTrigger value="broadcasts">Broadcasts</TabsTrigger>
              )}
            </TabsList>
            <TabsContent value="inbox" className="mt-4">
              {ready && <WhatsAppInbox initialPhone={initialPhone} />}
            </TabsContent>
            {canBroadcast && (
              <TabsContent value="broadcasts" className="mt-4">
                <WhatsAppBroadcasts />
              </TabsContent>
            )}
          </Tabs>
        </div>
      </div>
    </DashboardLayout>
  );
}
