"use client";

import React from "react";
import { SuperAdminGuard } from "@/src/components/guards/PermissionGuard";
import { DashboardLayout } from "@/src/components/layout";
import { useAuth } from "@/src/contexts/AuthContext";
import Mailbox from "@/src/components/admin/Mailbox";

export default function PlatformMailPage() {
  return (
    <SuperAdminGuard>
      <MailContent />
    </SuperAdminGuard>
  );
}

function MailContent() {
  const { user } = useAuth();
  const allowed =
    !user?.platformPermissions ||
    user.platformPermissions.includes("mail.manage");

  return (
    <DashboardLayout>
      <div className="container mx-auto px-4 py-6 md:px-6 md:py-8">
        {allowed ? (
          <Mailbox />
        ) : (
          <div className="rounded-lg border bg-white p-6 text-gray-700">
            Your platform role doesn&apos;t include the mailbox. Ask the
            platform owner for access.
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
