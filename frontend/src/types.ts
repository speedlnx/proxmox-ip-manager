export interface VirtualMachine {
  id: number;
  proxmox_vmid: number;
  node: string;
  vm_type: 'qemu' | 'lxc';
  name: string;
  proxmox_status: string;
  cpu_cores: number | null;
  memory_mb: number | null;
  disk_gb: number | null;
  proxmox_private_ip: string | null;
  private_ip: string | null;
  ownership_type: 'direct' | 'client';
  client_id: number | null;
  client_name: string | null;
  service_type: string | null;
  notes: string | null;
  is_archived: boolean;
  archived_at: string | null;
  archive_reason: string | null;
  archived_public_ip: string | null;
  public_ip_id: number | null;
  public_ip_address: string | null;
  mikrotik_synced: boolean | null;
  mikrotik_error: string | null;
  last_seen_at: string;
  created_at: string;
  updated_at: string;
}

export interface Client {
  id: number;
  fic_id: number;
  name: string;
  vat_number: string | null;
  tax_code: string | null;
  email: string | null;
  phone: string | null;
  address: string | null;
  city: string | null;
  country: string | null;
  synced_at: string;
}

export interface PublicIp {
  id: number;
  subnet_id: number;
  ip_address: string;
  status: 'available' | 'assigned' | 'reserved';
  notes: string | null;
  assigned_vm_id: number | null;
  assigned_vm_name: string | null;
  assigned_vm_vmid: number | null;
  assigned_at: string | null;
  mikrotik_address_id: string | null;
  mikrotik_dstnat_id: string | null;
  mikrotik_srcnat_id: string | null;
  mikrotik_synced: boolean;
  mikrotik_error: string | null;
  cloudflare_records?: CloudflareDnsRecord[];
}

export interface IpSubnet {
  id: number;
  name: string;
  cidr: string;
  network: string;
  prefix_length: number;
  gateway: string | null;
  mikrotik_interface: string;
  notes: string | null;
  created_at: string;
  total_ips: number;
  available_ips: number;
  assigned_ips: number;
  reserved_ips: number;
  ips: PublicIp[];
}

export interface ServiceType {
  id: number;
  name: string;
  description: string | null;
  is_default: boolean;
}

export interface DashboardStats {
  total_active_vms: number;
  total_qemu: number;
  total_lxc: number;
  total_archived_vms: number;
  direct_managed_vms: number;
  client_managed_vms: number;
  total_clients: number;
  total_public_ips: number;
  available_public_ips: number;
  assigned_public_ips: number;
  reserved_public_ips: number;
  total_routers: number;
  mikrotik_routers: number;
  ubiquiti_routers: number;
  routers_with_changes: number;
  total_ispconfig_servers: number;
}

export interface IntegrationSettings {
  proxmox_host: string;
  proxmox_token_id: string;
  proxmox_token_secret: string;
  proxmox_verify_ssl: boolean;
  fic_access_token: string;
  fic_company_id: string;
  cloudflare_api_token: string;
  mikrotik_host: string;
  mikrotik_port: number;
  mikrotik_use_rest: boolean;
  mikrotik_rest_url: string;
  mikrotik_username: string;
  mikrotik_password: string;
  mikrotik_use_ssl: boolean;
  mikrotik_verify_ssl: boolean;
  mikrotik_default_interface: string;
}

export interface AuditLog {
  id: number;
  action: string;
  entity_type: string;
  entity_id: string | null;
  details: string;
  status: string;
  created_at: string;
}

export interface CloudflareDnsRecord {
  id: number;
  zone_id: string;
  zone_name: string;
  record_id: string;
  record_name: string;
  record_type: string;
  content: string;
  proxied: boolean;
  ttl: number;
  synced_at: string;
}

export interface DnsChangeItem {
  id: number;
  batch_id: number;
  zone_id: string;
  zone_name: string;
  record_id: string;
  record_name: string;
  record_type: string;
  old_content: string;
  new_content: string;
  status: 'updated' | 'failed' | 'rolled_back' | 'rollback_failed';
  error: string | null;
}

export interface DnsChangeBatch {
  id: number;
  vm_id: number | null;
  vm_name: string;
  old_ip: string;
  new_ip: string;
  status: 'applied' | 'partial' | 'rolled_back';
  rolled_back_at: string | null;
  created_at: string;
  items: DnsChangeItem[];
}

export interface ClientServiceItem {
  id: string | number;
  title: string;
  subtitle: string | null;
  status: string | null;
  active: boolean;
  meta: Record<string, string>;
}

export interface ClientServiceSection {
  key: string;
  label: string;
  icon: string;
  count: number;
  items: ClientServiceItem[];
}

export interface ClientServicesSummary {
  client: Client;
  total_services: number;
  sections: ClientServiceSection[];
}

export type RouterVendor = 'mikrotik' | 'ubiquiti';
export type RouterProtocol = 'routeros_api' | 'routeros_rest' | 'unifi_api' | 'ssh' | 'manual';

