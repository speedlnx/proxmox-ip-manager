import React, { useEffect, useRef, useState } from 'react';
import { CheckCircle2, Download, Plus, Save, Trash2, Upload } from 'lucide-react';
import { api } from '../api';
import type { AuditLog, IntegrationSettings, ServiceType } from '../types';

interface SettingsTabProps {
  serviceTypes: ServiceType[];
  onRefresh: () => Promise<void>;
  onNotify: (type: 'success' | 'error', text: string) => void;
}

export const SettingsTab: React.FC<SettingsTabProps> = ({ serviceTypes, onRefresh, onNotify }) => {
  const [cfg, setCfg] = useState<IntegrationSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [newServiceName, setNewServiceName] = useState('');
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [backingUp, setBackingUp] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    api.getSettings().then(setCfg).catch(() => {});
    api.listAuditLogs().then(setLogs).catch(() => {});
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cfg) return;
    setSaving(true);
    try {
      const saved = await api.saveSettings(cfg);
      setCfg(saved);
      onNotify('success', 'Impostazioni integrazioni salvate.');
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore salvataggio impostazioni');
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async (target: 'proxmox' | 'fic' | 'mikrotik' | 'cloudflare') => {
    try {
      if (target === 'proxmox') await api.testProxmox();
      if (target === 'fic') await api.testFic();
      if (target === 'mikrotik') await api.testMikrotik();
      if (target === 'cloudflare') await api.testCloudflare();
      onNotify('success', `Connessione ${target.toUpperCase()} riuscita!`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : `Test ${target} fallito`);
    }
  };

  const handleDetectFicCompany = async () => {
    if (!cfg) return;
    try {
      const res = await api.detectFicCompanies(cfg.fic_access_token);
      if (res.companies.length === 0) {
        onNotify('error', 'Nessuna azienda associata a questo Access Token.');
        return;
      }
      const first = res.companies[0];
      setCfg({ ...cfg, fic_company_id: String(first.id) });
      const summary = res.companies.map((c) => `${c.id} (${c.name})`).join(', ');
      onNotify('success', `Company ID rilevato: ${summary}. Ricorda di salvare.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Rilevamento Company ID fallito');
    }
  };

  const handleAddServiceType = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newServiceName.trim()) return;
    try {
      await api.createServiceType(newServiceName.trim());
      setNewServiceName('');
      await onRefresh();
      onNotify('success', 'Tipologia servizio aggiunta.');
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore aggiunta tipologia');
    }
  };

  const handleDeleteServiceType = async (id: number) => {
    try {
      await api.deleteServiceType(id);
      await onRefresh();
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore eliminazione tipologia');
    }
  };

  const handleExportBackup = async () => {
    setBackingUp(true);
    try {
      const data = await api.exportBackup();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
      a.href = url;
      a.download = `proxmox-ip-manager-backup-${stamp}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      onNotify('success', 'Backup completo scaricato.');
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore creazione backup');
    } finally {
      setBackingUp(false);
    }
  };

  const handleRestoreFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (
      !window.confirm(
        'Il ripristino sostituirà tutti i dati attuali (VM/LXC, IP pubblici, subnet, clienti, impostazioni e log). Continuare?',
      )
    ) {
      return;
    }
    setRestoring(true);
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      const res = await api.restoreBackup(parsed);
      const [freshCfg, freshLogs] = await Promise.all([api.getSettings(), api.listAuditLogs()]);
      setCfg(freshCfg);
      setLogs(freshLogs);
      await onRefresh();
      onNotify(
        'success',
        `Backup ripristinato: ${res.restored.virtual_machines ?? 0} VM, ${res.restored.ip_subnets ?? 0} subnet, ${res.restored.clients ?? 0} clienti.`,
      );
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore ripristino backup');
    } finally {
      setRestoring(false);
    }
  };

  if (!cfg) {
    return <div className="text-slate-400 text-sm p-6">Caricamento impostazioni...</div>;
  }

  return (
    <div className="space-y-6">
      <form onSubmit={handleSave} className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Proxmox */}
        <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-white">Proxmox VE API</h3>
            <button
              type="button"
              onClick={() => handleTest('proxmox')}
              className="text-xs px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-indigo-300 cursor-pointer"
            >
              Testa
            </button>
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Host URL</label>
            <input
              type="text"
              value={cfg.proxmox_host}
              onChange={(e) => setCfg({ ...cfg, proxmox_host: e.target.value })}
              placeholder="https://pve.example.com:8006"
              className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-100"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">API Token ID</label>
            <input
              type="text"
              value={cfg.proxmox_token_id}
              onChange={(e) => setCfg({ ...cfg, proxmox_token_id: e.target.value })}
              placeholder="root@pam!manager"
              className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">API Token Secret</label>
            <input
              type="password"
              value={cfg.proxmox_token_secret}
              onChange={(e) => setCfg({ ...cfg, proxmox_token_secret: e.target.value })}
              className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
            />
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={cfg.proxmox_verify_ssl}
              onChange={(e) => setCfg({ ...cfg, proxmox_verify_ssl: e.target.checked })}
            />
            Verifica certificato SSL
          </label>
        </div>

        {/* Fatture in Cloud */}
        <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-white">Fatture in Cloud API v2</h3>
            <button
              type="button"
              onClick={() => handleTest('fic')}
              className="text-xs px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-indigo-300 cursor-pointer"
            >
              Testa
            </button>
          </div>
          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="block text-xs text-slate-400">Company ID (numerico, non P.IVA)</label>
              <button
                type="button"
                onClick={handleDetectFicCompany}
                className="text-xs text-indigo-400 hover:text-indigo-300 cursor-pointer"
              >
                Rileva ID da token
              </button>
            </div>
            <input
              type="text"
              value={cfg.fic_company_id}
              onChange={(e) => setCfg({ ...cfg, fic_company_id: e.target.value })}
              placeholder="19684"
              className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Access Token (Bearer)</label>
            <input
              type="password"
              value={cfg.fic_access_token}
              onChange={(e) => setCfg({ ...cfg, fic_access_token: e.target.value })}
              className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
            />
          </div>
        </div>

        {/* MikroTik */}
        <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-white">MikroTik RouterOS API</h3>
            <button
              type="button"
              onClick={() => handleTest('mikrotik')}
              className="text-xs px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-indigo-300 cursor-pointer"
            >
              Testa
            </button>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <div className="col-span-2">
              <label className="block text-xs text-slate-400 mb-1">Host / IP</label>
              <input
                type="text"
                value={cfg.mikrotik_host}
                onChange={(e) => setCfg({ ...cfg, mikrotik_host: e.target.value })}
                placeholder="192.168.88.1"
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Porta API</label>
              <input
                type="number"
                value={cfg.mikrotik_port}
                onChange={(e) => setCfg({ ...cfg, mikrotik_port: Number(e.target.value) })}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-xs text-slate-400 mb-1">Username</label>
              <input
                type="text"
                value={cfg.mikrotik_username}
                onChange={(e) => setCfg({ ...cfg, mikrotik_username: e.target.value })}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-100"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Password</label>
              <input
                type="password"
                value={cfg.mikrotik_password}
                onChange={(e) => setCfg({ ...cfg, mikrotik_password: e.target.value })}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-100"
              />
            </div>
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={cfg.mikrotik_use_ssl}
              onChange={(e) => {
                const useSsl = e.target.checked;
                let nextPort = cfg.mikrotik_port;
                if (useSsl && cfg.mikrotik_port === 8728) nextPort = 8729;
                if (!useSsl && cfg.mikrotik_port === 8729) nextPort = 8728;
                setCfg({ ...cfg, mikrotik_use_ssl: useSsl, mikrotik_port: nextPort });
              }}
            />
            Usa connessione SSL/TLS (porta 8729 o HTTPS)
          </label>
          {(cfg.mikrotik_use_ssl || cfg.mikrotik_use_rest) && (
            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={cfg.mikrotik_verify_ssl}
                onChange={(e) => setCfg({ ...cfg, mikrotik_verify_ssl: e.target.checked })}
              />
              Verifica certificato SSL (disattiva per certificati autofirmati)
            </label>
          )}
          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={cfg.mikrotik_use_rest}
              onChange={(e) => setCfg({ ...cfg, mikrotik_use_rest: e.target.checked })}
            />
            Usa RouterOS v7 REST API (invece di API binaria 8728/8729)
          </label>
          {cfg.mikrotik_use_rest && (
            <div>
              <label className="block text-xs text-slate-400 mb-1">REST Base URL (opzionale)</label>
              <input
                type="text"
                value={cfg.mikrotik_rest_url}
                onChange={(e) => setCfg({ ...cfg, mikrotik_rest_url: e.target.value })}
                placeholder="https://192.168.88.1/rest"
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
              />
            </div>
          )}
        </div>

        {/* Cloudflare */}
        <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-5 space-y-3 lg:col-span-3">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="font-semibold text-white">Cloudflare DNS API v4</h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Token API con permessi <span className="font-mono text-slate-300">Zone:Read</span> e{' '}
                <span className="font-mono text-slate-300">DNS:Edit</span> per verificare gli IP pubblici e aggiornare/ripristinare i record A.
              </p>
            </div>
            <button
              type="button"
              onClick={() => handleTest('cloudflare')}
              className="text-xs px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-indigo-300 cursor-pointer shrink-0"
            >
              Testa
            </button>
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">API Token (Bearer)</label>
            <input
              type="password"
              value={cfg.cloudflare_api_token || ''}
              onChange={(e) => setCfg({ ...cfg, cloudflare_api_token: e.target.value })}
              placeholder="Inserisci Cloudflare API Token..."
              className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm font-mono text-slate-100"
            />
          </div>
        </div>

        <div className="lg:col-span-3 flex justify-end">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium cursor-pointer"
          >
            <Save className="w-4 h-4" /> {saving ? 'Salvataggio...' : 'Salva Tutte le Impostazioni'}
          </button>
        </div>
      </form>

      {/* Tipologie di servizio */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-5 space-y-4">
          <h3 className="font-semibold text-white">Tipologie di Servizio</h3>
          <form onSubmit={handleAddServiceType} className="flex gap-2">
            <input
              type="text"
              value={newServiceName}
              onChange={(e) => setNewServiceName(e.target.value)}
              placeholder="Nuova tipologia (es. Centralino VoIP)..."
              className="flex-1 px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-100"
            />
            <button
              type="submit"
              className="inline-flex items-center gap-1 px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-sm cursor-pointer"
            >
              <Plus className="w-4 h-4" /> Aggiungi
            </button>
          </form>
          <div className="flex flex-wrap gap-2">
            {serviceTypes.map((st) => (
              <span
                key={st.id}
                className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200"
              >
                {st.name}
                <button
                  type="button"
                  onClick={() => handleDeleteServiceType(st.id)}
                  className="text-slate-500 hover:text-rose-400 cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </span>
            ))}
          </div>
        </div>

        {/* Audit Log */}
        <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-5 space-y-3">
          <h3 className="font-semibold text-white">Registro Operazioni Recenti</h3>
          <div className="max-h-60 overflow-y-auto space-y-2 text-xs">
            {logs.length === 0 ? (
              <p className="text-slate-500">Nessuna operazione registrata.</p>
            ) : (
              logs.map((log) => (
                <div key={log.id} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800/80">
                  <div className="flex items-center justify-between text-slate-400 mb-0.5">
                    <span className="font-mono font-semibold text-indigo-300 flex items-center gap-1">
                      <CheckCircle2 className="w-3 h-3" /> {log.action}
                    </span>
                    <span>{new Date(log.created_at).toLocaleString('it-IT')}</span>
                  </div>
                  <div className="text-slate-200">{log.details}</div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Backup & Ripristino */}
      <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h3 className="font-semibold text-white">Backup & Ripristino Completo</h3>
          <p className="text-xs text-slate-400 mt-1">
            Esporta o ripristina in formato JSON tutti i dati dell&apos;applicazione (VM/LXC, IP pubblici, subnet, clienti, tipologie servizio, impostazioni e registro operazioni).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={handleExportBackup}
            disabled={backingUp}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 text-sm font-medium cursor-pointer disabled:opacity-50"
          >
            <Download className="w-4 h-4 text-indigo-400" />
            {backingUp ? 'Esportazione...' : 'Scarica Backup (.json)'}
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept="application/json,.json"
            onChange={handleRestoreFile}
            className="hidden"
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={restoring}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-amber-600/20 hover:bg-amber-600/30 border border-amber-500/40 text-amber-300 text-sm font-medium cursor-pointer disabled:opacity-50"
          >
            <Upload className="w-4 h-4" />
            {restoring ? 'Ripristino...' : 'Ripristina da Backup'}
          </button>
        </div>
      </div>
    </div>
  );
};
