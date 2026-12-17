import { useCallback, useEffect, useState } from 'react';
import { Archive, Globe, Layers, Network, Router as RouterIcon, Server, Settings, Users } from 'lucide-react';
import { api } from './api';
import { ArchiveTab } from './components/ArchiveTab';
import { ClientsTab } from './components/ClientsTab';
import { IpPoolsTab } from './components/IpPoolsTab';
import { IspConfigTab } from './components/IspConfigTab';
import { RoutersTab } from './components/RoutersTab';
import { SettingsTab } from './components/SettingsTab';
import { VmsTab } from './components/VmsTab';
import type { Client, CustomerRouter, DashboardStats, IpSubnet, PublicIp, ServiceType, VirtualMachine } from './types';

type TabKey = 'vms' | 'ips' | 'routers' | 'ispconfig' | 'clients' | 'archive' | 'settings';

export function App() {
  const [tab, setTab] = useState<TabKey>('vms');
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [vms, setVms] = useState<VirtualMachine[]>([]);
  const [archivedVms, setArchivedVms] = useState<VirtualMachine[]>([]);
  const [subnets, setSubnets] = useState<IpSubnet[]>([]);
  const [availableIps, setAvailableIps] = useState<PublicIp[]>([]);
  const [clients, setClients] = useState<Client[]>([]);
  const [routers, setRouters] = useState<CustomerRouter[]>([]);
  const [serviceTypes, setServiceTypes] = useState<ServiceType[]>([]);
  const [notice, setNotice] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const notify = useCallback((type: 'success' | 'error', text: string) => {
    setNotice({ type, text });
    setTimeout(() => setNotice(null), 6000);
  }, []);

  const refreshAll = useCallback(async () => {
    try {
      const [s, active, arch, subs, avail, cls, rts, st] = await Promise.all([
        api.getStats(),
        api.listVms({ archived: false }),
        api.listVms({ archived: true }),
        api.listSubnets(),
        api.listAvailableIps(),
        api.listClients(),
        api.listRouters(),
        api.listServiceTypes(),
      ]);
      setStats(s);
      setVms(active);
      setArchivedVms(arch);
      setSubnets(subs);
      setAvailableIps(avail);
      setClients(cls);
      setRouters(rts);
      setServiceTypes(st);
    } catch (err) {
      notify('error', err instanceof Error ? err.message : 'Errore caricamento dati dal backend');
    }
  }, [notify]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const navItems: { key: TabKey; label: string; icon: typeof Server; badge?: number; alert?: boolean }[] = [
    { key: 'vms', label: 'VM & LXC', icon: Server, badge: stats?.total_active_vms },
    { key: 'ips', label: 'Classi IP Pubblici', icon: Network, badge: stats?.available_public_ips },
    {
      key: 'routers',
      label: 'Router Clienti',
      icon: RouterIcon,
      badge: stats?.total_routers,
      alert: (stats?.routers_with_changes ?? 0) > 0,
    },
    { key: 'ispconfig', label: 'ISPConfig', icon: Layers, badge: stats?.total_ispconfig_servers },
    { key: 'clients', label: 'Rubrica Clienti', icon: Users, badge: stats?.total_clients },
    { key: 'archive', label: 'Archivio', icon: Archive, badge: stats?.total_archived_vms },
    { key: 'settings', label: 'Impostazioni', icon: Settings },
  ];

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/70 backdrop-blur sticky top-0 z-30">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-indigo-600/20 border border-indigo-500/40 flex items-center justify-center text-indigo-400">
              <Globe className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold text-white leading-tight">Proxmox & MikroTik IP Manager</h1>
              <p className="text-xs text-slate-400">
                Gestione VM/LXC, Clienti Fatture in Cloud e Netmap MikroTik
              </p>
            </div>
          </div>

          {stats && (
            <div className="flex flex-wrap items-center gap-4 text-xs">
              <div className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-800">
                <span className="text-slate-400">Macchine attive:</span>{' '}
                <span className="font-semibold text-white">{stats.total_active_vms}</span>{' '}
                <span className="text-slate-500">({stats.total_qemu} VM / {stats.total_lxc} LXC)</span>
              </div>
              <div className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-800">
                <span className="text-slate-400">IP Pubblici liberi:</span>{' '}
                <span className="font-semibold text-emerald-400">{stats.available_public_ips}</span>
                <span className="text-slate-500"> / {stats.total_public_ips}</span>
              </div>
              {stats.routers_with_changes > 0 && (
                <button
                  onClick={() => setTab('routers')}
                  className="px-3 py-1.5 rounded-lg bg-amber-500/15 border border-amber-500/40 text-amber-300 font-medium cursor-pointer"
                >
                  {stats.routers_with_changes} router con modifiche config
                </button>
              )}
            </div>
          )}
        </div>

        <div className="max-w-7xl mx-auto px-4 sm:px-6 flex gap-1 overflow-x-auto">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = tab === item.key;
            return (
              <button
                key={item.key}
                onClick={() => setTab(item.key)}
                className={`inline-flex items-center gap-2 px-4 py-2.5 text-sm font-medium border-b-2 transition whitespace-nowrap cursor-pointer ${
                  active
                    ? 'border-indigo-500 text-indigo-300 bg-indigo-500/5'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Icon className="w-4 h-4" />
                <span>{item.label}</span>
                {item.badge !== undefined && (
                  <span
                    className={`text-[11px] px-1.5 py-0.5 rounded-full ${
                      item.alert ? 'bg-amber-500/25 text-amber-300' : 'bg-slate-800 text-slate-300'
                    }`}
                  >
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-4">
        {notice && (
          <div
            className={`px-4 py-3 rounded-xl border text-sm ${
              notice.type === 'success'
                ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
                : 'bg-rose-500/15 border-rose-500/40 text-rose-200'
            }`}
          >
            {notice.text}
          </div>
        )}

        {tab === 'vms' && (
          <VmsTab
            vms={vms}
            clients={clients}
            serviceTypes={serviceTypes}
            availableIps={availableIps}
            onRefresh={refreshAll}
            onNotify={notify}
          />
        )}
        {tab === 'ips' && <IpPoolsTab subnets={subnets} onRefresh={refreshAll} onNotify={notify} />}
        {tab === 'routers' && (
          <RoutersTab routers={routers} clients={clients} onRefresh={refreshAll} onNotify={notify} />
        )}
        {tab === 'ispconfig' && (
          <IspConfigTab clients={clients} onRefresh={refreshAll} onNotify={notify} />
        )}
        {tab === 'clients' && <ClientsTab clients={clients} onRefresh={refreshAll} onNotify={notify} />}
        {tab === 'archive' && <ArchiveTab archivedVms={archivedVms} />}
        {tab === 'settings' && (
          <SettingsTab serviceTypes={serviceTypes} onRefresh={refreshAll} onNotify={notify} />
        )}
      </main>
    </div>
  );
}

export default App;