export interface CustomerRouter {
  id: number;
  name: string;
  vendor: RouterVendor;
  model: string | null;
  client_id: number | null;
  client_name: string | null;
  location: string | null;
  management_host: string;
  management_port: number;
  api_protocol: RouterProtocol;
  use_ssl: boolean;
  verify_ssl: boolean;
  rest_url: string | null;
  username: string | null;
  has_password: boolean;
  wan_ip: string | null;
  lan_subnet: string | null;
  serial_number: string | null;
  firmware_version: string | null;
  notes: string | null;
  auto_check_enabled: boolean;
  check_interval_minutes: number;
  auto_save_on_change: boolean;
  webhook_url: string | null;
  last_check_at: string | null;
  last_backup_at: string | null;
  last_check_status: 'never' | 'ok' | 'changed' | 'error';
  last_error: string | null;
  has_unacknowledged_changes: boolean;
  latest_diff_summary: string | null;
  latest_diff_text: string | null;
  latest_live_hash: string | null;
  backups_count: number;
  latest_backup_version: number | null;
  created_at: string;
  updated_at: string;
}

export interface CustomerRouterPayload {
  name: string;
  vendor: RouterVendor;
  model?: string | null;
  client_id?: number | null;
  location?: string | null;
  management_host: string;
  management_port: number;
  api_protocol: RouterProtocol;
  use_ssl: boolean;
  verify_ssl: boolean;
  rest_url?: string | null;
  username?: string | null;
  password?: string | null;
  wan_ip?: string | null;
  lan_subnet?: string | null;
  serial_number?: string | null;
  firmware_version?: string | null;
  notes?: string | null;
  auto_check_enabled: boolean;
  check_interval_minutes: number;
  auto_save_on_change: boolean;
  webhook_url?: string | null;
}

export interface RouterConfigBackup {
  id: number;
  router_id: number;
  version: number;
  source: string;
  config_format: string;
  config_hash: string;
  local_file_path: string | null;
  firmware_version: string | null;
  identity: string | null;
  notes: string | null;
  created_at: string;
}

export interface RouterConfigBackupDetail extends RouterConfigBackup {
  config_text: string;
}

export interface RouterChangeEvent {
  id: number;
  router_id: number;
  previous_backup_id: number | null;
  new_backup_id: number | null;
  trigger_type: string;
  previous_hash: string;
  current_hash: string;
  added_lines: number;
  removed_lines: number;
  diff_text: string;
  acknowledged: boolean;
  acknowledged_at: string | null;
  detected_at: string;
}

export interface RouterCheckResult {
  router: CustomerRouter;
  status: 'initial_backup' | 'unchanged' | 'changed' | 'error';
  changed: boolean;
  backup_created: RouterConfigBackup | null;
  change_event: RouterChangeEvent | null;
  diff_summary: string | null;
  diff_text: string | null;
  error: string | null;
}

export interface RouterBatchCheckResult {
  checked: number;
  unchanged: number;
  changed: number;
  initialized: number;
  errors: number;
  results: RouterCheckResult[];
}

export interface RouterDiffResult {
  from_label: string;
  to_label: string;
  changed: boolean;
  added_lines: number;
  removed_lines: number;
  summary: string;
  diff_text: string;
}

export interface IspConfigDiskPartition {
  filesystem: string;
  mountpoint: string;
  total_mb: number;
  used_mb: number;
  available_mb: number;
  used_percent: number;
}

export interface IspConfigServerSummary {
  vm_id: number;
  vm_name: string;
  proxmox_vmid: number;
  node: string;
  vm_type: string;
  proxmox_status: string;
  private_ip: string | null;
  public_ip_address: string | null;
  vm_client_id: number | null;
  vm_client_name: string | null;

  configured: boolean;
  server_db_id: number | null;
  api_url: string;
  username: string;
  has_password: boolean;
  verify_ssl: boolean;
  ispconfig_server_id: number | null;
  notes: string | null;

  last_sync_at: string | null;
  last_sync_status: 'never' | 'ok' | 'error';
  last_error: string | null;

  panel_users_total: number;
  panel_users_active: number;
  web_domains_total: number;
  web_domains_active: number;
  ftp_users_total: number;
  ftp_users_active: number;
  shell_users_total: number;
  shell_users_active: number;
  db_users_total: number;
  databases_total: number;
  databases_active: number;
  mail_domains_total: number;
  mail_domains_active: number;
  mailboxes_total: number;
  mailboxes_active: number;
  mail_forwards_total: number;
  mail_forwards_active: number;

  total_web_used_mb: number;
  total_web_quota_mb: number;
  total_db_used_mb: number;
  total_db_quota_mb: number;
  total_mail_used_mb: number;
  total_mail_quota_mb: number;
  disk_partitions: IspConfigDiskPartition[];
}

export interface IspConfigPanelUser {
  id: number;
  server_id: number;
  isp_client_id: number;
  sys_groupid: number | null;
  username: string;
  company_name: string | null;
  contact_name: string | null;
  email: string | null;
  active: boolean;
  mapped_client_id: number | null;
  effective_client_id: number | null;
  effective_client_name: string | null;
}

