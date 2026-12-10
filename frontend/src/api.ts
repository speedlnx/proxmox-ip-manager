import type {
  AuditLog,
  Client,
  CloudflareDnsRecord,
  DashboardStats,
  DnsChangeBatch,
  IntegrationSettings,
  IpSubnet,
  PublicIp,
  ServiceType,
  VirtualMachine,
} from './types';

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(options?.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.detail || msg;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

export const api = {
  getStats: () => request<DashboardStats>('/api/dashboard/stats'),

  // VMs
  listVms: (params?: { archived?: boolean; search?: string; ownership_type?: string; vm_type?: string }) => {
    const qs = new URLSearchParams();
    if (params?.archived !== undefined) qs.set('archived', String(params.archived));
    if (params?.search) qs.set('search', params.search);
    if (params?.ownership_type) qs.set('ownership_type', params.ownership_type);
    if (params?.vm_type) qs.set('vm_type', params.vm_type);
    return request<VirtualMachine[]>(`/api/vms?${qs.toString()}`);
  },
  syncProxmox: () =>
    request<{ imported: number; updated: number; archived: number; released_ips: number; errors: string[] }>(
      '/api/vms/sync',
      { method: 'POST' },
    ),
  updateVm: (
    vmId: number,
    body: {
      ownership_type?: 'direct' | 'client';
      client_id?: number | null;
      service_type?: string | null;
      private_ip?: string | null;
      notes?: string | null;
    },
  ) => request<VirtualMachine>(`/api/vms/${vmId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  assignIp: (
    vmId: number,
    public_ip_id: number,
    apply_mikrotik = true,
    mikrotik_address_mode: 'standard' | 'manual_network' = 'standard',
    mikrotik_network?: string | null,
  ) =>
    request<VirtualMachine>(`/api/vms/${vmId}/assign-ip`, {
      method: 'POST',
      body: JSON.stringify({
        public_ip_id,
        apply_mikrotik,
        mikrotik_address_mode,
        mikrotik_network: mikrotik_network || null,
      }),
    }),
  unassignIp: (vmId: number, remove_from_mikrotik = true) =>
    request<VirtualMachine>(`/api/vms/${vmId}/unassign-ip`, {
      method: 'POST',
      body: JSON.stringify({ remove_from_mikrotik }),
    }),
  changeVmIp: (
    vmId: number,
    body: {
      new_public_ip_id: number;
      apply_mikrotik: boolean;
      mikrotik_address_mode?: 'standard' | 'manual_network';
      mikrotik_network?: string | null;
      update_cloudflare: boolean;
      cloudflare_record_ids?: string[];
    },
  ) =>
    request<{ vm: VirtualMachine; dns_batch: DnsChangeBatch | null; warnings: string[] }>(
      `/api/vms/${vmId}/change-ip`,
      { method: 'POST', body: JSON.stringify(body) },
    ),
  archiveVm: (vmId: number, reason: string, remove_from_mikrotik = true) =>
    request<VirtualMachine>(`/api/vms/${vmId}/archive`, {
      method: 'POST',
      body: JSON.stringify({ reason, remove_from_mikrotik }),
    }),

  // Subnets & Public IPs
  listSubnets: () => request<IpSubnet[]>('/api/subnets'),
  createSubnet: (body: {
    name: string;
    cidr: string;
    gateway?: string | null;
    mikrotik_interface: string;
    exclude_network_broadcast: boolean;
    notes?: string | null;
  }) => request<IpSubnet>('/api/subnets', { method: 'POST', body: JSON.stringify(body) }),
  deleteSubnet: (id: number) => request<void>(`/api/subnets/${id}`, { method: 'DELETE' }),
  listAvailableIps: () => request<PublicIp[]>('/api/ips/available'),
  updateIp: (id: number, body: { status?: 'available' | 'reserved'; notes?: string | null }) =>
    request<PublicIp>(`/api/ips/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),

  // Clients
  listClients: (search?: string) => {
    const qs = search ? `?search=${encodeURIComponent(search)}` : '';
    return request<Client[]>(`/api/clients${qs}`);
  },
  syncClients: () =>
    request<{ imported: number; updated: number; total: number }>('/api/clients/sync', { method: 'POST' }),

  // Service types
  listServiceTypes: () => request<ServiceType[]>('/api/service-types'),
  createServiceType: (name: string, description?: string) =>
    request<ServiceType>('/api/service-types', { method: 'POST', body: JSON.stringify({ name, description }) }),
  deleteServiceType: (id: number) => request<void>(`/api/service-types/${id}`, { method: 'DELETE' }),

  // Settings & Audit
  getSettings: () => request<IntegrationSettings>('/api/settings'),
  saveSettings: (body: IntegrationSettings) =>
    request<IntegrationSettings>('/api/settings', { method: 'PUT', body: JSON.stringify(body) }),
  testProxmox: () => request<{ ok: boolean; info: unknown }>('/api/settings/test-proxmox', { method: 'POST' }),
  testFic: () => request<{ ok: boolean; info: unknown }>('/api/settings/test-fic', { method: 'POST' }),
  detectFicCompanies: (fic_access_token: string) =>
    request<{ companies: Array<{ id: number; name: string; vat_number?: string; tax_code?: string }> }>(
      '/api/settings/fic-companies',
      { method: 'POST', body: JSON.stringify({ fic_access_token }) },
    ),
  testMikrotik: () => request<{ ok: boolean; info: unknown }>('/api/settings/test-mikrotik', { method: 'POST' }),
  testCloudflare: () => request<{ ok: boolean; info: unknown }>('/api/settings/test-cloudflare', { method: 'POST' }),
  listAuditLogs: () => request<AuditLog[]>('/api/audit-logs'),

  // Cloudflare DNS & Rollback
  syncCloudflare: () =>
    request<{ zones_count: number; records_count: number; matched_public_ips: number }>('/api/cloudflare/sync', {
      method: 'POST',
    }),
  listCloudflareRecords: (ip?: string) => {
    const qs = ip ? `?ip=${encodeURIComponent(ip)}` : '';
    return request<CloudflareDnsRecord[]>(`/api/cloudflare/records${qs}`);
  },
  listCloudflareBatches: () => request<DnsChangeBatch[]>('/api/cloudflare/batches'),
  rollbackDnsBatch: (batchId: number) =>
    request<DnsChangeBatch>(`/api/cloudflare/batches/${batchId}/rollback`, { method: 'POST' }),

  // Backup & Restore
  exportBackup: () => request<unknown>('/api/backup/export'),
  restoreBackup: (payload: unknown) =>
    request<{ ok: boolean; restored: Record<string, number> }>('/api/backup/restore', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};
