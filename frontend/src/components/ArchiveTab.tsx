import React from 'react';
import { Archive } from 'lucide-react';
import type { VirtualMachine } from '../types';

interface ArchiveTabProps {
  archivedVms: VirtualMachine[];
}

export const ArchiveTab: React.FC<ArchiveTabProps> = ({ archivedVms }) => {
  return (
    <div className="bg-slate-900/80 border border-slate-800 rounded-xl overflow-hidden">
      <div className="p-4 border-b border-slate-800 flex items-center justify-between">
        <div className="flex items-center gap-2 text-sm text-slate-300">
          <Archive className="w-4 h-4 text-amber-400" />
          <span>
            Storico macchine cancellate o archiviate ({archivedVms.length}). I relativi IP pubblici sono stati
            automaticamente liberati.
          </span>
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-950/80 text-slate-400 uppercase text-xs border-b border-slate-800">
            <tr>
              <th className="px-4 py-3">Macchina</th>
              <th className="px-4 py-3">Gestione / Cliente</th>
              <th className="px-4 py-3">Servizio</th>
              <th className="px-4 py-3">IP Privato</th>
              <th className="px-4 py-3">Ultimo IP Pubblico</th>
              <th className="px-4 py-3">Motivo & Data Archiviazione</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {archivedVms.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-4 py-12 text-center text-slate-400">
                  Nessuna macchina archiviata.
                </td>
              </tr>
            ) : (
              archivedVms.map((vm) => (
                <tr key={vm.id} className="hover:bg-slate-800/30">
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-200">
                      {vm.name}{' '}
                      <span className="text-[11px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 uppercase">
                        {vm.vm_type === 'qemu' ? 'VM' : 'LXC'}
                      </span>
                    </div>
                    <div className="text-xs text-slate-500">
                      VMID {vm.proxmox_vmid} • Nodo {vm.node}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-300">
                    {vm.ownership_type === 'client' ? vm.client_name || 'Cliente' : 'Gestione diretta'}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-300">{vm.service_type || '-'}</td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-300">{vm.private_ip || '-'}</td>
                  <td className="px-4 py-3 font-mono text-xs text-amber-300">
                    {vm.archived_public_ip || <span className="text-slate-600">-</span>}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-400">
                    <div>{vm.archive_reason || 'Archiviata'}</div>
                    {vm.archived_at && (
                      <div className="text-slate-500">{new Date(vm.archived_at).toLocaleString('it-IT')}</div>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
