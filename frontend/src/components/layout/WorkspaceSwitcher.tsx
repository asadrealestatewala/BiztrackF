"use client";

import React, { useMemo, useState } from "react";
import { toast } from "sonner";
import { Building2, Check, ChevronsUpDown, Loader2, Plus, Trash2 } from "lucide-react";
import { Button } from "../ui/button";
import { Input } from "../ui/input";
import { Label } from "../ui/label";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "../ui/dialog";
import { useAuth, type Tenant } from "@/src/contexts/AuthContext";
import { useConfirm } from "@/src/contexts/ConfirmContext";
import { extractErrorMessage } from "@/src/utils/errorUtils";

function companyName(t: Tenant): string {
  return (t.display_name || t.name || "?").trim() || "?";
}

function CompanyMark({ tenant, size = 28 }: { tenant: Tenant; size?: number }) {
  if (tenant.logo_url) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={tenant.logo_url}
        alt=""
        width={size}
        height={size}
        className="shrink-0 rounded-md border border-gray-200 bg-white object-contain"
        style={{ width: size, height: size }}
      />
    );
  }
  const initial = companyName(tenant).trim().charAt(0).toUpperCase();
  return (
    <span
      aria-hidden
      className="flex shrink-0 items-center justify-center rounded-md bg-blue-100 text-xs font-semibold text-blue-800"
      style={{ width: size, height: size }}
    >
      {initial}
    </span>
  );
}

/**
 * Company switcher for owners running several separately registered businesses
 * (for example a garage, a tyre shop and an MOT station). Each company keeps its
 * own records; switching reloads the app in the chosen company.
 */
