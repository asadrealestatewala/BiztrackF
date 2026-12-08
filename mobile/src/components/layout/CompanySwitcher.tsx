import React, { useMemo, useState } from 'react';
import { ActivityIndicator, Image, Pressable, Text, TextInput, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useAuth, type Tenant } from '../../contexts/AuthContext';
import { appConfirm, appError } from '../../utils/appDialog';
import { extractErrorMessage } from '../../utils/errorUtils';

function companyName(t: Tenant): string {
  return (t.display_name || t.name || '?').trim() || '?';
}

function CompanyMark({ tenant }: { tenant: Tenant }) {
  if (tenant.logo_url) {
    return (
      <Image
        source={{ uri: tenant.logo_url }}
        style={{ width: 28, height: 28, borderRadius: 6, backgroundColor: '#fff' }}
        resizeMode="contain"
      />
    );
  }
  return (
    <View
      style={{
        width: 28,
        height: 28,
        borderRadius: 6,
        backgroundColor: '#dbeafe',
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      <Text style={{ fontWeight: '700', color: '#1e40af', fontSize: 13 }}>
        {companyName(tenant).trim().charAt(0).toUpperCase()}
      </Text>
    </View>
  );
}

/**
 * Company switcher for owners with several registered businesses (garage, tyre
 * shop, MOT station...). Each company keeps its own records; switching reloads
 * every screen in the chosen company.
 */
export function CompanySwitcher({ onSwitched }: { onSwitched?: () => void }) {
  const { tenants, currentTenant, switchTenant, addCompany, removeCompany } = useAuth();
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [showAdd, setShowAdd] = useState(false);
  const [name, setName] = useState('');

  const mainId = currentTenant ? currentTenant.parent_tenant_id || currentTenant.id : null;
  const canAdd = useMemo(
    () => !!mainId && tenants.some((t) => t.id === mainId && t.role === 'owner'),
    [tenants, mainId],
  );

  if (!currentTenant || (tenants.length < 2 && !canAdd)) return null;

  const pick = async (id: string) => {
    if (id === currentTenant.id) {
      setOpen(false);
      return;
    }
    setBusyId(id);
    const ok = await switchTenant(id);
    setBusyId(null);
    if (ok) {
      onSwitched?.();
    } else {
      appError("Couldn't open that company", 'Sign out and in again, then try once more.');
    }
  };

  const askRemove = (t: Tenant) => {
    appConfirm({
      title: `Remove ${companyName(t)}?`,
      message: `${companyName(t)} will disappear from your company menu and nobody can use it. Its records are kept, so BizTrack support can restore it.`,
      confirmLabel: 'Remove',
      destructive: true,
      onConfirm: async () => {
        try {
          setRemovingId(t.id);
          await removeCompany(t.id);
        } catch (e) {
          appError("Couldn't remove the company", extractErrorMessage(e, 'Try again.'));
        } finally {
          setRemovingId(null);
        }
      },
    });
  };

  const add = async () => {
    if (name.trim().length < 2) return;
    try {
      setAdding(true);
      const created = await addCompany(name.trim());
      setName('');
      setShowAdd(false);
      await pick(created.id);
    } catch (e) {
      appError("Couldn't add the company", extractErrorMessage(e, 'Try again.'));
    } finally {
      setAdding(false);
    }
  };

  return (
    <View className="mt-3">
      <Pressable
        onPress={() => setOpen((v) => !v)}
        accessibilityRole="button"
        accessibilityLabel={`Current company: ${companyName(currentTenant)}. Switch company`}
        className="flex-row items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 active:bg-slate-100"
      >
        <CompanyMark tenant={currentTenant} />
        <View style={{ flex: 1 }}>
          <Text className="text-xs text-slate-500">Company</Text>
          <Text className="font-semibold text-slate-800" numberOfLines={1}>
            {companyName(currentTenant)}
          </Text>
        </View>
        <Ionicons name={open ? 'chevron-up' : 'chevron-down'} size={18} color="#64748b" />
      </Pressable>

      {open ? (
        <View className="mt-2 rounded-xl border border-slate-200 bg-white p-1">
          {tenants.map((t) => {
            const active = t.id === currentTenant.id;
            return (
              <Pressable
                key={t.id}
                disabled={!!busyId}
                onPress={() => void pick(t.id)}
                className="flex-row items-center gap-2 rounded-lg px-2 py-2 active:bg-slate-100"
                style={active ? { backgroundColor: '#eff6ff' } : undefined}
              >
                <CompanyMark tenant={t} />
                <View style={{ flex: 1 }}>
                  <Text className="font-medium text-slate-800" numberOfLines={1}>
                    {companyName(t)}
                  </Text>
                  {t.parent_name ? (
                    <Text className="text-xs text-slate-500" numberOfLines={1}>
                      On {t.parent_name}&apos;s plan
                    </Text>
                  ) : null}
                </View>
                {busyId === t.id ? (
                  <ActivityIndicator size="small" color="#2563eb" />
                ) : active ? (
                  <Ionicons name="checkmark" size={18} color="#2563eb" />
                ) : null}
                {canAdd && t.parent_tenant_id === mainId ? (
                  removingId === t.id ? (
                    <ActivityIndicator size="small" color="#dc2626" />
                  ) : (
                    <Pressable
                      onPress={() => askRemove(t)}
                      disabled={!!removingId || !!busyId}
                      hitSlop={8}
                      accessibilityRole="button"
                      accessibilityLabel={`Remove ${companyName(t)}`}
                      style={{ padding: 4 }}
                    >
                      <Ionicons name="trash-outline" size={18} color="#dc2626" />
                    </Pressable>
                  )
                ) : null}
              </Pressable>
            );
          })}

          {canAdd ? (
            showAdd ? (
              <View className="mt-1 border-t border-slate-100 px-2 pb-1 pt-2">
                <Text className="mb-1 text-xs text-slate-500">
                  New company (its own records, on your current plan)
                </Text>
                <TextInput
                  value={name}
                  onChangeText={setName}
                  placeholder="e.g. Smith Tyres Ltd"
                  placeholderTextColor="#94a3b8"
                  autoFocus
                  maxLength={120}
                  className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900"
                  onSubmitEditing={() => void add()}
                  returnKeyType="done"
                />
                <View className="mt-2 flex-row gap-2">
                  <Pressable
                    onPress={() => {
                      setShowAdd(false);
                      setName('');
                    }}
                    disabled={adding}
                    className="flex-1 items-center rounded-lg bg-slate-100 py-2"
                  >
                    <Text className="font-semibold text-slate-700">Cancel</Text>
                  </Pressable>
                  <Pressable
                    onPress={() => void add()}
                    disabled={adding || name.trim().length < 2}
                    className="flex-1 items-center rounded-lg py-2"
                    style={{
                      backgroundColor: adding || name.trim().length < 2 ? '#93c5fd' : '#2563eb',
                    }}
                  >
                    {adding ? (
                      <ActivityIndicator size="small" color="#fff" />
                    ) : (
                      <Text className="font-semibold text-white">Add company</Text>
                    )}
                  </Pressable>
                </View>
              </View>
            ) : (
              <Pressable
                onPress={() => setShowAdd(true)}
                className="mt-1 flex-row items-center gap-2 border-t border-slate-100 px-2 py-2.5"
              >
                <Ionicons name="add-circle-outline" size={20} color="#2563eb" />
                <Text className="font-semibold text-blue-700">Add a company</Text>
              </Pressable>
            )
          ) : null}
        </View>
      ) : null}
    </View>
  );
}
