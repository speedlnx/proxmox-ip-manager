import React, { useState } from 'react';
import { RefreshCw, Search, Users } from 'lucide-react';
import { api } from '../api';
import type { Client } from '../types';

interface ClientsTabProps {
  clients: Client[];
  onRefresh: () => Promise<void>;
  onNotify: (type: 'success' | 'error', text: string) => void;
}

export const ClientsTab: React.FC<ClientsTabProps> = ({ clients, onRefresh, onNotify }) => {
  const [search, setSearch] = useState('');
  const [syncing, setSyncing] = useState(false);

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
                    <td className="px-4 py-3 font-medium text-slate-100">{c.name}</td>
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
    </div>
  );
};
