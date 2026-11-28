"use client";

import React, { useCallback, useEffect, useState } from "react";
import { SuperAdminGuard } from "@/src/components/guards/PermissionGuard";
import { DashboardLayout } from "@/src/components/layout";
import { useAuth } from "@/src/contexts/AuthContext";
import { apiService } from "@/src/services/ApiService";
import { extractErrorMessage } from "@/src/utils/errorUtils";
import { toast } from "sonner";
import { Badge } from "@/src/components/ui/badge";
import { Button } from "@/src/components/ui/button";
import { Input } from "@/src/components/ui/input";
import { Label } from "@/src/components/ui/label";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/src/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/src/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/src/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/src/components/ui/table";
import { KeyRound, Loader2, UserPlus } from "lucide-react";

interface Member {
  id: string;
  email: string;
  firstName?: string | null;
  lastName?: string | null;
  platformRole: string | null;
  isActive: boolean;
  lastLogin?: string | null;
}
interface RoleInfo {
  id: string;
  label: string;
  description: string;
}

export default function PlatformTeamPage() {
  return (
    <SuperAdminGuard>
      <TeamContent />
    </SuperAdminGuard>
  );
}

function TeamContent() {
  const { user } = useAuth();
  const canManage =
    !user?.platformPermissions ||
    user.platformPermissions.includes("team.manage");

  const [members, setMembers] = useState<Member[]>([]);
  const [roles, setRoles] = useState<RoleInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [addOpen, setAddOpen] = useState(false);
  const [form, setForm] = useState({
    email: "",
    firstName: "",
    lastName: "",
    platformRole: "support",
  });
  const [saving, setSaving] = useState(false);
  const [credentials, setCredentials] = useState<{
    email: string;
    password: string;
  } | null>(null);

  const load = useCallback(async () => {
    try {
      setLoading(true);
      const res = await apiService.get("/admin/team");
      setMembers(res.members || []);
      setRoles(res.roles || []);
    } catch (e) {
      toast.error(extractErrorMessage(e, "Failed to load the team"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (canManage) load();
    else setLoading(false);
  }, [canManage, load]);

  const roleLabel = (id: string | null) =>
    roles.find((r) => r.id === id)?.label || id || "Platform owner";

  const addMember = async () => {
    if (!form.email.trim()) {
      toast.error("Enter an email address");
      return;
    }
    try {
      setSaving(true);
      const res = await apiService.post("/admin/team", form);
      setAddOpen(false);
      setForm({ email: "", firstName: "", lastName: "", platformRole: "support" });
      if (res.password) {
        setCredentials({ email: res.member.email, password: res.password });
      } else {
        toast.success("Team member added");
      }
      load();
    } catch (e) {
      toast.error(extractErrorMessage(e, "Couldn't add team member"));
    } finally {
      setSaving(false);
    }
  };

  const update = async (m: Member, body: Record<string, unknown>, ok: string) => {
    try {
      setBusyId(m.id);
      await apiService.put(`/admin/team/${m.id}`, body);
      toast.success(ok);
      await load();
    } catch (e) {
      toast.error(extractErrorMessage(e, "Couldn't update team member"));
    } finally {
      setBusyId(null);
    }
  };

  const resetPassword = async (m: Member) => {
    try {
      setBusyId(m.id);
      const res = await apiService.post(`/admin/team/${m.id}/reset-password`, {});
      setCredentials({ email: res.email, password: res.password });
    } catch (e) {
      toast.error(extractErrorMessage(e, "Couldn't reset password"));
    } finally {
      setBusyId(null);
    }
  };

  if (!canManage) {
    return (
      <DashboardLayout>
        <p className="text-muted-foreground">
          Only a platform owner can manage the team.
        </p>
      </DashboardLayout>
    );
  }

  return (
    <DashboardLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-3xl font-bold">Platform Team</h1>
            <p className="text-muted-foreground mt-1">
              Staff who can sign in to this console, each limited to their role.
            </p>
          </div>
          <Button onClick={() => setAddOpen(true)}>
            <UserPlus className="h-4 w-4 mr-2" />
            Add team member
          </Button>
        </div>

        <div className="grid gap-4 md:grid-cols-3">
          {roles.map((r) => (
            <Card key={r.id}>
              <CardHeader className="pb-2">
                <CardTitle className="text-base">{r.label}</CardTitle>
                <CardDescription>{r.description}</CardDescription>
              </CardHeader>
            </Card>
          ))}
        </div>

        <Card>
          <CardContent className="p-0 overflow-x-auto">
            {loading ? (
              <div className="flex justify-center py-12">
                <Loader2 className="h-6 w-6 animate-spin text-primary" />
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Member</TableHead>
                    <TableHead>Role</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Last sign-in</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {members.map((m) => {
                    const isSelf = m.email.toLowerCase() === user?.email?.toLowerCase();
                    return (
                      <TableRow key={m.id}>
                        <TableCell>
                          <div className="font-medium">
                            {[m.firstName, m.lastName].filter(Boolean).join(" ") || m.email}
                            {isSelf && (
                              <span className="ml-2 text-xs text-muted-foreground">(you)</span>
                            )}
                          </div>
                          <div className="text-sm text-muted-foreground">{m.email}</div>
                        </TableCell>
                        <TableCell>
                          <Select
                            value={m.platformRole || "owner"}
                            disabled={busyId === m.id}
                            onValueChange={(v) =>
                              update(m, { platformRole: v }, "Role updated")
                            }
                          >
                            <SelectTrigger className="w-[180px]">
                              <SelectValue>{roleLabel(m.platformRole || "owner")}</SelectValue>
                            </SelectTrigger>
                            <SelectContent>
                              {roles.map((r) => (
                                <SelectItem key={r.id} value={r.id}>
                                  {r.label}
                                </SelectItem>
                              ))}
                            </SelectContent>
                          </Select>
                        </TableCell>
                        <TableCell>
                          <Badge variant={m.isActive ? "default" : "secondary"}>
                            {m.isActive ? "Active" : "Disabled"}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-sm text-muted-foreground">
                          {m.lastLogin ? new Date(m.lastLogin).toLocaleString() : "Never"}
                        </TableCell>
                        <TableCell className="text-right space-x-2 whitespace-nowrap">
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busyId === m.id}
                            onClick={() => resetPassword(m)}
                          >
                            <KeyRound className="h-4 w-4 mr-1" />
                            Reset password
                          </Button>
                          {!isSelf && (
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busyId === m.id}
                              onClick={() =>
                                update(
                                  m,
                                  { isActive: !m.isActive },
                                  m.isActive ? "Access removed" : "Access restored",
                                )
                              }
                            >
                              {m.isActive ? "Remove access" : "Restore access"}
                            </Button>
                          )}
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </div>

      <Dialog open={addOpen} onOpenChange={setAddOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Add team member</DialogTitle>
            <DialogDescription>
              They'll get a temporary password to share with them securely.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label htmlFor="tm-first">First name</Label>
                <Input
                  id="tm-first"
                  value={form.firstName}
                  onChange={(e) => setForm({ ...form, firstName: e.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="tm-last">Last name</Label>
                <Input
                  id="tm-last"
                  value={form.lastName}
                  onChange={(e) => setForm({ ...form, lastName: e.target.value })}
                />
              </div>
            </div>
            <div className="space-y-1">
              <Label htmlFor="tm-email">Email</Label>
              <Input
                id="tm-email"
                type="email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
              />
            </div>
            <div className="space-y-1">
              <Label>Role</Label>
              <Select
                value={form.platformRole}
                onValueChange={(v) => setForm({ ...form, platformRole: v })}
              >
                <SelectTrigger>
                  <SelectValue>{roleLabel(form.platformRole)}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {roles.map((r) => (
                    <SelectItem key={r.id} value={r.id}>
                      {r.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                {roles.find((r) => r.id === form.platformRole)?.description}
              </p>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setAddOpen(false)}>
              Cancel
            </Button>
            <Button onClick={addMember} disabled={saving}>
              {saving && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
              Add member
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!credentials} onOpenChange={(o) => !o && setCredentials(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Temporary password</DialogTitle>
            <DialogDescription>
              Shown once. Copy it now and share it securely with {credentials?.email}.
            </DialogDescription>
          </DialogHeader>
          <div className="rounded-md border bg-muted p-3 font-mono text-lg select-all break-all">
            {credentials?.password}
          </div>
          <p className="text-xs text-muted-foreground">
            They sign in at biztrack.uk/platform.
          </p>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => {
                navigator.clipboard?.writeText(credentials?.password || "");
                toast.success("Copied");
              }}
            >
              Copy
            </Button>
            <Button onClick={() => setCredentials(null)}>Done</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </DashboardLayout>
  );
}