export default function WorkspaceSwitcher() {
  const { tenants, currentTenant, switchTenant, addCompany, removeCompany } = useAuth();
  const confirm = useConfirm();
  const [manageOpen, setManageOpen] = useState(false);
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [switchingTo, setSwitchingTo] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [name, setName] = useState("");
  const [adding, setAdding] = useState(false);

  const mainId = currentTenant
    ? currentTenant.parent_tenant_id || currentTenant.id
    : null;
  const canAdd = useMemo(
    () => !!mainId && tenants.some((t) => t.id === mainId && t.role === "owner"),
    [tenants, mainId],
  );

  // Nothing to switch and nothing to add: keep the header as it was.
  if (!currentTenant || (tenants.length < 2 && !canAdd)) return null;

  const handleSwitch = async (id: string) => {
    if (id === currentTenant.id) return;
    setSwitchingTo(id);
    const ok = await switchTenant(id);
    if (!ok) {
      setSwitchingTo(null);
      toast.error("Couldn't open that company. Sign out and in again, then try once more.");
    }
  };

  // Extra companies in this group that the owner may remove (never the main one).
  const removable = tenants.filter((t) => !!mainId && t.parent_tenant_id === mainId);

  const handleRemove = async (t: Tenant) => {
    const ok = await confirm({
      title: `Remove ${companyName(t)}?`,
      description: `${companyName(t)} will disappear from your company menu and nobody can use it. Its records are kept, so BizTrack support can restore it if you change your mind.`,
      destructive: true,
      confirmLabel: "Remove company",
    });
    if (!ok) return;
    try {
      setRemovingId(t.id);
      await removeCompany(t.id);
      toast.success(`${companyName(t)} removed`);
    } catch (error) {
      toast.error(extractErrorMessage(error, "Couldn't remove the company. Try again."));
    } finally {
      setRemovingId(null);
    }
  };

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (name.trim().length < 2) return;
    try {
      setAdding(true);
      const created = await addCompany(name.trim());
      toast.success(`${companyName(created)} added. Opening it now.`);
      setAddOpen(false);
      setName("");
      await switchTenant(created.id);
    } catch (error) {
      toast.error(extractErrorMessage(error, "Couldn't add the company. Try again."));
    } finally {
      setAdding(false);
    }
  };

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            variant="outline"
            className="h-10 max-w-[9.5rem] gap-2 px-2 sm:max-w-[18rem]"
            aria-label={`Current company: ${companyName(currentTenant)}. Switch company`}
          >
            {switchingTo ? (
              <Loader2 className="h-4 w-4 shrink-0 animate-spin" />
            ) : (
              <CompanyMark tenant={currentTenant} size={24} />
            )}
            <span className="min-w-0 flex-1 truncate text-left text-sm font-medium">
              {companyName(currentTenant)}
            </span>
            <ChevronsUpDown className="h-4 w-4 shrink-0 text-gray-500" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-72 max-w-[calc(100vw-1rem)]">
          <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">
            Your companies
          </DropdownMenuLabel>
          {tenants.map((t) => {
            const active = t.id === currentTenant.id;
            return (
              <DropdownMenuItem
                key={t.id}
                onSelect={() => void handleSwitch(t.id)}
                disabled={!!switchingTo}
                className="gap-2 py-2"
              >
                <CompanyMark tenant={t} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{companyName(t)}</span>
                  {t.parent_name ? (
                    <span className="block truncate text-xs text-muted-foreground">
                      On {t.parent_name}&apos;s plan
                    </span>
                  ) : null}
                </span>
                {switchingTo === t.id ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : active ? (
                  <Check className="h-4 w-4 text-blue-600" aria-label="Current company" />
                ) : null}
              </DropdownMenuItem>
            );
          })}
          {canAdd ? (
            <>
              <DropdownMenuSeparator />
              <DropdownMenuItem onSelect={() => setAddOpen(true)} className="gap-2 py-2">
                <Plus className="h-4 w-4" />
                <span>Add a company</span>
              </DropdownMenuItem>
              {removable.length > 0 ? (
                <DropdownMenuItem onSelect={() => setManageOpen(true)} className="gap-2 py-2">
                  <Trash2 className="h-4 w-4" />
                  <span>Remove a company</span>
                </DropdownMenuItem>
              ) : null}
            </>
          ) : null}
        </DropdownMenuContent>
      </DropdownMenu>

      <Dialog open={manageOpen} onOpenChange={(o) => !removingId && setManageOpen(o)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Remove a company</DialogTitle>
            <DialogDescription>
              Remove a company you added. Your main company can&apos;t be removed here.
            </DialogDescription>
          </DialogHeader>
          <ul className="divide-y rounded-md border">
            {removable.map((t) => (
              <li key={t.id} className="flex items-center gap-2 px-3 py-2">
                <CompanyMark tenant={t} />
                <span className="min-w-0 flex-1 truncate text-sm font-medium">
                  {companyName(t)}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  className="text-red-600 hover:text-red-700"
                  disabled={!!removingId}
                  onClick={() => void handleRemove(t)}
                >
                  {removingId === t.id ? (
                    <Loader2 className="mr-1 h-4 w-4 animate-spin" />
                  ) : (
                    <Trash2 className="mr-1 h-4 w-4" />
                  )}
                  Remove
                </Button>
              </li>
            ))}
            {removable.length === 0 ? (
              <li className="px-3 py-3 text-sm text-muted-foreground">No added companies left.</li>
            ) : null}
          </ul>
          <DialogFooter>
            <Button variant="outline" onClick={() => setManageOpen(false)} disabled={!!removingId}>
              Done
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={addOpen} onOpenChange={(o) => !adding && setAddOpen(o)}>
        <DialogContent className="sm:max-w-md">
          <form onSubmit={handleAdd}>
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                <Building2 className="h-5 w-5" />
                Add a company
              </DialogTitle>
              <DialogDescription>
                For another business you own, such as a tyre shop or MOT station.
                It gets its own customers, vehicles, invoices, logo and staff, and
                runs on your current plan at no extra cost.
              </DialogDescription>
            </DialogHeader>
            <div className="space-y-2 py-4">
              <Label htmlFor="new-company-name">Company name</Label>
              <Input
                id="new-company-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Smith Tyres Ltd"
                autoFocus
                maxLength={120}
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setAddOpen(false)}
                disabled={adding}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={adding || name.trim().length < 2}>
                {adding ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : null}
                Add company
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
