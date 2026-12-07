import { useCallback, useEffect, useState } from 'react';
import { View, Text, Pressable, ActivityIndicator } from 'react-native';
import {
  WorkshopFormSheet,
  WorkshopFieldLabel,
  WorkshopTextInput,
  WorkshopPrimaryButton,
  WorkshopChipSelect,
  WorkshopOutlineButton,
  WS,
} from '../../../workshop/components/WorkshopChrome';
import { formatMoney } from '../../../banking/bankingFormat';
import { extractErrorMessage } from '../../../../utils/errorUtils';
import type { CustomerAccount } from '../../../../models/crm/customers';
import { getCustomerAccount, recordCustomerPayment } from '../../../../services/crm/CrmMobileService';

const METHODS: { value: string; label: string }[] = [
  { value: 'cash', label: 'Cash' },
  { value: 'bank_transfer', label: 'Bank transfer' },
  { value: 'credit_card', label: 'Card' },
  { value: 'check', label: 'Cheque' },
  { value: 'other', label: 'Other' },
];

function ukDate(value?: string | null): string {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}

function SummaryBox(props: { label: string; value: string; color?: string }) {
  return (
    <View
      style={{
        flexBasis: '48%',
        flexGrow: 1,
        borderWidth: 1,
        borderColor: WS.border,
        borderRadius: 12,
        padding: 10,
      }}
    >
      <Text style={{ fontSize: 11, color: WS.textMuted, fontWeight: '600' }}>{props.label}</Text>
      <Text style={{ fontSize: 18, fontWeight: '800', color: props.color ?? WS.text }}>{props.value}</Text>
    </View>
  );
}

