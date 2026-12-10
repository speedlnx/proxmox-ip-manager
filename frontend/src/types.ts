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
