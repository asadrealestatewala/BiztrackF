"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/src/components/ui/dialog";
import { Button } from "@/src/components/ui/button";
import { Badge } from "@/src/components/ui/badge";
import { Input } from "@/src/components/ui/input";
import { Label } from "@/src/components/ui/label";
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
import { AlertCircle, Banknote, Printer } from "lucide-react";
import {
  CustomerService,
  type CustomerAccount,
} from "@/src/services/CustomerService";
import { useCurrency } from "@/src/contexts/CurrencyContext";
import { usePermissions } from "@/src/hooks/usePermissions";
import { extractErrorMessage } from "@/src/utils/errorUtils";

const PAYMENT_METHODS = [
  { value: "cash", label: "Cash" },
  { value: "bank_transfer", label: "Bank transfer" },
  { value: "credit_card", label: "Card" },
  { value: "check", label: "Cheque" },
  { value: "other", label: "Other" },
];

function ukDate(value?: string | null) {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

function todayIso() {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function escapeHtml(s: string) {
  return s.replace(/[&<>"']/g, (c) =>
    c === "&"
      ? "&amp;"
      : c === "<"
        ? "&lt;"
        : c === ">"
          ? "&gt;"
          : c === '"'
            ? "&quot;"
            : "&#39;",
  );
}

type Props = {
  customerId: string | null;
  customerName?: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Called after a payment is recorded, so lists can refresh their balances. */
  onChanged?: () => void;
};

export function CustomerAccountDialog({
  customerId,
  customerName,
  open,
  onOpenChange,
  onChanged,
}: Props) {
  const { formatCurrency } = useCurrency();
  const { canManageInvoices } = usePermissions();
  const [account, setAccount] = useState<CustomerAccount | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [showPayment, setShowPayment] = useState(false);
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("cash");
  const [payDate, setPayDate] = useState(todayIso());
  const [reference, setReference] = useState("");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [paymentError, setPaymentError] = useState<string | null>(null);
  const [paymentDone, setPaymentDone] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!customerId) return;
    setLoading(true);
    setError(null);
    try {
      setAccount(await CustomerService.getCustomerAccount(customerId));
    } catch (e) {
      setError(extractErrorMessage(e) || "Could not load the account.");
    } finally {
      setLoading(false);
    }
  }, [customerId]);

  useEffect(() => {
    if (open && customerId) {
      setAccount(null);
      setShowPayment(false);
      setPaymentDone(null);
      void load();
    }
  }, [open, customerId, load]);

  const resetPaymentForm = () => {
    setAmount("");
    setMethod("cash");
    setPayDate(todayIso());
    setReference("");
    setNotes("");
    setPaymentError(null);
  };

  const submitPayment = async () => {
    if (!customerId) return;
    const value = Number(amount);
    if (!value || value <= 0) {
      setPaymentError("Enter an amount above zero.");
      return;
    }
    if (account && value - account.outstanding > 0.009) {
      setPaymentError(
        `That's more than the ${formatCurrency(account.outstanding)} owed.`,
      );
      return;
    }
    setSaving(true);
    setPaymentError(null);
    try {
      const res = await CustomerService.recordCustomerPayment(customerId, {
        amount: Math.round(value * 100) / 100,
        paymentMethod: method,
        paymentDate: payDate ? `${payDate}T12:00:00` : undefined,
        reference: reference.trim() || undefined,
        notes: notes.trim() || undefined,
      });
      setAccount(res.account);
      setPaymentDone(
        `${formatCurrency(value)} recorded against ${res.allocations
          .map((a) => a.invoiceNumber)
          .join(", ")}.`,
      );
      setShowPayment(false);
      resetPaymentForm();
      onChanged?.();
    } catch (e) {
      setPaymentError(extractErrorMessage(e) || "Could not record the payment.");
    } finally {
      setSaving(false);
    }
  };

  const printStatement = () => {
    if (!account) return;
    const rows = account.statement
      .map(
        (e) => `<tr>
          <td>${ukDate(e.date)}</td>
          <td>${escapeHtml(e.description)}${e.reference && e.type === "payment" ? ` <small>(${escapeHtml(e.reference)})</small>` : ""}</td>
          <td class="n">${e.debit ? formatCurrency(e.debit) : ""}</td>
          <td class="n">${e.credit ? formatCurrency(e.credit) : ""}</td>
          <td class="n">${formatCurrency(e.balance)}</td>
        </tr>`,
      )
      .join("");
    const w = window.open("", "_blank", "width=900,height=700");
    if (!w) return;
    w.document.write(`<!DOCTYPE html><html><head><title>Statement – ${escapeHtml(account.customerName)}</title>
      <style>
        body{font-family:Arial,Helvetica,sans-serif;color:#111;margin:32px}
        h1{font-size:20px;margin:0 0 4px} p{margin:2px 0;color:#444}
        table{width:100%;border-collapse:collapse;margin-top:16px;font-size:13px}
        th,td{border-bottom:1px solid #ddd;padding:6px 8px;text-align:left}
        th{background:#f5f5f5} .n{text-align:right;white-space:nowrap}
        .sum{margin-top:16px;font-size:14px} .sum b{font-size:16px}
      </style></head><body>
      <h1>Account statement</h1>
      <p>${escapeHtml(account.customerName)}</p>
      <p>Printed ${ukDate(new Date().toISOString())}</p>
      <table><thead><tr><th>Date</th><th>Details</th><th class="n">Charged</th><th class="n">Paid</th><th class="n">Balance</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="5">No invoices yet.</td></tr>'}</tbody></table>
      <div class="sum">
        <p>Total invoiced: ${formatCurrency(account.totalInvoiced)}</p>
        <p>Total paid: ${formatCurrency(account.totalPaid)}</p>
        <p><b>Balance owed: ${formatCurrency(account.outstanding)}</b></p>
      </div>
      <script>window.onload=function(){window.print()}</script>
      </body></html>`);
    w.document.close();
  };

  const title = account?.customerName || customerName || "Customer";

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-4xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Account – {title}</DialogTitle>
          <DialogDescription>
            Every invoice adds to the balance and every payment takes it off.
            Cancelled and void invoices are left out.
          </DialogDescription>
        </DialogHeader>

        {loading && !account ? (
          <div className="flex items-center justify-center py-10">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-gray-900" />
          </div>
        ) : error ? (
          <div className="flex items-center gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">
            <AlertCircle className="h-4 w-4" />
            {error}
            <Button variant="outline" size="sm" className="ml-auto" onClick={load}>
              Try again
            </Button>
          </div>
        ) : account ? (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <div className="rounded-lg border p-3">
                <div className="text-xs text-muted-foreground">Balance owed</div>
                <div
                  className={`text-xl font-semibold ${account.outstanding > 0 ? "text-red-600" : "text-green-600"}`}
                >
                  {formatCurrency(account.outstanding)}
                </div>
              </div>
              <div className="rounded-lg border p-3">
                <div className="text-xs text-muted-foreground">Overdue</div>
                <div
                  className={`text-xl font-semibold ${account.overdue > 0 ? "text-amber-600" : ""}`}
                >
                  {formatCurrency(account.overdue)}
                </div>
              </div>
              <div className="rounded-lg border p-3">
                <div className="text-xs text-muted-foreground">Total invoiced</div>
                <div className="text-xl font-semibold">
                  {formatCurrency(account.totalInvoiced)}
                </div>
              </div>
              <div className="rounded-lg border p-3">
                <div className="text-xs text-muted-foreground">
                  {account.creditLimit > 0 ? "Credit left" : "Total paid"}
                </div>
                <div
                  className={`text-xl font-semibold ${account.creditLimit > 0 && (account.availableCredit ?? 0) < 0 ? "text-red-600" : ""}`}
                >
                  {account.creditLimit > 0
                    ? formatCurrency(account.availableCredit ?? 0)
                    : formatCurrency(account.totalPaid)}
                </div>
                {account.creditLimit > 0 && (
                  <div className="text-xs text-muted-foreground">
                    of {formatCurrency(account.creditLimit)} limit
                  </div>
                )}
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              {canManageInvoices() && account.outstanding > 0 && (
                <Button
                  onClick={() => {
                    resetPaymentForm();
                    setPaymentDone(null);
                    setShowPayment((v) => !v);
                  }}
                >
                  <Banknote className="mr-2 h-4 w-4" />
                  Record payment
                </Button>
              )}
              <Button variant="outline" onClick={printStatement}>
                <Printer className="mr-2 h-4 w-4" />
                Print statement
              </Button>
            </div>

            {paymentDone && (
              <div className="rounded-md border border-green-200 bg-green-50 p-3 text-sm text-green-700">
                {paymentDone}
              </div>
            )}

            {showPayment && (
              <div className="space-y-3 rounded-lg border bg-muted/30 p-4">
                <div className="text-sm text-muted-foreground">
                  The payment is put against the oldest unpaid invoices first.
                </div>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                  <div className="space-y-1">
                    <Label htmlFor="acct-pay-amount">Amount</Label>
                    <Input
                      id="acct-pay-amount"
                      type="number"
                      inputMode="decimal"
                      min="0"
                      step="0.01"
                      value={amount}
                      onChange={(e) => setAmount(e.target.value)}
                      placeholder={account.outstanding.toFixed(2)}
                    />
                    <button
                      type="button"
                      className="text-xs text-blue-600 hover:underline"
                      onClick={() => setAmount(account.outstanding.toFixed(2))}
                    >
                      Pay full balance ({formatCurrency(account.outstanding)})
                    </button>
                  </div>
                  <div className="space-y-1">
                    <Label>Method</Label>
                    <Select value={method} onValueChange={setMethod}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {PAYMENT_METHODS.map((m) => (
                          <SelectItem key={m.value} value={m.value}>
                            {m.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="acct-pay-date">Date paid</Label>
                    <Input
                      id="acct-pay-date"
                      type="date"
                      value={payDate}
                      onChange={(e) => setPayDate(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="acct-pay-ref">Reference</Label>
                    <Input
                      id="acct-pay-ref"
                      value={reference}
                      onChange={(e) => setReference(e.target.value)}
                      placeholder="e.g. BACS ref"
                    />
                  </div>
                  <div className="space-y-1 md:col-span-2">
                    <Label htmlFor="acct-pay-notes">Notes</Label>
                    <Input
                      id="acct-pay-notes"
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                    />
                  </div>
                </div>
                {paymentError && (
                  <div className="text-sm text-red-600">{paymentError}</div>
                )}
                <div className="flex gap-2">
                  <Button onClick={submitPayment} disabled={saving}>
                    {saving ? "Saving…" : "Save payment"}
                  </Button>
                  <Button
                    variant="outline"
                    onClick={() => setShowPayment(false)}
                    disabled={saving}
                  >
                    Cancel
                  </Button>
                </div>
              </div>
            )}

            <div>
              <h3 className="mb-2 font-medium">Unpaid invoices</h3>
              {account.openInvoices.length === 0 ? (
                <div className="text-sm text-muted-foreground">
                  Nothing owed. All invoices are paid.
                </div>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Invoice</TableHead>
                      <TableHead>Date</TableHead>
                      <TableHead>Due</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead className="text-right">Total</TableHead>
                      <TableHead className="text-right">Paid</TableHead>
                      <TableHead className="text-right">Owed</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {account.openInvoices.map((inv) => {
                      const overdue =
                        inv.dueDate && new Date(inv.dueDate) < new Date();
                      return (
                        <TableRow key={inv.id}>
                          <TableCell className="font-mono text-sm">
                            {inv.invoiceNumber}
                            {inv.vehicleReg && (
                              <div className="text-xs text-muted-foreground">
                                {inv.vehicleReg}
                              </div>
                            )}
                          </TableCell>
                          <TableCell>{ukDate(inv.issueDate)}</TableCell>
                          <TableCell className={overdue ? "text-amber-600" : ""}>
                            {ukDate(inv.dueDate)}
                          </TableCell>
                          <TableCell>
                            <Badge variant="outline" className="capitalize">
                              {(inv.status || "").replace("_", " ")}
                            </Badge>
                          </TableCell>
                          <TableCell className="text-right">
                            {formatCurrency(inv.total)}
                          </TableCell>
                          <TableCell className="text-right">
                            {formatCurrency(inv.paid)}
                          </TableCell>
                          <TableCell className="text-right font-medium">
                            {formatCurrency(inv.outstanding)}
                          </TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              )}
            </div>

            <div>
              <h3 className="mb-2 font-medium">Statement</h3>
              {account.statement.length === 0 ? (
                <div className="text-sm text-muted-foreground">
                  No invoices for this customer yet.
                </div>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Date</TableHead>
                      <TableHead>Details</TableHead>
                      <TableHead className="text-right">Charged</TableHead>
                      <TableHead className="text-right">Paid</TableHead>
                      <TableHead className="text-right">Balance</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {account.statement.map((e, i) => (
                      <TableRow key={`${e.type}-${e.invoiceId}-${i}`}>
                        <TableCell className="whitespace-nowrap">
                          {ukDate(e.date)}
                        </TableCell>
                        <TableCell>
                          {e.description}
                          {e.type === "payment" && e.reference && (
                            <span className="text-xs text-muted-foreground">
                              {" "}
                              ({e.reference})
                            </span>
                          )}
                        </TableCell>
                        <TableCell className="text-right">
                          {e.debit ? formatCurrency(e.debit) : ""}
                        </TableCell>
                        <TableCell className="text-right text-green-700">
                          {e.credit ? formatCurrency(e.credit) : ""}
                        </TableCell>
                        <TableCell className="text-right font-medium">
                          {formatCurrency(e.balance)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </div>
          </div>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

export default CustomerAccountDialog;
