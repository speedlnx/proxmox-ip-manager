import type {
  AuditLog,
  Client,
  ClientServicesSummary,
  CloudflareDnsRecord,
  CustomerRouter,
  CustomerRouterPayload,
  DashboardStats,
  DnsChangeBatch,
  IntegrationSettings,
  IpSubnet,
  IspConfigClientSummary,
  IspConfigServerDetail,
  IspConfigServerSummary,
  IspConfigSyncResult,
  PublicIp,
  RouterBatchCheckResult,
  RouterChangeEvent,
  RouterCheckResult,
  RouterConfigBackup,
  RouterConfigBackupDetail,
  RouterDiffResult,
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
  getClientServices: (clientId: number) => request<ClientServicesSummary>(`/api/clients/${clientId}/services`),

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

  // Customer Routers
  listRouters: (params?: { vendor?: string; client_id?: number; search?: string; only_changed?: boolean }) => {
    const qs = new URLSearchParams();
    if (params?.vendor) qs.set('vendor', params.vendor);
    if (params?.client_id !== undefined) qs.set('client_id', String(params.client_id));
    if (params?.search) qs.set('search', params.search);
    if (params?.only_changed) qs.set('only_changed', 'true');
    const query = qs.toString();
    return request<CustomerRouter[]>(`/api/routers${query ? `?${query}` : ''}`);
  },
  createRouter: (body: CustomerRouterPayload) =>
    request<CustomerRouter>('/api/routers', { method: 'POST', body: JSON.stringify(body) }),
  updateRouter: (routerId: number, body: Partial<CustomerRouterPayload>) =>
    request<CustomerRouter>(`/api/routers/${routerId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteRouter: (routerId: number) => request<void>(`/api/routers/${routerId}`, { method: 'DELETE' }),
  testRouter: (routerId: number) =>
    request<{ ok: boolean; info: Record<string, unknown> }>(`/api/routers/${routerId}/test`, { method: 'POST' }),
  detectRouterInfo: (body: {
    router_id?: number | null;
    vendor: string;
    management_host: string;
    management_port: number;
    api_protocol: string;
    use_ssl: boolean;
    verify_ssl: boolean;
    rest_url?: string | null;
    username?: string | null;
    password?: string | null;
  }) =>
    request<{
      ok: boolean;
      identity?: string | null;
      version?: string | null;
      board_name?: string | null;
      model?: string | null;
      serial_number?: string | null;
    }>('/api/routers/detect-info', { method: 'POST', body: JSON.stringify(body) }),
  backupRouterLive: (routerId: number) =>
    request<RouterConfigBackupDetail>(`/api/routers/${routerId}/backup`, { method: 'POST' }),
  createManualRouterBackup: (routerId: number, body: { config_text: string; notes?: string | null }) =>
    request<RouterConfigBackupDetail>(`/api/routers/${routerId}/backups/manual`, {
      method: 'POST',
      body: JSON.stringify({ config_text: body.config_text, config_format: 'manual_upload', notes: body.notes }),
    }),
  listRouterBackups: (routerId: number) => request<RouterConfigBackup[]>(`/api/routers/${routerId}/backups`),
  getRouterBackupDetail: (routerId: number, backupId: number) =>
    request<RouterConfigBackupDetail>(`/api/routers/${routerId}/backups/${backupId}`),
  getRouterBackupDownloadUrl: (routerId: number, backupId: number) =>
    `/api/routers/${routerId}/backups/${backupId}/download`,
  diffRouterBackups: (routerId: number, fromId: number, toId?: number | null) => {
    const qs = new URLSearchParams({ from_id: String(fromId) });
    if (toId !== undefined && toId !== null) qs.set('to_id', String(toId));
    return request<RouterDiffResult>(`/api/routers/${routerId}/backups/diff?${qs.toString()}`);
  },
  checkRouterConfig: (routerId: number, saveIfChanged?: boolean) =>
    request<RouterCheckResult>(`/api/routers/${routerId}/check-config`, {
      method: 'POST',
      body: JSON.stringify(saveIfChanged === undefined ? {} : { save_if_changed: saveIfChanged }),
    }),
  checkAllRouters: (saveIfChanged?: boolean) =>
    request<RouterBatchCheckResult>('/api/routers/check-all', {
      method: 'POST',
      body: JSON.stringify(saveIfChanged === undefined ? {} : { save_if_changed: saveIfChanged }),
    }),
  acceptRouterChanges: (routerId: number) =>
    request<RouterConfigBackupDetail>(`/api/routers/${routerId}/accept-changes`, { method: 'POST' }),
  acknowledgeRouterChanges: (routerId: number) =>
    request<CustomerRouter>(`/api/routers/${routerId}/acknowledge-changes`, { method: 'POST' }),
  listRouterChanges: (routerId: number) => request<RouterChangeEvent[]>(`/api/routers/${routerId}/changes`),

  // ISPConfig
  listIspConfigServers: () => request<IspConfigServerSummary[]>('/api/ispconfig/servers'),
  configureIspConfigServer: (
    vmId: number,
    body: {
      api_url: string;
      username: string;
      password?: string | null;
      verify_ssl: boolean;
      ispconfig_server_id?: number | null;
      notes?: string | null;
    },
  ) => request<IspConfigServerSummary>(`/api/ispconfig/servers/${vmId}/config`, { method: 'PUT', body: JSON.stringify(body) }),
  testIspConfigServer: (vmId: number) =>
    request<{ ok: boolean; info: Record<string, unknown> }>(`/api/ispconfig/servers/${vmId}/test`, { method: 'POST' }),
  syncIspConfigServer: (vmId: number) =>
    request<IspConfigSyncResult>(`/api/ispconfig/servers/${vmId}/sync`, { method: 'POST' }),
  syncAllIspConfigServers: () => request<IspConfigSyncResult[]>('/api/ispconfig/sync-all', { method: 'POST' }),
  getIspConfigServerDetail: (vmId: number) =>
    request<IspConfigServerDetail>(`/api/ispconfig/servers/${vmId}/detail`),
  getIspConfigClientSummary: (params?: {
    client_id?: number;
    vm_id?: number;
    assigned?: 'all' | 'yes' | 'no';
    only_active?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.client_id !== undefined) qs.set('client_id', String(params.client_id));
    if (params?.vm_id !== undefined) qs.set('vm_id', String(params.vm_id));
    if (params?.assigned) qs.set('assigned', params.assigned);
    if (params?.only_active !== undefined) qs.set('only_active', String(params.only_active));
    const query = qs.toString();
    return request<IspConfigClientSummary[]>(`/api/ispconfig/client-summary${query ? `?${query}` : ''}`);
  },
  assignIspPanelUserClient: (panelUserId: number, clientId: number | null) =>
    request<{ ok: boolean }>(`/api/ispconfig/panel-users/${panelUserId}/client`, {
      method: 'PATCH',
      body: JSON.stringify({ client_id: clientId }),
    }),
  assignIspWebDomainClient: (domainId: number, clientId: number | null) =>
    request<{ ok: boolean }>(`/api/ispconfig/web-domains/${domainId}/client`, {
      method: 'PATCH',
      body: JSON.stringify({ client_id: clientId }),
    }),
  assignIspDatabaseClient: (dbId: number, clientId: number | null) =>
    request<{ ok: boolean }>(`/api/ispconfig/databases/${dbId}/client`, {
      method: 'PATCH',
      body: JSON.stringify({ client_id: clientId }),
    }),
  assignIspMailDomainClient: (mailDomainId: number, clientId: number | null) =>
    request<{ ok: boolean }>(`/api/ispconfig/mail-domains/${mailDomainId}/client`, {
      method: 'PATCH',
      body: JSON.stringify({ client_id: clientId }),
    }),
};
