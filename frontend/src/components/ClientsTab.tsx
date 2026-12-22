import React, { useState } from 'react';
import {
  Box,
  Database,
  Globe,
  Layers,
  Mail,
  RefreshCw,
  Router,
  Search,
  Server,
  Users,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { Client, ClientServicesSummary } from '../types';

const SECTION_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  server: Server,
  box: Box,
  globe: Globe,
  database: Database,
  mail: Mail,
  router: Router,
};

interface ClientsTabProps {
  clients: Client[];
  onRefresh: () => Promise<void>;
  onNotify: (type: 'success' | 'error', text: string) => void;
}

export const ClientsTab: React.FC<ClientsTabProps> = ({ clients, onRefresh, onNotify }) => {
  const [search, setSearch] = useState('');
  const [syncing, setSyncing] = useState(false);
  const [selectedClient, setSelectedClient] = useState<Client | null>(null);
  const [servicesData, setServicesData] = useState<ClientServicesSummary | null>(null);
  const [loadingServices, setLoadingServices] = useState(false);

  const openClientServices = async (client: Client) => {
    setSelectedClient(client);
    setServicesData(null);
    setLoadingServices(true);
    try {
      const data = await api.getClientServices(client.id);
      setServicesData(data);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore caricamento servizi cliente');
    } finally {
      setLoadingServices(false);
    }
  };

  const filtered = clients.filter((c) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return [c.name, c.vat_number || '', c.tax_code || '', c.email || '', c.city || '']
      .join(' ')
      .toLowerCase()
      .includes(q);
  });

  const handleSync = async () => {
    setSyncing(true);
    try {
      const res = await api.syncClients();
      await onRefresh();
      onNotify(
        'success',
        `Rubrica Fatture in Cloud sincronizzata: ${res.imported} nuovi, ${res.updated} aggiornati (totale ${res.total}).`,
      );
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore sync Fatture in Cloud');
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 bg-slate-900/80 border border-slate-800 rounded-xl p-4">
        <div className="relative flex-1 max-w-sm">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Cerca ragione sociale, P.IVA, email, città..."
            className="w-full pl-9 pr-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-100 focus:outline-none focus:border-indigo-500"
          />
        </div>

        <button
          onClick={handleSync}
          disabled={syncing}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-medium transition cursor-pointer"
        >
          <RefreshCw className={`w-4 h-4 ${syncing ? 'animate-spin' : ''}`} />
          {syncing ? 'Sincronizzazione...' : 'Sincronizza da Fatture in Cloud'}
        </button>
      </div>

      <div className="bg-slate-900/80 border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-950/80 text-slate-400 uppercase text-xs border-b border-slate-800">
              <tr>
                <th className="px-4 py-3">Ragione Sociale</th>
                <th className="px-4 py-3">P.IVA / C.F.</th>
                <th className="px-4 py-3">Contatti</th>
                <th className="px-4 py-3">Località</th>
                <th className="px-4 py-3">ID FiC</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-12 text-center text-slate-400">
                    <Users className="w-8 h-8 mx-auto mb-2 text-slate-600" />
                    Nessun cliente in rubrica. Configura Fatture in Cloud nelle Impostazioni e sincronizza.
                  </td>
                </tr>
              ) : (
                filtered.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-800/40">
                    <td className="px-4 py-3 font-medium text-slate-100">
                      <button
                        type="button"
                        onClick={() => openClientServices(c)}
                        className="text-left font-medium text-indigo-300 hover:text-indigo-200 hover:underline cursor-pointer"
                      >
                        {c.name}
                      </button>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-300">
                      <div>{c.vat_number || '-'}</div>
                      {c.tax_code && <div className="text-slate-500">{c.tax_code}</div>}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-300">
                      <div>{c.email || '-'}</div>
                      {c.phone && <div className="text-slate-500">{c.phone}</div>}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-300">
                      {c.city || '-'} {c.country ? `(${c.country})` : ''}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-500">#{c.fic_id}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {selectedClient && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-800 rounded-2xl max-w-3xl w-full max-h-[88vh] flex flex-col shadow-2xl">
            <div className="flex items-start justify-between px-6 py-4 border-b border-slate-800">
              <div>
                <h3 className="text-lg font-semibold text-white">{selectedClient.name}</h3>
                <div className="text-xs text-slate-400 mt-0.5">
                  {selectedClient.vat_number ? `P.IVA ${selectedClient.vat_number} · ` : ''}
                  {selectedClient.email || 'Nessuna email'}
                  {servicesData ? ` · ${servicesData.total_services} servizi attivi` : ''}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedClient(null)}
                className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-6 overflow-y-auto space-y-4">
              {loadingServices ? (
                <div className="text-sm text-slate-400 py-8 text-center">Caricamento servizi associati...</div>
              ) : !servicesData ? (
                <div className="text-sm text-rose-400 py-8 text-center">Impossibile caricare i servizi del cliente.</div>
              ) : (
                <>
                  <div className="flex flex-wrap gap-2">
                    {servicesData.sections.map((sec) => {
                      const Icon = SECTION_ICONS[sec.icon] || Layers;
                      return (
                        <span
                          key={sec.key}
                          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200"
                        >
                          <Icon className="w-3.5 h-3.5 text-indigo-400" />
                          <span>{sec.label}:</span>
                          <strong className="text-white">{sec.count}</strong>
                        </span>
                      );
                    })}
                  </div>

                  {servicesData.sections.map((sec) => {
                    const Icon = SECTION_ICONS[sec.icon] || Layers;
                    return (
                      <div key={sec.key} className="bg-slate-950 border border-slate-800 rounded-xl overflow-hidden">
                        <div className="px-4 py-2.5 bg-slate-900/70 border-b border-slate-800 flex items-center justify-between">
                          <span className="inline-flex items-center gap-2 text-sm font-semibold text-white">
                            <Icon className="w-4 h-4 text-indigo-400" />
                            {sec.label}
                          </span>
                          <span className="text-xs px-2 py-0.5 rounded-full bg-slate-800 text-slate-300">
                            {sec.count}
                          </span>
                        </div>
                        {sec.items.length === 0 ? (
                          <div className="px-4 py-3 text-xs text-slate-500">Nessun elemento attivo associato.</div>
                        ) : (
                          <div className="divide-y divide-slate-800/70">
                            {sec.items.map((item) => (
                              <div key={`${sec.key}-${item.id}`} className="px-4 py-2.5 flex items-center justify-between gap-3">
                                <div className="min-w-0">
                                  <div className="text-sm font-medium text-slate-100 truncate">{item.title}</div>
                                  {item.subtitle && (
                                    <div className="text-xs text-slate-400 truncate">{item.subtitle}</div>
                                  )}
                                </div>
                                {item.status && (
                                  <span
                                    className={`text-[11px] px-2 py-0.5 rounded-full border shrink-0 ${
                                      item.active
                                        ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                                        : 'bg-slate-800 text-slate-400 border-slate-700'
                                    }`}
                                  >
                                    {item.status}
                                  </span>
                                )}
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
