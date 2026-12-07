"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { Building2, Link2, Loader2, Plus, Unlink, UserPlus } from "lucide-react";
import { apiService } from "@/src/services/ApiService";
import { extractErrorMessage } from "@/src/utils/errorUtils";
import { useConfirm } from "@/src/contexts/ConfirmContext";
import { Button } from "@/src/components/ui/button";
import { Input } from "@/src/components/ui/input";
import { Label } from "@/src/components/ui/label";
import { Badge } from "@/src/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/src/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/src/components/ui/select";

interface CompanySummary {
  id: string;
  name: string;
  domain?: string;
  isActive: boolean;
}

interface LinkedInfo {
  is_linked: boolean;
  main: CompanySummary;
  linked: CompanySummary[];
  owners: { id: string; email: string; name: string }[];
  max_linked: number;
}

interface Role {
  id: string;
  name: string;
  displayName: string;
}

/**
 * Console card for clients who own several separately registered businesses.
 * Linked companies keep their own records and run on the main company's plan.
 */
export default function LinkedCompaniesCard({
  tenantId,
  tenantName,
  onChanged,
}: {
  tenantId: string;
  tenantName: string;
  onChanged?: () => void;
}) {
  const confirm = useConfirm();
  const [info, setInfo] = useState<LinkedInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);

  const [newName, setNewName] = useState("");
  const [newOwner, setNewOwner] = useState("");

  const [allTenants, setAllTenants] = useState<CompanySummary[]>([]);
  const [mainChoice, setMainChoice] = useState("");

  const [roles, setRoles] = useState<Role[]>([]);
  const [linkEmail, setLinkEmail] = useState("");
  const [linkRole, setLinkRole] = useState("");

  const load = useCallback(async () => {
    try {
      setLoading(true);
      const [res, roleList] = await Promise.all([
        apiService.get<LinkedInfo>(`/admin/tenants/${tenantId}/linked-companies`),
        apiService
          .get<Role[]>(`/admin/tenants/${tenantId}/roles`)
          .catch(() => [] as Role[]),
      ]);
      setInfo(res);
      setRoles(roleList || []);
      const owner = (roleList || []).find((r) => r.name === "owner");
      setLinkRole((cur) => cur || owner?.id || "");
      setNewOwner((cur) => cur || res.owners[0]?.id || "");
    } catch (err) {
      toast.error(extractErrorMessage(err, "Couldn't load linked companies"));
    } finally {
      setLoading(false);
    }
  }, [tenantId]);

  useEffect(() => {
    void load();
  }, [load]);

  const loadTenantsForLinking = async () => {
    if (allTenants.length) return;
    try {
      const list = await apiService.get<any[]>(`/admin/tenants?limit=1000`);
      setAllTenants(
        (list || [])
          // A main company can't itself be linked, so leave linked ones out.
          .filter((t: any) => !t?.settings?.parent_tenant_id)
          .map((t: any) => ({
            id: String(t.id),
            name: t.name,
            domain: t.domain,
            isActive: t.isActive ?? t.is_active ?? true,
          }))
          .filter((t: CompanySummary) => t.id !== tenantId)
          .sort((a: CompanySummary, b: CompanySummary) => a.name.localeCompare(b.name)),
      );
    } catch (err) {
      toast.error(extractErrorMessage(err, "Couldn't load companies"));
    }
  };

  const run = async (key: string, fn: () => Promise<void>) => {
    try {
      setBusy(key);
      await fn();
      await load();
      onChanged?.();
    } catch (err) {
      toast.error(extractErrorMessage(err, "That didn't work. Try again."));
    } finally {
      setBusy(null);
    }
  };

  const addCompany = () =>
    run("add", async () => {
      const res = await apiService.post<{ tenant: CompanySummary }>(
        `/admin/tenants/${tenantId}/linked-companies`,
        { name: newName.trim(), owner_user_id: newOwner || null },
      );
      toast.success(`${res.tenant.name} added and linked`);
      setNewName("");
    });

  const linkToMain = async () => {
    const main = allTenants.find((t) => t.id === mainChoice);
    if (!main) return;
    const ok = await confirm({
      title: "Link to a main company?",
      description: `${tenantName} will run on ${main.name}'s plan at no extra cost. Its records stay separate. If ${tenantName} pays for its own subscription, cancel that in Stripe or PayPal, because linking doesn't stop it.`,
      confirmLabel: "Link company",
    });
    if (!ok) return;
    await run("link", async () => {
      await apiService.put(`/admin/tenants/${tenantId}/main-company`, {
        main_tenant_id: main.id,
      });
      toast.success(`Linked to ${main.name}`);
      setMainChoice("");
    });
  };

  const unlink = async () => {
    if (!info) return;
    const ok = await confirm({
      title: "Unlink this company?",
      description: `${tenantName} will stop running on ${info.main.name}'s plan and start a 14-day trial of its own. Its records and logins are not changed.`,
      destructive: true,
      confirmLabel: "Unlink",
    });
    if (!ok) return;
    await run("unlink", async () => {
      await apiService.delete(`/admin/tenants/${tenantId}/main-company`);
      toast.success("Company unlinked");
    });
  };

  const linkUser = () =>
    run("user", async () => {
      const res = await apiService.post<{ email: string; role: string }>(
        `/admin/tenants/${tenantId}/users/link-existing`,
        { email: linkEmail.trim(), role_id: linkRole },
      );
      toast.success(`${res.email} can now switch to ${tenantName}`);
      setLinkEmail("");
    });

  if (loading && !info) {
    return (
      <Card>
        <CardContent className="flex items-center gap-2 py-6 text-sm text-gray-500">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading linked companies…
        </CardContent>
      </Card>
    );
  }
  if (!info) return null;

  const isMain = !info.is_linked;
  const atLimit = info.linked.length >= info.max_linked;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Link2 className="h-5 w-5" />
          Linked companies
        </CardTitle>
        <CardDescription>
          For clients who own several registered businesses (for example a
          garage, a tyre shop and an MOT station). Each company keeps its own
          records, logo, invoice settings and staff. Linked companies run on the
          main company&apos;s plan at no extra cost, and the owner switches
          between them from the company menu at the top of the app.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        {info.is_linked ? (
          <div className="flex flex-col gap-3 rounded-lg border border-blue-200 bg-blue-50 p-4 text-sm text-blue-900 sm:flex-row sm:items-center sm:justify-between">
            <span>
              Runs on the plan of{" "}
              <Link href={`/admin/tenants/${info.main.id}`} className="font-semibold underline">
                {info.main.name}
              </Link>
              .
            </span>
            <Button variant="outline" size="sm" onClick={unlink} disabled={!!busy}>
              {busy === "unlink" ? (
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              ) : (
                <Unlink className="mr-2 h-4 w-4" />
              )}
              Unlink
            </Button>
          </div>
        ) : null}

        <div>
          <p className="mb-2 text-sm font-medium">
            Companies in this group ({info.linked.length + 1})
          </p>
          <ul className="divide-y rounded-lg border">
            {[info.main, ...info.linked].map((c) => (
              <li key={c.id} className="flex items-center justify-between gap-2 px-3 py-2 text-sm">
                <span className="flex min-w-0 items-center gap-2">
                  <Building2 className="h-4 w-4 shrink-0 text-gray-500" />
                  {c.id === tenantId ? (
                    <span className="truncate font-medium">{c.name}</span>
                  ) : (
                    <Link href={`/admin/tenants/${c.id}`} className="truncate underline">
                      {c.name}
                    </Link>
                  )}
                </span>
                <span className="flex shrink-0 gap-1">
                  {c.id === info.main.id ? <Badge variant="secondary">Main, pays</Badge> : null}
                  {!c.isActive ? <Badge variant="destructive">Inactive</Badge> : null}
                </span>
              </li>
            ))}
          </ul>
        </div>

        <div className="space-y-2">
          <p className="text-sm font-medium">Add a company for this owner</p>
          {info.owners.length === 0 ? (
            <p className="text-sm text-gray-500">
              {info.main.name} has no owner login yet, so there is no one to give a new company to.
            </p>
          ) : atLimit ? (
            <p className="text-sm text-gray-500">
              This group already has the maximum of {info.max_linked} linked companies.
            </p>
          ) : (
            <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
              <div className="space-y-1">
                <Label htmlFor="linked-new-name">Company name</Label>
                <Input
                  id="linked-new-name"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="e.g. Smith MOT Centre Ltd"
                  maxLength={120}
                />
              </div>
              <div className="space-y-1">
                <Label>Owner login</Label>
                <Select value={newOwner} onValueChange={setNewOwner}>
                  <SelectTrigger>
                    <SelectValue placeholder="Choose owner" />
                  </SelectTrigger>
                  <SelectContent>
                    {info.owners.map((o) => (
                      <SelectItem key={o.id} value={o.id}>
                        {o.name} ({o.email})
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <Button onClick={addCompany} disabled={!!busy || newName.trim().length < 2}>
                {busy === "add" ? (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                ) : (
                  <Plus className="mr-2 h-4 w-4" />
                )}
                Add company
              </Button>
            </div>
          )}
        </div>

        {isMain && info.linked.length === 0 ? (
          <div className="space-y-2">
            <p className="text-sm font-medium">Or link this company to a main company</p>
            <p className="text-xs text-gray-500">
              Use this when the client already registered this business separately.
            </p>
            <div className="grid gap-2 sm:grid-cols-[1fr_auto] sm:items-end">
              <Select
                value={mainChoice}
                onValueChange={setMainChoice}
                onOpenChange={(o) => o && void loadTenantsForLinking()}
              >
                <SelectTrigger>
                  <SelectValue placeholder="Choose the main company" />
                </SelectTrigger>
                <SelectContent>
                  {allTenants.length === 0 ? (
                    <div className="px-2 py-1.5 text-sm text-gray-500">Loading…</div>
                  ) : (
                    allTenants.map((t) => (
                      <SelectItem key={t.id} value={t.id}>
                        {t.name}
                      </SelectItem>
                    ))
                  )}
                </SelectContent>
              </Select>
              <Button variant="outline" onClick={linkToMain} disabled={!!busy || !mainChoice}>
                {busy === "link" ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : null}
                Link to main company
              </Button>
            </div>
          </div>
        ) : null}

        <div className="space-y-2">
          <p className="text-sm font-medium">Give an existing login access to {tenantName}</p>
          <p className="text-xs text-gray-500">
            The owner then signs in once and switches between companies. Their
            password doesn&apos;t change.
          </p>
          <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
            <div className="space-y-1">
              <Label htmlFor="linked-user-email">Login email</Label>
              <Input
                id="linked-user-email"
                type="email"
                value={linkEmail}
                onChange={(e) => setLinkEmail(e.target.value)}
                placeholder="owner@example.co.uk"
              />
            </div>
            <div className="space-y-1">
              <Label>Role in {tenantName}</Label>
              <Select value={linkRole} onValueChange={setLinkRole}>
                <SelectTrigger>
                  <SelectValue placeholder="Choose role" />
                </SelectTrigger>
                <SelectContent>
                  {roles.map((r) => (
                    <SelectItem key={r.id} value={r.id}>
                      {r.displayName}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <Button onClick={linkUser} disabled={!!busy || !linkEmail.trim() || !linkRole}>
              {busy === "user" ? (
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              ) : (
                <UserPlus className="mr-2 h-4 w-4" />
              )}
              Give access
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
