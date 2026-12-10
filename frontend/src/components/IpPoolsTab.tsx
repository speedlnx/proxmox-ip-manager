import React, { useState } from 'react';
import { ChevronDown, ChevronRight, Lock, Network, Plus, Trash2, Unlock } from 'lucide-react';
import { api } from '../api';
import type { IpSubnet, PublicIp } from '../types';

interface IpPoolsTabProps {
  subnets: IpSubnet[];
  onRefresh: () => Promise<void>;
  onNotify: (type: 'success' | 'error', text: string) => void;
}

export const IpPoolsTab: React.FC<IpPoolsTabProps> = ({ subnets, onRefresh, onNotify }) => {
  const [showAdd, setShowAdd] = useState(false);
  const [expandedIds, setExpandedIds] = useState<Record<number, boolean>>({});
  const [name, setName] = useState('');
  const [cidr, setCidr] = useState('');
  const [gateway, setGateway] = useState('');
  const [mikrotikInterface, setMikrotikInterface] = useState('ether1');
  const [excludeNetBcast, setExcludeNetBcast] = useState(true);
  const [notes, setNotes] = useState('');
  const [saving, setSaving] = useState(false);

  const totalIps = subnets.reduce((acc, s) => acc + s.total_ips, 0);
  const availIps = subnets.reduce((acc, s) => acc + s.available_ips, 0);
  const assignedIps = subnets.reduce((acc, s) => acc + s.assigned_ips, 0);

  const toggleExpand = (id: number) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const created = await api.createSubnet({
        name,
        cidr,
        gateway: gateway.trim() || null,
        mikrotik_interface: mikrotikInterface.trim() || 'ether1',
        exclude_network_broadcast: excludeNetBcast,
        notes: notes.trim() || null,
      });
      setShowAdd(false);
      setName('');
      setCidr('');
      setGateway('');
      setNotes('');
      setExpandedIds((prev) => ({ ...prev, [created.id]: true }));
      await onRefresh();
      onNotify('success', `Classe IP ${created.cidr} creata con ${created.total_ips} indirizzi.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore creazione classe IP');
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteSubnet = async (subnet: IpSubnet) => {
    if (!confirm(`Eliminare la classe ${subnet.cidr}?`)) return;
    try {
      await api.deleteSubnet(subnet.id);
      await onRefresh();
      onNotify('success', `Classe ${subnet.cidr} eliminata.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore eliminazione classe');
    }
  };

  const handleToggleReserve = async (ip: PublicIp) => {
    const nextStatus = ip.status === 'reserved' ? 'available' : 'reserved';
    try {
      await api.updateIp(ip.id, { status: nextStatus });
      await onRefresh();
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore aggiornamento IP');
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 bg-slate-900/80 border border-slate-800 rounded-xl p-4">
        <div className="flex flex-wrap items-center gap-6 text-sm">
          <div>
            <span className="text-slate-400">IP Totali:</span>{' '}
            <span className="font-semibold text-white">{totalIps}</span>
          </div>
          <div>
            <span className="text-slate-400">Disponibili:</span>{' '}
            <span className="font-semibold text-emerald-400">{availIps}</span>
          </div>
          <div>
            <span className="text-slate-400">Assegnati:</span>{' '}
            <span className="font-semibold text-indigo-400">{assignedIps}</span>
          </div>
        </div>

        <button
          onClick={() => setShowAdd(true)}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium transition cursor-pointer"
        >
          <Plus className="w-4 h-4" /> Nuova Classe IP
        </button>
      </div>

      {subnets.length === 0 ? (
        <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-12 text-center text-slate-400">
          Nessuna classe IP pubblica configurata. Aggiungi una subnet CIDR (es. 203.0.113.0/29).
        </div>
      ) : (
        <div className="space-y-3">
          {subnets.map((subnet) => {
            const isOpen = !!expandedIds[subnet.id];
            const usedPct = subnet.total_ips
              ? Math.round(((subnet.assigned_ips + subnet.reserved_ips) / subnet.total_ips) * 100)
              : 0;
            return (
              <div key={subnet.id} className="bg-slate-900/80 border border-slate-800 rounded-xl overflow-hidden">
                <div
                  onClick={() => toggleExpand(subnet.id)}
                  className="p-4 flex flex-wrap items-center justify-between gap-4 cursor-pointer hover:bg-slate-800/30 transition"
                >
                  <div className="flex items-center gap-3">
                    {isOpen ? (
                      <ChevronDown className="w-5 h-5 text-slate-400" />
                    ) : (
                      <ChevronRight className="w-5 h-5 text-slate-400" />
                    )}
                    <Network className="w-5 h-5 text-indigo-400" />
                    <div>
                      <div className="font-semibold text-white flex items-center gap-2">
                        <span>{subnet.name}</span>
                        <span className="font-mono text-xs px-2 py-0.5 rounded bg-slate-800 text-indigo-300">
                          {subnet.cidr}
                        </span>
                      </div>
                      <div className="text-xs text-slate-400 mt-0.5">
                        Network: <span className="font-mono">{subnet.network}</span> • Interfaccia MikroTik:{' '}
                        <span className="font-mono">{subnet.mikrotik_interface}</span>
                        {subnet.gateway && (
                          <>
                            {' '}
                            • GW: <span className="font-mono">{subnet.gateway}</span>
                          </>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-4">
                    <div className="text-right">
                      <div className="text-xs">
                        <span className="text-emerald-400 font-semibold">{subnet.available_ips} liberi</span>
                        <span className="text-slate-500"> / {subnet.total_ips} totali</span>
                      </div>
                      <div className="w-36 h-1.5 bg-slate-800 rounded-full mt-1 overflow-hidden">
                        <div className="h-full bg-indigo-500" style={{ width: `${usedPct}%` }} />
                      </div>
                    </div>

                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDeleteSubnet(subnet);
                      }}
                      title="Elimina classe IP"
                      className="p-2 rounded-lg bg-slate-800 hover:bg-rose-600/30 text-rose-300 transition cursor-pointer"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </div>

                {isOpen && (
                  <div className="border-t border-slate-800 overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-slate-950/70 text-slate-400 uppercase">
                        <tr>
                          <th className="px-4 py-2.5">Indirizzo IP</th>
                          <th className="px-4 py-2.5">Stato</th>
                          <th className="px-4 py-2.5">Macchina Assegnata</th>
                          <th className="px-4 py-2.5">MikroTik IDs</th>
                          <th className="px-4 py-2.5 text-right">Azioni</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/60">
                        {subnet.ips.map((ip) => (
                          <tr key={ip.id} className="hover:bg-slate-800/20">
                            <td className="px-4 py-2.5 font-mono text-sm text-slate-100">{ip.ip_address}</td>
                            <td className="px-4 py-2.5">
                              {ip.status === 'available' && (
                                <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                                  Disponibile
                                </span>
                              )}
                              {ip.status === 'assigned' && (
                                <span className="px-2 py-0.5 rounded-full bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">
                                  Assegnato
                                </span>
                              )}
                              {ip.status === 'reserved' && (
                                <span className="px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30">
                                  Riservato {ip.notes ? `(${ip.notes})` : ''}
                                </span>
                              )}
                            </td>
                            <td className="px-4 py-2.5 text-slate-300">
                              {ip.assigned_vm_name ? (
                                <span>
                                  {ip.assigned_vm_name}{' '}
                                  <span className="text-slate-500">(VMID {ip.assigned_vm_vmid})</span>
                                </span>
                              ) : (
                                <span className="text-slate-600">-</span>
                              )}
                            </td>
                            <td className="px-4 py-2.5 font-mono text-[11px] text-slate-400">
                              {ip.mikrotik_synced ? (
                                <span>
                                  addr:{ip.mikrotik_address_id || '?'} | dst:{ip.mikrotik_dstnat_id || '?'} | src:
                                  {ip.mikrotik_srcnat_id || '?'}
                                </span>
                              ) : (
                                <span className="text-slate-600">-</span>
                              )}
                            </td>
                            <td className="px-4 py-2.5 text-right">
                              {ip.status !== 'assigned' && (
                                <button
                                  onClick={() => handleToggleReserve(ip)}
                                  className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
                                >
                                  {ip.status === 'reserved' ? (
                                    <>
                                      <Unlock className="w-3 h-3" /> Libera
                                    </>
                                  ) : (
                                    <>
                                      <Lock className="w-3 h-3" /> Riserva
                                    </>
                                  )}
                                </button>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {showAdd && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <form
            onSubmit={handleCreate}
            className="bg-slate-900 border border-slate-800 rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl"
          >
            <h3 className="text-lg font-semibold text-white">Nuova Classe IP Pubblica</h3>

            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Nome descrittivo</label>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="es. Classe /29 Datacenter"
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-100"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Subnet CIDR</label>
              <input
                type="text"
                required
                value={cidr}
                onChange={(e) => setCidr(e.target.value)}
                placeholder="es. 203.0.113.0/29"
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">Gateway (opzionale)</label>
                <input
                  type="text"
                  value={gateway}
                  onChange={(e) => setGateway(e.target.value)}
                  placeholder="es. 203.0.113.1"
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">Interfaccia MikroTik</label>
                <input
                  type="text"
                  required
                  value={mikrotikInterface}
                  onChange={(e) => setMikrotikInterface(e.target.value)}
                  placeholder="ether1"
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
                />
              </div>
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={excludeNetBcast}
                onChange={(e) => setExcludeNetBcast(e.target.checked)}
                className="rounded border-slate-700 bg-slate-950"
              />
              Escludi indirizzo di network e broadcast (consigliato per /30 o più grandi)
            </label>

            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Note</label>
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-100"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowAdd(false)}
                className="px-4 py-2 rounded-lg bg-slate-800 text-slate-300 text-sm cursor-pointer"
              >
                Annulla
              </button>
              <button
                type="submit"
                disabled={saving}
                className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium cursor-pointer"
              >
                {saving ? 'Creazione...' : 'Crea Classe'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
