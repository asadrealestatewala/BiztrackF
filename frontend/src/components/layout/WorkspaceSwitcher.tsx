"use client";

import React, { useMemo, useState } from "react";
import { toast } from "sonner";
import { Building2, Check, ChevronsUpDown, Loader2, Plus } from "lucide-react";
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
  const { tenants, currentTenant, switchTenant, addCompany } = useAuth();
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
            </>
          ) : null}
        </DropdownMenuContent>
      </DropdownMenu>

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