export interface IspConfigWebDomain {
  id: number;
  server_id: number;
  isp_domain_id: number;
  sys_groupid: number | null;
  domain: string;
  domain_type: string;
  ip_address: string | null;
  php_mode: string | null;
  ssl_enabled: boolean;
  letsencrypt_enabled: boolean;
  hd_quota_mb: number | null;
  used_mb: number | null;
  traffic_quota_mb: number | null;
  active: boolean;
  mapped_client_id: number | null;
  effective_client_id: number | null;
  effective_client_name: string | null;
  is_direct_mapping: boolean;
}

export interface IspConfigFtpUser {
  id: number;
  server_id: number;
  isp_ftp_id: number;
  sys_groupid: number | null;
  parent_domain_id: number | null;
  parent_domain_name: string | null;
  username: string;
  directory: string | null;
  quota_mb: number | null;
  active: boolean;
  effective_client_id: number | null;
  effective_client_name: string | null;
}

export interface IspConfigShellUser {
  id: number;
  server_id: number;
  isp_shell_id: number;
  sys_groupid: number | null;
  parent_domain_id: number | null;
  parent_domain_name: string | null;
  username: string;
  chroot: string | null;
  directory: string | null;
  quota_mb: number | null;
  active: boolean;
  effective_client_id: number | null;
  effective_client_name: string | null;
}

export interface IspConfigDbUser {
  id: number;
  server_id: number;
  isp_db_user_id: number;
  sys_groupid: number | null;
  username: string;
  effective_client_id: number | null;
  effective_client_name: string | null;
}

export interface IspConfigDatabase {
  id: number;
  server_id: number;
  isp_database_id: number;
  sys_groupid: number | null;
  parent_domain_id: number | null;
  parent_domain_name: string | null;
  database_name: string;
  database_user: string | null;
  database_type: string;
  quota_mb: number | null;
  used_mb: number | null;
  remote_access: boolean;
  active: boolean;
  mapped_client_id: number | null;
  effective_client_id: number | null;
  effective_client_name: string | null;
  is_direct_mapping: boolean;
}

export interface IspConfigMailDomain {
  id: number;
  server_id: number;
  isp_mail_domain_id: number;
  sys_groupid: number | null;
  domain: string;
  active: boolean;
  mapped_client_id: number | null;
  effective_client_id: number | null;
  effective_client_name: string | null;
  is_direct_mapping: boolean;
}

export interface IspConfigMailbox {
  id: number;
  server_id: number;
  isp_mailuser_id: number;
  sys_groupid: number | null;
  email: string;
  domain: string;
  name: string | null;
  quota_mb: number | null;
  used_mb: number | null;
  active: boolean;
  autoresponder: boolean;
  effective_client_id: number | null;
  effective_client_name: string | null;
}

export interface IspConfigMailForward {
  id: number;
  server_id: number;
  isp_forwarding_id: number;
  sys_groupid: number | null;
  entry_type: string;
  source: string;
  destination: string;
  domain: string;
  active: boolean;
  effective_client_id: number | null;
  effective_client_name: string | null;
}

export interface IspConfigServerDetail {
  server: IspConfigServerSummary;
  panel_users: IspConfigPanelUser[];
  web_domains: IspConfigWebDomain[];
  ftp_users: IspConfigFtpUser[];
  shell_users: IspConfigShellUser[];
  db_users: IspConfigDbUser[];
  databases: IspConfigDatabase[];
  mail_domains: IspConfigMailDomain[];
  mailboxes: IspConfigMailbox[];
  mail_forwards: IspConfigMailForward[];
}

export interface IspConfigSyncResult {
  vm_id: number;
  vm_name: string;
  panel_users: number;
  web_domains: number;
  ftp_users: number;
  shell_users: number;
  db_users: number;
  databases: number;
  mail_domains: number;
  mailboxes: number;
  mail_forwards: number;
  warnings: string[];
}

export interface IspConfigClientServerBreakdown {
  vm_id: number;
  vm_name: string;
  public_ip_address: string | null;
  private_ip: string | null;
  panel_users_count: number;
  web_domains_count: number;
  ftp_users_count: number;
  shell_users_count: number;
  db_users_count: number;
  databases_count: number;
  mail_domains_count: number;
  mailboxes_count: number;
  mail_forwards_count: number;
  web_used_mb: number;
  web_quota_mb: number;
  db_used_mb: number;
  db_quota_mb: number;
  mail_used_mb: number;
  mail_quota_mb: number;
  panel_users: string[];
  web_domains: string[];
  ftp_users: string[];
  shell_users: string[];
  db_users: string[];
  databases: string[];
  mail_domains: string[];
  mailboxes: string[];
  mail_forwards: string[];
}

export interface IspConfigClientSummary {
  client_id: number | null;
  client_name: string;
  total_servers: number;
  total_panel_users: number;
  total_web_domains: number;
  total_ftp_users: number;
  total_shell_users: number;
  total_db_users: number;
  total_databases: number;
  total_mail_domains: number;
  total_mailboxes: number;
  total_mail_forwards: number;
  total_used_mb: number;
  total_quota_mb: number;
  servers: IspConfigClientServerBreakdown[];
}