export function CustomerAccountSheet(props: {
  customerId: string | null;
  customerName?: string;
  onClose: () => void;
  onChanged?: () => void;
}) {
  const { customerId } = props;
  const [account, setAccount] = useState<CustomerAccount | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [payOpen, setPayOpen] = useState(false);
  const [amount, setAmount] = useState('');
  const [methodLabel, setMethodLabel] = useState('Cash');
  const [reference, setReference] = useState('');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!customerId) return;
    setLoading(true);
    setError(null);
    try {
      setAccount(await getCustomerAccount(customerId));
    } catch (e) {
      setError(extractErrorMessage(e) || 'Could not load the account.');
    } finally {
      setLoading(false);
    }
  }, [customerId]);

  useEffect(() => {
    if (customerId) {
      setAccount(null);
      setPayOpen(false);
      setMessage(null);
      void load();
    }
  }, [customerId, load]);

  const save = async () => {
    if (!customerId || !account) return;
    const value = Math.round(parseFloat(amount.replace(/[^0-9.]/g, '')) * 100) / 100;
    if (!value || value <= 0) {
      setMessage('Enter an amount above zero.');
      return;
    }
    if (value - account.outstanding > 0.009) {
      setMessage(`That's more than the ${formatMoney(account.outstanding)} owed.`);
      return;
    }
    setSaving(true);
    setMessage(null);
    try {
      const method = METHODS.find((m) => m.label === methodLabel)?.value ?? 'cash';
      const res = await recordCustomerPayment(customerId, {
        amount: value,
        paymentMethod: method,
        reference: reference.trim() || undefined,
      });
      setAccount(res.account);
      setMessage(
        `${formatMoney(value)} recorded against ${res.allocations.map((a) => a.invoiceNumber).join(', ')}.`,
      );
      setPayOpen(false);
      setAmount('');
      setReference('');
      props.onChanged?.();
    } catch (e) {
      setMessage(extractErrorMessage(e) || 'Could not record the payment.');
    } finally {
      setSaving(false);
    }
  };

  const title = `Account – ${account?.customerName || props.customerName || 'Customer'}`;

  return (
    <WorkshopFormSheet
      visible={!!customerId}
      title={title}
      onClose={props.onClose}
      footer={
        payOpen ? (
          <View style={{ gap: 8 }}>
            <WorkshopPrimaryButton
              label={saving ? 'Saving…' : 'Save payment'}
              onPress={() => void save()}
              disabled={saving}
            />
            <WorkshopOutlineButton label="Cancel" onPress={() => setPayOpen(false)} />
          </View>
        ) : (
          <View style={{ gap: 8 }}>
            {account && account.outstanding > 0 ? (
              <WorkshopPrimaryButton
                label="Record payment"
                onPress={() => {
                  setMessage(null);
                  setPayOpen(true);
                }}
              />
            ) : null}
            <WorkshopOutlineButton label="Close" onPress={props.onClose} />
          </View>
        )
      }
    >
      {loading && !account ? (
        <ActivityIndicator color={WS.primary} style={{ marginVertical: 24 }} />
      ) : error ? (
        <View style={{ padding: 12, backgroundColor: WS.dangerBg, borderRadius: 12 }}>
          <Text style={{ color: WS.danger }}>{error}</Text>
          <Pressable onPress={() => void load()} style={{ marginTop: 8 }}>
            <Text style={{ color: WS.primary, fontWeight: '700' }}>Try again</Text>
          </Pressable>
        </View>
      ) : account ? (
        <View>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
            <SummaryBox
              label="Balance owed"
              value={formatMoney(account.outstanding)}
              color={account.outstanding > 0 ? WS.danger : WS.success}
            />
            <SummaryBox
              label="Overdue"
              value={formatMoney(account.overdue)}
              color={account.overdue > 0 ? WS.warning : undefined}
            />
            <SummaryBox label="Total invoiced" value={formatMoney(account.totalInvoiced)} />
            {account.creditLimit > 0 ? (
              <SummaryBox
                label={`Credit left (limit ${formatMoney(account.creditLimit)})`}
                value={formatMoney(account.availableCredit ?? 0)}
                color={(account.availableCredit ?? 0) < 0 ? WS.danger : undefined}
              />
            ) : (
              <SummaryBox label="Total paid" value={formatMoney(account.totalPaid)} />
            )}
          </View>

          {message ? (
            <View style={{ padding: 10, backgroundColor: WS.infoBg, borderRadius: 12, marginBottom: 12 }}>
              <Text style={{ color: WS.text }}>{message}</Text>
            </View>
          ) : null}

          {payOpen ? (
            <View style={{ marginBottom: 12 }}>
              <Text style={{ color: WS.textMuted, marginBottom: 8 }}>
                The payment goes against the oldest unpaid invoices first.
              </Text>
              <WorkshopFieldLabel>Amount (£)</WorkshopFieldLabel>
              <WorkshopTextInput
                value={amount}
                onChangeText={setAmount}
                keyboardType="decimal-pad"
                placeholder={account.outstanding.toFixed(2)}
              />
              <Pressable onPress={() => setAmount(account.outstanding.toFixed(2))} style={{ marginTop: 6 }}>
                <Text style={{ color: WS.primary, fontWeight: '600' }}>
                  Pay full balance ({formatMoney(account.outstanding)})
                </Text>
              </Pressable>
              <View style={{ marginTop: 10 }}>
                <WorkshopChipSelect
                  label="Method"
                  options={METHODS.map((m) => m.label)}
                  value={methodLabel}
                  onChange={setMethodLabel}
                />
              </View>
              <WorkshopFieldLabel>Reference</WorkshopFieldLabel>
              <WorkshopTextInput value={reference} onChangeText={setReference} placeholder="e.g. BACS ref" />
            </View>
          ) : null}

          <Text style={{ fontWeight: '800', color: WS.text, marginBottom: 6 }}>Unpaid invoices</Text>
          {account.openInvoices.length === 0 ? (
            <Text style={{ color: WS.textMuted, marginBottom: 12 }}>Nothing owed. All invoices are paid.</Text>
          ) : (
            account.openInvoices.map((inv) => (
              <View
                key={inv.id}
                style={{
                  flexDirection: 'row',
                  justifyContent: 'space-between',
                  paddingVertical: 8,
                  borderBottomWidth: 1,
                  borderBottomColor: '#f1f5f9',
                }}
              >
                <View style={{ flex: 1 }}>
                  <Text style={{ fontWeight: '700', color: WS.text }}>{inv.invoiceNumber}</Text>
                  <Text style={{ fontSize: 12, color: WS.textMuted }}>
                    {ukDate(inv.issueDate)}
                    {inv.vehicleReg ? ` · ${inv.vehicleReg}` : ''} · {(inv.status || '').replace('_', ' ')}
                  </Text>
                </View>
                <Text style={{ fontWeight: '700', color: WS.danger }}>{formatMoney(inv.outstanding)}</Text>
              </View>
            ))
          )}

          <Text style={{ fontWeight: '800', color: WS.text, marginTop: 14, marginBottom: 6 }}>Statement</Text>
          {account.statement.length === 0 ? (
            <Text style={{ color: WS.textMuted }}>No invoices for this customer yet.</Text>
          ) : (
            account.statement.map((e, i) => (
              <View
                key={`${e.type}-${e.invoiceId}-${i}`}
                style={{
                  flexDirection: 'row',
                  justifyContent: 'space-between',
                  paddingVertical: 8,
                  borderBottomWidth: 1,
                  borderBottomColor: '#f1f5f9',
                }}
              >
                <View style={{ flex: 1, paddingRight: 8 }}>
                  <Text style={{ color: WS.text }}>{e.description}</Text>
                  <Text style={{ fontSize: 12, color: WS.textMuted }}>
                    {ukDate(e.date)}
                    {e.type === 'payment' && e.reference ? ` · ${e.reference}` : ''}
                  </Text>
                </View>
                <View style={{ alignItems: 'flex-end' }}>
                  <Text style={{ fontWeight: '700', color: e.type === 'payment' ? WS.success : WS.text }}>
                    {e.type === 'payment' ? `−${formatMoney(e.credit)}` : `+${formatMoney(e.debit)}`}
                  </Text>
                  <Text style={{ fontSize: 12, color: WS.textMuted }}>Bal {formatMoney(e.balance)}</Text>
                </View>
              </View>
            ))
          )}
        </View>
      ) : null}
    </WorkshopFormSheet>
  );
}
