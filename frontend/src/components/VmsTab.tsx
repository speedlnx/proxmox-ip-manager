import React, { useMemo, useState } from 'react';
import {
  Archive,
  ArrowDown,
  ArrowLeftRight,
  ArrowUp,
  ArrowUpDown,
  CheckCircle2,
  Cloud,
  Cpu,
  Edit3,
  Globe,
  HardDrive,
  Link2Off,
  Printer,
  RefreshCw,
  Search,
  Server,
  ShieldAlert,
  User,
} from 'lucide-react';
import { api } from '../api';
import { SearchableClientSelect } from './SearchableClientSelect';
import type { Client, CloudflareDnsRecord, PublicIp, ServiceType, VirtualMachine } from '../types';

interface VmsTabProps {
  vms: VirtualMachine[];
  clients: Client[];
  serviceTypes: ServiceType[];
  availableIps: PublicIp[];
  onRefresh: () => Promise<void>;
  onNotify: (type: 'success' | 'error', text: string) => void;
}

export const VmsTab: React.FC<VmsTabProps> = ({
  vms,
  clients,
  serviceTypes,
  availableIps,
  onRefresh,
  onNotify,
}) => {
  const [search, setSearch] = useState('');
  const [filterOwnership, setFilterOwnership] = useState<'all' | 'direct' | 'client'>('all');
  const [filterType, setFilterType] = useState<'all' | 'qemu' | 'lxc'>('all');
  const [sortKey, setSortKey] = useState<'name' | 'resources' | 'client' | 'service' | 'private_ip' | 'public_ip'>('name');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');
  const [syncing, setSyncing] = useState(false);

  const [editingVm, setEditingVm] = useState<VirtualMachine | null>(null);
  const [editOwnership, setEditOwnership] = useState<'direct' | 'client'>('direct');
  const [editClientId, setEditClientId] = useState<string>('');
  const [editServiceType, setEditServiceType] = useState<string>('');
  const [editPrivateIp, setEditPrivateIp] = useState<string>('');
  const [editNotes, setEditNotes] = useState<string>('');
  const [saving, setSaving] = useState(false);

  const [assignVm, setAssignVm] = useState<VirtualMachine | null>(null);
  const [selectedIpId, setSelectedIpId] = useState<string>('');
  const [applyMikrotik, setApplyMikrotik] = useState(true);
  const [assignMtMode, setAssignMtMode] = useState<'standard' | 'manual_network'>('standard');
  const [assignMtNetwork, setAssignMtNetwork] = useState('');
  const [assigning, setAssigning] = useState(false);

  const [changeVm, setChangeVm] = useState<VirtualMachine | null>(null);
  const [newIpId, setNewIpId] = useState<string>('');
  const [changeApplyMikrotik, setChangeApplyMikrotik] = useState(true);
  const [changeMtMode, setChangeMtMode] = useState<'standard' | 'manual_network'>('standard');
  const [changeMtNetwork, setChangeMtNetwork] = useState('');
  const [changeUpdateCf, setChangeUpdateCf] = useState(true);
  const [cfMatches, setCfMatches] = useState<CloudflareDnsRecord[]>([]);
  const [selectedCfIds, setSelectedCfIds] = useState<Record<string, boolean>>({});
  const [changingIp, setChangingIp] = useState(false);

  const filtered = vms.filter((vm) => {
    if (filterOwnership !== 'all' && vm.ownership_type !== filterOwnership) return false;
    if (filterType !== 'all' && vm.vm_type !== filterType) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      const hay = [
        vm.name,
        String(vm.proxmox_vmid),
        vm.node,
        vm.private_ip || '',
        vm.public_ip_address || '',
        vm.client_name || '',
        vm.service_type || '',
      ]
        .join(' ')
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const handleSync = async () => {
    setSyncing(true);
    try {
      const res = await api.syncProxmox();
      await onRefresh();
      const extra = res.errors.length ? ` (Avvisi: ${res.errors.join('; ')})` : '';
      onNotify(
        'success',
        `Sync Proxmox completata: ${res.imported} importate, ${res.updated} aggiornate, ${res.archived} archiviate, ${res.released_ips} IP liberati.${extra}`,
      );
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore sync Proxmox');
    } finally {
      setSyncing(false);
    }
  };

  const toggleSort = (key: typeof sortKey) => {
    if (sortKey === key) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(key);
      setSortDir('asc');
    }
  };

  const ipToNum = (ip: string | null | undefined) => {
    if (!ip) return Number.MAX_SAFE_INTEGER;
    const parts = ip.split('.');
    if (parts.length !== 4) return Number.MAX_SAFE_INTEGER;
    const nums = parts.map(Number);
    if (nums.some((n) => Number.isNaN(n) || n < 0 || n > 255)) return Number.MAX_SAFE_INTEGER;
    return ((nums[0] << 24) >>> 0) + (nums[1] << 16) + (nums[2] << 8) + nums[3];
  };

  const sorted = useMemo(() => {
    const dir = sortDir === 'asc' ? 1 : -1;
    return [...filtered].sort((a, b) => {
      switch (sortKey) {
        case 'name':
          return dir * a.name.localeCompare(b.name, 'it', { sensitivity: 'base' });
        case 'resources': {
          const av = (a.cpu_cores || 0) * 1_000_000 + (a.memory_mb || 0);
          const bv = (b.cpu_cores || 0) * 1_000_000 + (b.memory_mb || 0);
          return dir * (av - bv);
        }
        case 'client': {
          const ac = a.ownership_type === 'client' ? a.client_name || '' : 'Gestione diretta';
          const bc = b.ownership_type === 'client' ? b.client_name || '' : 'Gestione diretta';
          return dir * ac.localeCompare(bc, 'it', { sensitivity: 'base' });
        }
        case 'service':
          return dir * (a.service_type || '').localeCompare(b.service_type || '', 'it', { sensitivity: 'base' });
        case 'private_ip':
          return dir * (ipToNum(a.private_ip) - ipToNum(b.private_ip));
        case 'public_ip':
          return dir * (ipToNum(a.public_ip_address) - ipToNum(b.public_ip_address));
        default:
          return 0;
      }
    });
  }, [filtered, sortKey, sortDir]);

  const renderSortIcon = (key: typeof sortKey) => {
    if (sortKey !== key) return <ArrowUpDown className="w-3.5 h-3.5 text-slate-500" />;
    return sortDir === 'asc' ? (
      <ArrowUp className="w-3.5 h-3.5 text-indigo-400" />
    ) : (
      <ArrowDown className="w-3.5 h-3.5 text-indigo-400" />
    );
  };

  const openEdit = (vm: VirtualMachine) => {
    setEditingVm(vm);
    setEditOwnership(vm.ownership_type);
    setEditClientId(vm.client_id ? String(vm.client_id) : '');
    setEditServiceType(vm.service_type || '');
    setEditPrivateIp(vm.private_ip || '');
    setEditNotes(vm.notes || '');
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingVm) return;
    if (editOwnership === 'client' && !editClientId) {
      onNotify('error', 'Seleziona un cliente dalla rubrica');
      return;
    }
    setSaving(true);
    try {
      await api.updateVm(editingVm.id, {
        ownership_type: editOwnership,
        client_id: editOwnership === 'client' ? Number(editClientId) : null,
        service_type: editServiceType || null,
        private_ip: editPrivateIp.trim() || null,
        notes: editNotes || null,
      });
      setEditingVm(null);
      await onRefresh();
      onNotify('success', `Configurazione di ${editingVm.name} salvata.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore salvataggio');
    } finally {
      setSaving(false);
    }
  };

  const openAssignIp = (vm: VirtualMachine) => {
    setAssignVm(vm);
    setSelectedIpId(availableIps[0] ? String(availableIps[0].id) : '');
    setApplyMikrotik(true);
    setAssignMtMode('standard');
    setAssignMtNetwork('');
  };

  const handleAssignIp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignVm || !selectedIpId) return;
    setAssigning(true);
    try {
      await api.assignIp(
        assignVm.id,
        Number(selectedIpId),
        applyMikrotik,
        assignMtMode,
        assignMtMode === 'manual_network' ? assignMtNetwork.trim() : null,
      );
      setAssignVm(null);
      await onRefresh();
      onNotify(
        'success',
        `IP pubblico assegnato a ${assignVm.name}${applyMikrotik ? ' e configurato su MikroTik (/ip/address + 2 netmap)' : ''}.`,
      );
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore assegnazione IP');
    } finally {
      setAssigning(false);
    }
  };

  const handleUnassignIp = async (vm: VirtualMachine) => {
    if (!confirm(`Vuoi rilasciare l'IP pubblico ${vm.public_ip_address} da ${vm.name} e rimuovere le regole su MikroTik?`)) {
      return;
    }
    try {
      await api.unassignIp(vm.id, true);
      await onRefresh();
      onNotify('success', `IP ${vm.public_ip_address} rilasciato e tornato disponibile.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore rilascio IP');
    }
  };

  const openChangeIp = async (vm: VirtualMachine) => {
    setChangeVm(vm);
    setNewIpId(availableIps[0] ? String(availableIps[0].id) : '');
    setChangeApplyMikrotik(true);
    setChangeMtMode('standard');
    setChangeMtNetwork('');
    setChangeUpdateCf(true);
    setCfMatches([]);
    setSelectedCfIds({});
    if (vm.public_ip_address) {
      try {
        const recs = await api.listCloudflareRecords(vm.public_ip_address);
        setCfMatches(recs);
        const initial: Record<string, boolean> = {};
        recs.forEach((r) => {
          initial[r.record_id] = true;
        });
        setSelectedCfIds(initial);
      } catch {
        // ignore if Cloudflare not configured
      }
    }
  };

  const handleChangeIp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!changeVm || !newIpId) return;
    setChangingIp(true);
    try {
      const recordIds = Object.entries(selectedCfIds)
        .filter(([, checked]) => checked)
        .map(([id]) => id);
      const res = await api.changeVmIp(changeVm.id, {
        new_public_ip_id: Number(newIpId),
        apply_mikrotik: changeApplyMikrotik,
        mikrotik_address_mode: changeMtMode,
        mikrotik_network: changeMtMode === 'manual_network' ? changeMtNetwork.trim() : null,
        update_cloudflare: changeUpdateCf && recordIds.length > 0,
        cloudflare_record_ids: recordIds,
      });
      setChangeVm(null);
      await onRefresh();
      if (res.warnings.length > 0) {
        onNotify('error', `IP cambiato con avvisi Cloudflare: ${res.warnings.join('; ')}`);
      } else {
        const cfMsg = res.dns_batch
          ? ` e ${res.dns_batch.items.length} record DNS Cloudflare aggiornati`
          : '';
        onNotify('success', `IP di ${changeVm.name} cambiato a ${res.vm.public_ip_address}${cfMsg}.`);
      }
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore cambio IP');
    } finally {
      setChangingIp(false);
    }
  };

  const handleArchive = async (vm: VirtualMachine) => {
    if (
      !confirm(
        `Vuoi archiviare ${vm.name} (VMID ${vm.proxmox_vmid})? L'eventuale IP pubblico assegnato verrà liberato e rimosso da MikroTik.`,
      )
    ) {
      return;
    }
    try {
      await api.archiveVm(vm.id, 'Archiviata manualmente da operatore', true);
      await onRefresh();
      onNotify('success', `${vm.name} archiviata e IP pubblico liberato.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore archiviazione');
    }
  };

  const escapeHtml = (val: string | number | null | undefined) =>
    String(val ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');

  const handlePrintSummary = () => {
    const win = window.open('', '_blank', 'width=1100,height=800');
    if (!win) {
      onNotify('error', 'Impossibile aprire la finestra di stampa. Consenti i popup per questo sito.');
      return;
    }

    const total = filtered.length;
    const qemuCount = filtered.filter((v) => v.vm_type === 'qemu').length;
    const lxcCount = filtered.filter((v) => v.vm_type === 'lxc').length;
    const clientCount = filtered.filter((v) => v.ownership_type === 'client').length;
    const directCount = filtered.filter((v) => v.ownership_type === 'direct').length;
    const withPublicIp = filtered.filter((v) => Boolean(v.public_ip_address)).length;

    const filterLabels: string[] = [];
    if (filterOwnership === 'direct') filterLabels.push('Gestione diretta');
    if (filterOwnership === 'client') filterLabels.push('Solo clienti');
    if (filterType === 'qemu') filterLabels.push('Solo VM (QEMU)');
    if (filterType === 'lxc') filterLabels.push('Solo LXC');
    if (search.trim()) filterLabels.push(`Ricerca: "${search.trim()}"`);

    const rowsHtml = filtered
      .map((vm) => {
        const owner =
          vm.ownership_type === 'client' ? vm.client_name || 'Cliente' : 'Gestione diretta';
        const mikrotik = vm.public_ip_address
          ? vm.mikrotik_synced
            ? 'Sincronizzato'
            : vm.mikrotik_error
              ? 'Errore'
              : 'Locale'
          : '-';
        const resources = [
          vm.cpu_cores ? `${vm.cpu_cores} vCPU` : null,
          vm.memory_mb ? `${Math.round(vm.memory_mb / 1024)} GB` : null,
          vm.disk_gb ? `${vm.disk_gb} GB` : null,
        ]
          .filter(Boolean)
          .join(' · ');

        return `<tr>
          <td class="mono">${escapeHtml(vm.proxmox_vmid)}</td>
          <td>${vm.vm_type === 'qemu' ? 'VM' : 'LXC'}</td>
          <td><strong>${escapeHtml(vm.name)}</strong></td>
          <td>${escapeHtml(vm.node)}</td>
          <td>${escapeHtml(vm.proxmox_status)}</td>
          <td class="small">${escapeHtml(resources || '-')}</td>
          <td>${escapeHtml(owner)}</td>
          <td>${escapeHtml(vm.service_type || '-')}</td>
          <td class="mono">${escapeHtml(vm.private_ip || '-')}</td>
          <td class="mono"><strong>${escapeHtml(vm.public_ip_address || '-')}</strong></td>
          <td>${escapeHtml(mikrotik)}</td>
          <td class="small">${escapeHtml(vm.notes || '-')}</td>
        </tr>`;
      })
      .join('');

    const html = `<!doctype html>
<html lang="it">
<head>
  <meta charset="utf-8" />
  <title>Riepilogo VM/LXC e Associazioni IP</title>
  <style>
    @page { size: A4 landscape; margin: 12mm; }
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #0f172a; margin: 0; padding: 16px; font-size: 11px; }
    .header { display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #1e293b; padding-bottom: 8px; margin-bottom: 12px; }
    h1 { font-size: 18px; margin: 0 0 4px 0; }
    .meta { color: #475569; font-size: 11px; }
    .stats { display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 12px; padding: 8px 12px; background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; }
    .stat strong { font-size: 13px; color: #0f172a; }
    table { width: 100%; border-collapse: collapse; }
    th, td { border: 1px solid #cbd5e1; padding: 5px 7px; text-align: left; vertical-align: top; }
    th { background: #f1f5f9; font-size: 10px; text-transform: uppercase; letter-spacing: 0.03em; color: #334155; }
    tr:nth-child(even) td { background: #f8fafc; }
    .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; white-space: nowrap; }
    .small { font-size: 10px; color: #334155; }
    @media print { body { padding: 0; } }
  </style>
</head>
<body>
  <div class="header">
    <div>
      <h1>Riepilogo VM / LXC e Associazioni</h1>
      <div class="meta">Generato il ${escapeHtml(new Date().toLocaleString('it-IT'))}${filterLabels.length ? ` • Filtri: ${escapeHtml(filterLabels.join(', '))}` : ''}</div>
    </div>
    <div class="meta">Proxmox &amp; MikroTik IP Manager</div>
  </div>
  <div class="stats">
    <div class="stat">Totale: <strong>${total}</strong></div>
    <div class="stat">VM (QEMU): <strong>${qemuCount}</strong></div>
    <div class="stat">Container (LXC): <strong>${lxcCount}</strong></div>
    <div class="stat">Gestione diretta: <strong>${directCount}</strong></div>
    <div class="stat">Clienti: <strong>${clientCount}</strong></div>
    <div class="stat">Con IP pubblico: <strong>${withPublicIp}</strong></div>
  </div>
  <table>
    <thead>
      <tr>
        <th>VMID</th>
        <th>Tipo</th>
        <th>Nome</th>
        <th>Nodo</th>
        <th>Stato</th>
        <th>Risorse</th>
        <th>Gestione / Cliente</th>
        <th>Servizio</th>
        <th>IP Privato</th>
        <th>IP Pubblico</th>
        <th>MikroTik</th>
        <th>Note</th>
      </tr>
    </thead>
    <tbody>
      ${rowsHtml || '<tr><td colspan="12" style="text-align:center;padding:16px;">Nessuna VM/LXC corrispondente ai filtri attuali.</td></tr>'}
    </tbody>
  </table>
  <script>window.onload = function() { window.focus(); window.print(); };</script>
</body>
</html>`;

    win.document.open();
    win.document.write(html);
    win.document.close();
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 bg-slate-900/80 border border-slate-800 rounded-xl p-4">
        <div className="flex flex-wrap items-center gap-3 flex-1 min-w-[260px]">
          <div className="relative flex-1 max-w-sm">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Cerca nome, VMID, IP, cliente, servizio..."
              className="w-full pl-9 pr-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-100 focus:outline-none focus:border-indigo-500"
            />
          </div>
          <select
            value={filterOwnership}
            onChange={(e) => setFilterOwnership(e.target.value as 'all' | 'direct' | 'client')}
            className="px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-200"
          >
            <option value="all">Tutte le gestioni</option>
            <option value="direct">Gestione diretta</option>
            <option value="client">Clienti</option>
          </select>
          <select
            value={filterType}
            onChange={(e) => setFilterType(e.target.value as 'all' | 'qemu' | 'lxc')}
            className="px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-200"
          >
            <option value="all">VM + LXC</option>
            <option value="qemu">Solo VM (QEMU)</option>
            <option value="lxc">Solo LXC</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handlePrintSummary}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 text-sm font-medium transition cursor-pointer"
          >
            <Printer className="w-4 h-4 text-slate-300" />
            Stampa riepilogo
          </button>
          <button
            onClick={handleSync}
            disabled={syncing}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-medium transition cursor-pointer"
          >
            <RefreshCw className={`w-4 h-4 ${syncing ? 'animate-spin' : ''}`} />
            {syncing ? 'Sincronizzazione...' : 'Sincronizza da Proxmox'}
          </button>
        </div>
      </div>

      <div className="bg-slate-900/80 border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-950/80 text-slate-400 uppercase text-xs border-b border-slate-800">
              <tr>
                <th className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => toggleSort('name')}
                    className="inline-flex items-center gap-1.5 hover:text-slate-200 cursor-pointer uppercase"
                  >
                    Macchina {renderSortIcon('name')}
                  </button>
                </th>
                <th className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => toggleSort('resources')}
                    className="inline-flex items-center gap-1.5 hover:text-slate-200 cursor-pointer uppercase"
                  >
                    Risorse {renderSortIcon('resources')}
                  </button>
                </th>
                <th className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => toggleSort('client')}
                    className="inline-flex items-center gap-1.5 hover:text-slate-200 cursor-pointer uppercase"
                  >
                    Gestione / Cliente {renderSortIcon('client')}
                  </button>
                </th>
                <th className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => toggleSort('service')}
                    className="inline-flex items-center gap-1.5 hover:text-slate-200 cursor-pointer uppercase"
                  >
                    Servizio {renderSortIcon('service')}
                  </button>
                </th>
                <th className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => toggleSort('private_ip')}
                    className="inline-flex items-center gap-1.5 hover:text-slate-200 cursor-pointer uppercase"
                  >
                    IP Privato {renderSortIcon('private_ip')}
                  </button>
                </th>
                <th className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => toggleSort('public_ip')}
                    className="inline-flex items-center gap-1.5 hover:text-slate-200 cursor-pointer uppercase"
                  >
                    IP Pubblico &amp; MikroTik {renderSortIcon('public_ip')}
                  </button>
                </th>
                <th className="px-4 py-3 text-right">Azioni</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {sorted.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-12 text-center text-slate-400">
                    Nessuna VM o LXC trovata. Configura Proxmox nelle Impostazioni e clicca "Sincronizza da Proxmox".
                  </td>
                </tr>
              ) : (
                sorted.map((vm) => (
                  <tr key={vm.id} className="hover:bg-slate-800/40 transition">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2.5">
                        <span
                          className={`w-2.5 h-2.5 rounded-full ${
                            vm.proxmox_status === 'running' ? 'bg-emerald-400' : 'bg-slate-500'
                          }`}
                          title={vm.proxmox_status}
                        />
                        <div>
                          <div className="font-medium text-slate-100 flex items-center gap-2">
                            <span>{vm.name}</span>
                            <span className="text-[11px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 uppercase">
                              {vm.vm_type === 'qemu' ? 'VM' : 'LXC'}
                            </span>
                          </div>
                          <div className="text-xs text-slate-400">
                            VMID {vm.proxmox_vmid} • Nodo {vm.node}
                          </div>
                        </div>
                      </div>
                    </td>

                    <td className="px-4 py-3 text-xs text-slate-300">
                      <div className="flex items-center gap-1.5">
                        <Cpu className="w-3.5 h-3.5 text-slate-500" />
                        <span>{vm.cpu_cores ?? '-'} vCPU</span>
                      </div>
                      <div className="flex items-center gap-1.5 text-slate-400 mt-0.5">
                        <HardDrive className="w-3.5 h-3.5 text-slate-500" />
                        <span>
                          {vm.memory_mb ? `${Math.round(vm.memory_mb / 1024)} GB RAM` : '-'} /{' '}
                          {vm.disk_gb ? `${vm.disk_gb} GB` : '-'}
                        </span>
                      </div>
                    </td>

                    <td className="px-4 py-3">
                      {vm.ownership_type === 'client' ? (
                        <div>
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs bg-amber-500/15 text-amber-300 border border-amber-500/30">
                            <User className="w-3 h-3" /> Cliente
                          </span>
                          <div className="text-xs text-slate-200 mt-1 font-medium">
                            {vm.client_name || 'Non selezionato'}
                          </div>
                        </div>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs bg-sky-500/15 text-sky-300 border border-sky-500/30">
                          <Server className="w-3 h-3" /> Gestione diretta
                        </span>
                      )}
                    </td>

                    <td className="px-4 py-3">
                      {vm.service_type ? (
                        <span className="text-xs px-2 py-1 rounded-md bg-slate-800 text-slate-200 border border-slate-700">
                          {vm.service_type}
                        </span>
                      ) : (
                        <span className="text-xs text-slate-500 italic">Non specificato</span>
                      )}
                    </td>

                    <td className="px-4 py-3 font-mono text-xs">
                      {vm.private_ip ? (
                        <div>
                          <span className="text-slate-100">{vm.private_ip}</span>
                          {!vm.proxmox_private_ip && (
                            <span className="block text-[10px] text-slate-400">manuale</span>
                          )}
                        </div>
                      ) : (
                        <span className="text-amber-400/80 text-xs">Mancante</span>
                      )}
                    </td>

                    <td className="px-4 py-3">
                      {vm.public_ip_address ? (
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs px-2 py-1 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                            {vm.public_ip_address}
                          </span>
                          {vm.mikrotik_synced ? (
                            <span title="Configurato su MikroTik (/ip/address + 2 netmap)">
                              <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                            </span>
                          ) : (
                            <span title="Solo su DB (non sincronizzato su MikroTik)">
                              <ShieldAlert className="w-4 h-4 text-amber-400" />
                            </span>
                          )}
                        </div>
                      ) : (
                        <button
                          onClick={() => openAssignIp(vm)}
                          className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-md bg-indigo-500/15 text-indigo-300 hover:bg-indigo-500/25 border border-indigo-500/30 transition cursor-pointer"
                        >
                          <Globe className="w-3.5 h-3.5" /> Assegna IP
                        </button>
                      )}
                    </td>

                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          onClick={() => openEdit(vm)}
                          title="Modifica gestione, cliente, servizio, IP privato"
                          className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 transition cursor-pointer"
                        >
                          <Edit3 className="w-4 h-4" />
                        </button>
                        {vm.public_ip_address && (
                          <>
                            <button
                              onClick={() => openChangeIp(vm)}
                              title="Cambia IP pubblico (e aggiorna DNS Cloudflare)"
                              className="p-1.5 rounded-lg bg-slate-800 hover:bg-indigo-600/30 text-indigo-300 transition cursor-pointer"
                            >
                              <ArrowLeftRight className="w-4 h-4" />
                            </button>
                            <button
                              onClick={() => handleUnassignIp(vm)}
                              title="Rilascia IP pubblico e rimuovi da MikroTik"
                              className="p-1.5 rounded-lg bg-slate-800 hover:bg-amber-600/30 text-amber-300 transition cursor-pointer"
                            >
                              <Link2Off className="w-4 h-4" />
                            </button>
                          </>
                        )}
                        <button
                          onClick={() => handleArchive(vm)}
                          title="Archivia macchina e libera IP"
                          className="p-1.5 rounded-lg bg-slate-800 hover:bg-rose-600/30 text-rose-300 transition cursor-pointer"
                        >
                          <Archive className="w-4 h-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Modal Modifica VM/LXC */}
      {editingVm && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <form
            onSubmit={handleSaveEdit}
            className="bg-slate-900 border border-slate-800 rounded-2xl max-w-lg w-full p-6 space-y-4 shadow-2xl"
          >
            <h3 className="text-lg font-semibold text-white">
              Configura {editingVm.name} (VMID {editingVm.proxmox_vmid})
            </h3>

            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Tipologia Gestione</label>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setEditOwnership('direct')}
                  className={`py-2 px-3 rounded-lg text-sm border transition cursor-pointer ${
                    editOwnership === 'direct'
                      ? 'bg-sky-500/20 border-sky-500 text-sky-200'
                      : 'bg-slate-950 border-slate-800 text-slate-400'
                  }`}
                >
                  Gestione diretta
                </button>
                <button
                  type="button"
                  onClick={() => setEditOwnership('client')}
                  className={`py-2 px-3 rounded-lg text-sm border transition cursor-pointer ${
                    editOwnership === 'client'
                      ? 'bg-amber-500/20 border-amber-500 text-amber-200'
                      : 'bg-slate-950 border-slate-800 text-slate-400'
                  }`}
                >
                  Cliente
                </button>
              </div>
            </div>

            {editOwnership === 'client' && (
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">
                  Cliente (Rubrica Fatture in Cloud)
                </label>
                <SearchableClientSelect
                  clients={clients}
                  value={editClientId}
                  onChange={setEditClientId}
                  emptyLabel="-- Seleziona cliente --"
                  className="w-full py-2 text-sm"
                />
              </div>
            )}

            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Tipologia Servizio Erogato</label>
              <select
                value={editServiceType}
                onChange={(e) => setEditServiceType(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-100"
              >
                <option value="">-- Seleziona tipologia --</option>
                {serviceTypes.map((st) => (
                  <option key={st.id} value={st.name}>
                    {st.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">
                Indirizzo IP Privato{' '}
                {editingVm.proxmox_private_ip && (
                  <span className="text-emerald-400">(Rilevato da Proxmox: {editingVm.proxmox_private_ip})</span>
                )}
              </label>
              <input
                type="text"
                value={editPrivateIp}
                onChange={(e) => setEditPrivateIp(e.target.value)}
                placeholder="es. 10.10.20.15"
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Note</label>
              <textarea
                rows={2}
                value={editNotes}
                onChange={(e) => setEditNotes(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-100"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setEditingVm(null)}
                className="px-4 py-2 rounded-lg bg-slate-800 text-slate-300 text-sm cursor-pointer"
              >
                Annulla
              </button>
              <button
                type="submit"
                disabled={saving}
                className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium cursor-pointer"
              >
                {saving ? 'Salvataggio...' : 'Salva'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Modal Assegna IP Pubblico */}
      {assignVm && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <form
            onSubmit={handleAssignIp}
            className="bg-slate-900 border border-slate-800 rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl"
          >
            <h3 className="text-lg font-semibold text-white">Assegna IP Pubblico a {assignVm.name}</h3>

            {!assignVm.private_ip ? (
              <div className="p-3 rounded-lg bg-rose-500/15 border border-rose-500/30 text-rose-200 text-xs">
                Attenzione: questa macchina non ha ancora un indirizzo IP privato. Impostalo prima tramite il tasto
                Modifica, necessario per creare le regole netmap su MikroTik.
              </div>
            ) : (
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-300 space-y-1">
                <div>
                  IP Privato destinazione: <span className="font-mono text-white">{assignVm.private_ip}</span>
                </div>
                <div className="text-slate-400">
                  MikroTik eseguirà: <code>/ip/address</code> + 2 regole <code>netmap</code> (dstnat & srcnat) in{' '}
                  <code>/ip/firewall/nat</code>.
                </div>
              </div>
            )}

            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">
                Seleziona IP Pubblico disponibile ({availableIps.length} liberi)
              </label>
              <select
                value={selectedIpId}
                onChange={(e) => setSelectedIpId(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
                required
              >
                {availableIps.length === 0 && <option value="">Nessun IP libero disponibile</option>}
                {availableIps.map((ip) => (
                  <option key={ip.id} value={ip.id}>
                    {ip.ip_address}
                  </option>
                ))}
              </select>
            </div>

            <label className="flex items-center gap-2 text-sm text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={applyMikrotik}
                onChange={(e) => setApplyMikrotik(e.target.checked)}
                className="rounded border-slate-700 bg-slate-950"
              />
              Applica configurazione automaticamente su MikroTik via API
            </label>

            {applyMikrotik && (
              <div className="bg-slate-950 border border-slate-800 rounded-xl p-3 space-y-2.5 text-xs">
                <div className="font-medium text-slate-300">Modalità /ip/address su MikroTik</div>
                <label className="flex items-center gap-2 text-slate-300 cursor-pointer">
                  <input
                    type="radio"
                    name="assignMtMode"
                    checked={assignMtMode === 'standard'}
                    onChange={() => setAssignMtMode('standard')}
                  />
                  Standard (IP con netmask della subnet + network automatico)
                </label>
                <label className="flex items-center gap-2 text-slate-300 cursor-pointer">
                  <input
                    type="radio"
                    name="assignMtMode"
                    checked={assignMtMode === 'manual_network'}
                    onChange={() => setAssignMtMode('manual_network')}
                  />
                  Senza netmask + IP network manuale
                </label>
                {assignMtMode === 'manual_network' && (
                  <div>
                    <label className="block text-slate-400 mb-1">IP Network manuale</label>
                    <input
                      type="text"
                      required
                      value={assignMtNetwork}
                      onChange={(e) => setAssignMtNetwork(e.target.value)}
                      placeholder="es. 203.0.113.1"
                      className="w-full px-3 py-1.5 bg-slate-900 border border-slate-700 rounded-lg font-mono text-slate-100"
                    />
                  </div>
                )}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setAssignVm(null)}
                className="px-4 py-2 rounded-lg bg-slate-800 text-slate-300 text-sm cursor-pointer"
              >
                Annulla
              </button>
              <button
                type="submit"
                disabled={assigning || !assignVm.private_ip || !selectedIpId}
                className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-medium cursor-pointer"
              >
                {assigning ? 'Configurazione...' : 'Assegna IP'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Modal Cambia IP Pubblico + Cloudflare */}
      {changeVm && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <form
            onSubmit={handleChangeIp}
            className="bg-slate-900 border border-slate-800 rounded-2xl max-w-lg w-full p-6 space-y-4 shadow-2xl"
          >
            <h3 className="text-lg font-semibold text-white">
              Cambia IP Pubblico a {changeVm.name}
            </h3>
            <div className="text-xs text-slate-400">
              IP attuale: <span className="font-mono text-emerald-300">{changeVm.public_ip_address}</span> → IP
              privato: <span className="font-mono text-slate-200">{changeVm.private_ip || 'Non impostato'}</span>
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">Nuovo IP Pubblico disponibile</label>
              <select
                value={newIpId}
                onChange={(e) => setNewIpId(e.target.value)}
                required
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
              >
                {availableIps.length === 0 && <option value="">Nessun IP disponibile</option>}
                {availableIps.map((ip) => (
                  <option key={ip.id} value={ip.id}>
                    {ip.ip_address}
                  </option>
                ))}
              </select>
            </div>

            <label className="flex items-center gap-2 text-sm text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={changeApplyMikrotik}
                onChange={(e) => setChangeApplyMikrotik(e.target.checked)}
                className="rounded border-slate-700 bg-slate-950"
              />
              Aggiorna regole su MikroTik (rimuovi vecchio IP e configura nuovo)
            </label>

            {changeApplyMikrotik && (
              <div className="bg-slate-950 border border-slate-800 rounded-xl p-3 space-y-2.5 text-xs">
                <div className="font-medium text-slate-300">Modalità /ip/address su MikroTik</div>
                <label className="flex items-center gap-2 text-slate-300 cursor-pointer">
                  <input
                    type="radio"
                    name="changeMtMode"
                    checked={changeMtMode === 'standard'}
                    onChange={() => setChangeMtMode('standard')}
                  />
                  Standard (IP con netmask della subnet + network automatico)
                </label>
                <label className="flex items-center gap-2 text-slate-300 cursor-pointer">
                  <input
                    type="radio"
                    name="changeMtMode"
                    checked={changeMtMode === 'manual_network'}
                    onChange={() => setChangeMtMode('manual_network')}
                  />
                  Senza netmask + IP network manuale
                </label>
                {changeMtMode === 'manual_network' && (
                  <div>
                    <label className="block text-slate-400 mb-1">IP Network manuale</label>
                    <input
                      type="text"
                      required
                      value={changeMtNetwork}
                      onChange={(e) => setChangeMtNetwork(e.target.value)}
                      placeholder="es. 203.0.113.1"
                      className="w-full px-3 py-1.5 bg-slate-900 border border-slate-700 rounded-lg font-mono text-slate-100"
                    />
                  </div>
                )}
              </div>
            )}

            <div className="bg-slate-950 border border-slate-800 rounded-xl p-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-orange-300 flex items-center gap-1.5">
                  <Cloud className="w-3.5 h-3.5" /> Record DNS Cloudflare su {changeVm.public_ip_address}
                </span>
                {cfMatches.length > 0 && (
                  <label className="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={changeUpdateCf}
                      onChange={(e) => setChangeUpdateCf(e.target.checked)}
                    />
                    Aggiorna selezionati
                  </label>
                )}
              </div>
              {cfMatches.length === 0 ? (
                <p className="text-xs text-slate-500">
                  Nessun record A Cloudflare trovato in cache per questo IP. (Esegui &quot;Verifica DNS Cloudflare&quot; in
                  Pool IP Pubblici se necessario.)
                </p>
              ) : (
                <div className="max-h-36 overflow-y-auto space-y-1">
                  {cfMatches.map((rec) => (
                    <label
                      key={rec.record_id}
                      className="flex items-center justify-between text-xs px-2 py-1 rounded bg-slate-900/80 cursor-pointer"
                    >
                      <span className="flex items-center gap-2 font-mono text-slate-200">
                        <input
                          type="checkbox"
                          disabled={!changeUpdateCf}
                          checked={!!selectedCfIds[rec.record_id]}
                          onChange={(e) =>
                            setSelectedCfIds((prev) => ({ ...prev, [rec.record_id]: e.target.checked }))
                          }
                        />
                        {rec.record_name}
                      </span>
                      <span className="text-slate-400">{rec.proxied ? 'Proxied' : 'DNS Only'}</span>
                    </label>
                  ))}
                </div>
              )}
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setChangeVm(null)}
                className="px-4 py-2 rounded-lg bg-slate-800 text-slate-300 text-sm cursor-pointer"
              >
                Annulla
              </button>
              <button
                type="submit"
                disabled={changingIp || !changeVm.private_ip || !newIpId}
                className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-medium cursor-pointer"
              >
                {changingIp ? 'Cambio in corso...' : 'Conferma Cambio IP'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
