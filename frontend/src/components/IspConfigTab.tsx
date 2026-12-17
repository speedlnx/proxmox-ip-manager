import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Database,
  Globe,
  HardDrive,
  KeyRound,
  Mail,
  RefreshCw,
  Search,
  Server,
  Settings2,
  Terminal,
  UserCheck,
  Users,
  Wifi,
  X,
} from 'lucide-react';
import { api } from '../api';
import type {
  Client,
  IspConfigClientSummary,
  IspConfigServerDetail,
  IspConfigServerSummary,
} from '../types';

interface IspConfigTabProps {
  clients: Client[];
  onRefresh: () => Promise<void>;
  onNotify: (type: 'success' | 'error', text: string) => void;
}

const formatMb = (mb: number | null | undefined) => {
  if (mb === null || mb === undefined) return '—';
  if (mb >= 1024) return `${(mb / 1024).toFixed(2)} GB`;
  return `${mb.toFixed(1)} MB`;
};

const formatDateTime = (val: string | null) => {
  if (!val) return '—';
  const d = new Date(val);
  return Number.isNaN(d.getTime()) ? val : d.toLocaleString('it-IT');
};

const QuotaBar: React.FC<{ label: string; usedMb: number; quotaMb: number }> = ({ label, usedMb, quotaMb }) => {
  const pct = quotaMb > 0 ? Math.min(100, Math.round((usedMb / quotaMb) * 100)) : 0;
  return (
    <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 space-y-1.5">
      <div className="flex items-center justify-between text-xs">
        <span className="text-slate-400">{label}</span>
        <span className="text-slate-200 font-medium">
          {formatMb(usedMb)} {quotaMb > 0 ? `/ ${formatMb(quotaMb)}` : '(quota illimitata)'}
        </span>
      </div>
      {quotaMb > 0 && (
        <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
          <div
            className={`h-full rounded-full ${
              pct > 90 ? 'bg-rose-500' : pct > 75 ? 'bg-amber-500' : 'bg-indigo-500'
            }`}
            style={{ width: `${pct}%` }}
          />
        </div>
      )}
    </div>
  );
};

export const IspConfigTab: React.FC<IspConfigTabProps> = ({ clients, onRefresh, onNotify }) => {
  const [viewMode, setViewMode] = useState<'servers' | 'clients'>('servers');
  const [servers, setServers] = useState<IspConfigServerSummary[]>([]);
  const [clientSummaries, setClientSummaries] = useState<IspConfigClientSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncingAll, setSyncingAll] = useState(false);
  const [busyVmId, setBusyVmId] = useState<number | null>(null);

  // Client summary filters
  const [clientSearch, setClientSearch] = useState('');
  const [onlyActiveSummary, setOnlyActiveSummary] = useState(true);
  const [expandedClients, setExpandedClients] = useState<Record<string, boolean>>({});

  // Config modal
  const [configVm, setConfigVm] = useState<IspConfigServerSummary | null>(null);
  const [apiUrl, setApiUrl] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [verifySsl, setVerifySsl] = useState(false);
  const [ispServerId, setIspServerId] = useState('');
  const [notes, setNotes] = useState('');
  const [savingConfig, setSavingConfig] = useState(false);

  // Server detail view
  const [selectedVmId, setSelectedVmId] = useState<number | null>(null);
  const [detail, setDetail] = useState<IspConfigServerDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [detailTab, setDetailTab] = useState<'panel' | 'sites' | 'access' | 'databases' | 'mail'>('sites');
  const [detailSearch, setDetailSearch] = useState('');
  const [detailOnlyActive, setDetailOnlyActive] = useState(true);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [srvs, cs] = await Promise.all([
        api.listIspConfigServers(),
        api.getIspConfigClientSummary({ only_active: onlyActiveSummary }),
      ]);
      setServers(srvs);
      setClientSummaries(cs);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore caricamento server ISPConfig');
    } finally {
      setLoading(false);
    }
  }, [onlyActiveSummary, onNotify]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const loadDetail = useCallback(
    async (vmId: number) => {
      setLoadingDetail(true);
      try {
        const d = await api.getIspConfigServerDetail(vmId);
        setDetail(d);
      } catch (err) {
        onNotify('error', err instanceof Error ? err.message : 'Errore caricamento dettaglio server');
      } finally {
        setLoadingDetail(false);
      }
    },
    [onNotify],
  );

  const openDetail = async (vmId: number) => {
    setSelectedVmId(vmId);
    setDetailSearch('');
    await loadDetail(vmId);
  };

  const openConfigModal = (srv: IspConfigServerSummary) => {
    setConfigVm(srv);
    const defaultHost = srv.public_ip_address || srv.private_ip || '';
    setApiUrl(srv.api_url || (defaultHost ? `https://${defaultHost}:8080/remote/json.php` : ''));
    setUsername(srv.username || '');
    setPassword('');
    setVerifySsl(srv.verify_ssl);
    setIspServerId(srv.ispconfig_server_id !== null && srv.ispconfig_server_id !== undefined ? String(srv.ispconfig_server_id) : '');
    setNotes(srv.notes || '');
  };

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!configVm) return;
    setSavingConfig(true);
    try {
      await api.configureIspConfigServer(configVm.vm_id, {
        api_url: apiUrl.trim(),
        username: username.trim(),
        password: password || undefined,
        verify_ssl: verifySsl,
        ispconfig_server_id: ispServerId.trim() ? Number(ispServerId.trim()) : null,
        notes: notes.trim() || null,
      });
      setConfigVm(null);
      await loadData();
      if (selectedVmId === configVm.vm_id) {
        await loadDetail(configVm.vm_id);
      }
      onNotify('success', `Configurazione API ISPConfig salvata per ${configVm.vm_name}.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore salvataggio configurazione ISPConfig');
    } finally {
      setSavingConfig(false);
    }
  };

  const handleTest = async (srv: IspConfigServerSummary) => {
    setBusyVmId(srv.vm_id);
    try {
      const res = await api.testIspConfigServer(srv.vm_id);
      const list = Array.isArray(res.info?.servers) ? res.info.servers : [];
      await loadData();
      onNotify(
        'success',
        `Connessione ISPConfig OK su ${srv.vm_name}${list.length ? ` (${list.length} nodi rilevati)` : ''}.`,
      );
    } catch (err) {
      await loadData();
      onNotify('error', err instanceof Error ? err.message : 'Test connessione ISPConfig fallito');
    } finally {
      setBusyVmId(null);
    }
  };

  const handleSyncOne = async (srv: IspConfigServerSummary) => {
    setBusyVmId(srv.vm_id);
    try {
      const res = await api.syncIspConfigServer(srv.vm_id);
      await loadData();
      await onRefresh();
      if (selectedVmId === srv.vm_id) {
        await loadDetail(srv.vm_id);
      }
      const warnMsg = res.warnings.length ? ` (Avvisi: ${res.warnings.length})` : '';
      onNotify(
        'success',
        `Sync ${res.vm_name}: ${res.panel_users} utenti, ${res.web_domains} siti, ${res.databases} DB, ${res.mailboxes} caselle, ${res.mail_forwards} alias/forward.${warnMsg}`,
      );
    } catch (err) {
      await loadData();
      onNotify('error', err instanceof Error ? err.message : 'Errore sincronizzazione ISPConfig');
    } finally {
      setBusyVmId(null);
    }
  };

  const handleSyncAll = async () => {
    setSyncingAll(true);
    try {
      const results = await api.syncAllIspConfigServers();
      await loadData();
      await onRefresh();
      if (selectedVmId) {
        await loadDetail(selectedVmId);
      }
      onNotify('success', `Sincronizzazione completata su ${results.length} server ISPConfig configurati.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore sync globale ISPConfig');
    } finally {
      setSyncingAll(false);
    }
  };

  const handleMapPanelUser = async (id: number, clientId: number | null) => {
    try {
      await api.assignIspPanelUserClient(id, clientId);
      await loadData();
      if (selectedVmId) await loadDetail(selectedVmId);
      onNotify('success', 'Associazione utente pannello aggiornata.');
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore associazione cliente');
    }
  };

  const handleMapWebDomain = async (id: number, clientId: number | null) => {
    try {
      await api.assignIspWebDomainClient(id, clientId);
      await loadData();
      if (selectedVmId) await loadDetail(selectedVmId);
      onNotify('success', 'Associazione dominio web aggiornata.');
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore associazione dominio');
    }
  };

  const handleMapDatabase = async (id: number, clientId: number | null) => {
    try {
      await api.assignIspDatabaseClient(id, clientId);
      await loadData();
      if (selectedVmId) await loadDetail(selectedVmId);
      onNotify('success', 'Associazione database aggiornata.');
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore associazione database');
    }
  };

  const handleMapMailDomain = async (id: number, clientId: number | null) => {
    try {
      await api.assignIspMailDomainClient(id, clientId);
      await loadData();
      if (selectedVmId) await loadDetail(selectedVmId);
      onNotify('success', 'Associazione dominio email aggiornata.');
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore associazione dominio email');
    }
  };

  const filteredSummaries = useMemo(() => {
    const q = clientSearch.trim().toLowerCase();
    if (!q) return clientSummaries;
    return clientSummaries.filter((c) => {
      if (c.client_name.toLowerCase().includes(q)) return true;
      return c.servers.some(
        (s) =>
          s.vm_name.toLowerCase().includes(q) ||
          s.web_domains.some((d) => d.toLowerCase().includes(q)) ||
          s.mail_domains.some((d) => d.toLowerCase().includes(q)),
      );
    });
  }, [clientSummaries, clientSearch]);

  const filterRow = (active: boolean, ...texts: Array<string | null | undefined>) => {
    if (detailOnlyActive && !active) return false;
    const q = detailSearch.trim().toLowerCase();
    if (!q) return true;
    return texts.some((t) => (t || '').toLowerCase().includes(q));
  };

  const renderClientSelect = (
    value: number | null,
    onChange: (cid: number | null) => void,
    inheritedLabel?: string | null,
    isDirect?: boolean,
  ) => (
    <div className="space-y-0.5">
      <select
        value={value ?? ''}
        onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
        className="px-2 py-1 bg-slate-950 border border-slate-700 rounded text-xs text-slate-100 max-w-[200px]"
      >
        <option value="">{inheritedLabel ? `Ereditato (${inheritedLabel})` : '— Non associato —'}</option>
        {clients.map((c) => (
          <option key={c.id} value={c.id}>
            {c.name}
          </option>
        ))}
      </select>
      {isDirect !== undefined && (
        <div className="text-[10px] text-slate-500">
          {isDirect ? 'Override diretto' : inheritedLabel ? `Da utente: ${inheritedLabel}` : 'Nessuno'}
        </div>
      )}
    </div>
  );

  const totals = useMemo(
    () => ({
      servers: servers.length,
      sites: servers.reduce((a, s) => a + s.web_domains_active, 0),
      dbs: servers.reduce((a, s) => a + s.databases_active, 0),
      mailboxes: servers.reduce((a, s) => a + s.mailboxes_active, 0),
      forwards: servers.reduce((a, s) => a + s.mail_forwards_active, 0),
    }),
    [servers],
  );

  return (
    <div className="space-y-4">
      {/* Top stats */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Server ISPConfig</div>
          <div className="text-2xl font-bold text-white mt-1">{totals.servers}</div>
          <div className="text-xs text-slate-500 mt-1">VM/LXC con servizio ISPConfig</div>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Siti Web Attivi</div>
          <div className="text-2xl font-bold text-indigo-400 mt-1">{totals.sites}</div>
          <div className="text-xs text-slate-500 mt-1">Domini web configurati</div>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Database Attivi</div>
          <div className="text-2xl font-bold text-emerald-400 mt-1">{totals.dbs}</div>
          <div className="text-xs text-slate-500 mt-1">MySQL / MariaDB</div>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Caselle Email Attive</div>
          <div className="text-2xl font-bold text-sky-400 mt-1">{totals.mailboxes}</div>
          <div className="text-xs text-slate-500 mt-1">Account posta</div>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Alias & Forward Attivi</div>
          <div className="text-2xl font-bold text-amber-400 mt-1">{totals.forwards}</div>
          <div className="text-xs text-slate-500 mt-1">Reindirizzamenti email</div>
        </div>
      </div>

      {/* Mode Switcher */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            onClick={() => setViewMode('servers')}
            className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-sm font-medium cursor-pointer transition ${
              viewMode === 'servers'
                ? 'bg-indigo-600 text-white'
                : 'bg-slate-950 text-slate-300 border border-slate-800 hover:bg-slate-800'
            }`}
          >
            <Server className="w-4 h-4" />
            Server ISPConfig ({servers.length})
          </button>
          <button
            onClick={() => setViewMode('clients')}
            className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-sm font-medium cursor-pointer transition ${
              viewMode === 'clients'
                ? 'bg-indigo-600 text-white'
                : 'bg-slate-950 text-slate-300 border border-slate-800 hover:bg-slate-800'
            }`}
          >
            <Users className="w-4 h-4" />
            Riepilogo per Cliente ({clientSummaries.length})
          </button>
        </div>

        <button
          onClick={handleSyncAll}
          disabled={syncingAll || servers.every((s) => !s.configured)}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-50 text-sm font-medium text-white cursor-pointer"
        >
          <RefreshCw className={`w-4 h-4 ${syncingAll ? 'animate-spin' : ''}`} />
          {syncingAll ? 'Sincronizzazione...' : 'Sincronizza Tutti'}
        </button>
      </div>

      {loading ? (
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-8 text-center text-sm text-slate-400">
          Caricamento dati ISPConfig...
        </div>
      ) : viewMode === 'servers' ? (
        <>
          {servers.length === 0 ? (
            <div className="bg-slate-900 border border-slate-800 rounded-xl p-8 text-center text-sm text-slate-400">
              Nessuna VM o LXC ha tipologia di servizio <span className="text-white font-semibold">ISPConfig</span>.
              Assegna la tipologia <span className="text-indigo-300">ISPConfig</span> a uno o più server nella scheda{' '}
              <span className="text-white">VM & LXC</span> per gestirli qui.
            </div>
          ) : (
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
              {servers.map((srv) => {
                const isBusy = busyVmId === srv.vm_id;
                const isSelected = selectedVmId === srv.vm_id;
                return (
                  <div
                    key={srv.vm_id}
                    className={`bg-slate-900 border rounded-xl p-5 space-y-4 transition ${
                      isSelected ? 'border-indigo-500' : 'border-slate-800'
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <div className="flex items-center gap-2">
                          <h3 className="text-base font-bold text-white">{srv.vm_name}</h3>
                          <span className="text-[11px] px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                            {srv.vm_type.toUpperCase()} #{srv.proxmox_vmid}
                          </span>
                          {srv.last_sync_status === 'ok' ? (
                            <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                              <CheckCircle2 className="w-3 h-3" /> Sync OK
                            </span>
                          ) : srv.last_sync_status === 'error' ? (
                            <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full bg-rose-500/15 text-rose-300 border border-rose-500/30">
                              <AlertCircle className="w-3 h-3" /> Errore
                            </span>
                          ) : (
                            <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-800 text-slate-400">
                              {srv.configured ? 'Mai sincronizzato' : 'API non configurata'}
                            </span>
                          )}
                        </div>
                        <div className="text-xs text-slate-400 mt-1 font-mono">
                          IP: {srv.public_ip_address || srv.private_ip || '—'} · Nodo: {srv.node}
                          {srv.api_url ? ` · ${srv.api_url}` : ''}
                        </div>
                        {srv.last_error && (
                          <div className="text-xs text-rose-400 mt-1">{srv.last_error}</div>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          onClick={() => openConfigModal(srv)}
                          title="Configura API ISPConfig"
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 cursor-pointer"
                        >
                          <Settings2 className="w-3.5 h-3.5" /> API
                        </button>
                        {srv.configured && (
                          <>
                            <button
                              onClick={() => handleTest(srv)}
                              disabled={isBusy}
                              title="Test connessione"
                              className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 disabled:opacity-50 cursor-pointer"
                            >
                              <Wifi className="w-3.5 h-3.5" />
                            </button>
                            <button
                              onClick={() => handleSyncOne(srv)}
                              disabled={isBusy}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white disabled:opacity-50 cursor-pointer"
                            >
                              <RefreshCw className={`w-3.5 h-3.5 ${isBusy ? 'animate-spin' : ''}`} />
                              Sync
                            </button>
                          </>
                        )}
                        <button
                          onClick={() => openDetail(srv.vm_id)}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-indigo-300 cursor-pointer"
                        >
                          Dettagli
                        </button>
                      </div>
                    </div>

                    <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 text-center text-xs">
                      <div className="p-2 rounded-lg bg-slate-950 border border-slate-800">
                        <div className="text-slate-400">Utenti</div>
                        <div className="font-bold text-white">
                          {srv.panel_users_active}
                          <span className="text-slate-500 font-normal">/{srv.panel_users_total}</span>
                        </div>
                      </div>
                      <div className="p-2 rounded-lg bg-slate-950 border border-slate-800">
                        <div className="text-slate-400">Siti</div>
                        <div className="font-bold text-indigo-300">
                          {srv.web_domains_active}
                          <span className="text-slate-500 font-normal">/{srv.web_domains_total}</span>
                        </div>
                      </div>
                      <div className="p-2 rounded-lg bg-slate-950 border border-slate-800">
                        <div className="text-slate-400">FTP/SSH</div>
                        <div className="font-bold text-slate-200">
                          {srv.ftp_users_active}/{srv.shell_users_active}
                        </div>
                      </div>
                      <div className="p-2 rounded-lg bg-slate-950 border border-slate-800">
                        <div className="text-slate-400">DB / Ut.</div>
                        <div className="font-bold text-emerald-300">
                          {srv.databases_active}/{srv.db_users_total}
                        </div>
                      </div>
                      <div className="p-2 rounded-lg bg-slate-950 border border-slate-800">
                        <div className="text-slate-400">Dom./Mail</div>
                        <div className="font-bold text-sky-300">
                          {srv.mail_domains_active}/{srv.mailboxes_active}
                        </div>
                      </div>
                      <div className="p-2 rounded-lg bg-slate-950 border border-slate-800">
                        <div className="text-slate-400">Alias/Fwd</div>
                        <div className="font-bold text-amber-300">{srv.mail_forwards_active}</div>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                      <QuotaBar label="Spazio Web" usedMb={srv.total_web_used_mb} quotaMb={srv.total_web_quota_mb} />
                      <QuotaBar label="Spazio DB" usedMb={srv.total_db_used_mb} quotaMb={srv.total_db_quota_mb} />
                      <QuotaBar label="Spazio Email" usedMb={srv.total_mail_used_mb} quotaMb={srv.total_mail_quota_mb} />
                    </div>

                    <div className="text-[11px] text-slate-500 flex justify-between">
                      <span>Ultimo sync: {formatDateTime(srv.last_sync_at)}</span>
                      {srv.disk_partitions.length > 0 && (
                        <span>
                          Disco {srv.disk_partitions[0].mountpoint}: {formatMb(srv.disk_partitions[0].used_mb)} /{' '}
                          {formatMb(srv.disk_partitions[0].total_mb)} ({srv.disk_partitions[0].used_percent}%)
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Server Detail Drawer/Panel */}
          {selectedVmId !== null && (
            <div className="bg-slate-900 border border-indigo-500/40 rounded-2xl p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
                <div>
                  <h3 className="text-lg font-bold text-white">
                    Dettaglio ISPConfig: {detail?.server.vm_name || '...'}
                  </h3>
                  <p className="text-xs text-slate-400">
                    Associa gli utenti del pannello ai tuoi clienti (eredita su tutte le risorse) oppure fai override su
                    singoli siti, database o domini email.
                  </p>
                </div>
                <button
                  onClick={() => {
                    setSelectedVmId(null);
                    setDetail(null);
                  }}
                  className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              {loadingDetail || !detail ? (
                <div className="text-sm text-slate-400 py-4">Caricamento configurazione server...</div>
              ) : (
                <>
                  {detail.server.disk_partitions.length > 0 && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
                      {detail.server.disk_partitions.map((p, i) => (
                        <div key={i} className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-xs space-y-1">
                          <div className="flex items-center justify-between">
                            <span className="inline-flex items-center gap-1 text-slate-300 font-semibold">
                              <HardDrive className="w-3.5 h-3.5 text-indigo-400" /> {p.mountpoint}
                            </span>
                            <span className="text-slate-400">{p.used_percent}%</span>
                          </div>
                          <div className="text-slate-400 font-mono text-[11px] truncate">{p.filesystem}</div>
                          <div className="text-slate-200">
                            {formatMb(p.used_mb)} / {formatMb(p.total_mb)}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {/* Subtabs + filter */}
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-2">
                    <div className="flex flex-wrap gap-1.5">
                      {(
                        [
                          { key: 'sites', label: `Siti Web (${detail.web_domains.length})`, icon: Globe },
                          { key: 'panel', label: `Utenti Pannello (${detail.panel_users.length})`, icon: UserCheck },
                          {
                            key: 'access',
                            label: `FTP / SSH / MySQL (${detail.ftp_users.length + detail.shell_users.length + detail.db_users.length})`,
                            icon: Terminal,
                          },
                          { key: 'databases', label: `Database (${detail.databases.length})`, icon: Database },
                          {
                            key: 'mail',
                            label: `Email (${detail.mail_domains.length} dom · ${detail.mailboxes.length} cas · ${detail.mail_forwards.length} fwd)`,
                            icon: Mail,
                          },
                        ] as const
                      ).map((t) => {
                        const Icon = t.icon;
                        const active = detailTab === t.key;
                        return (
                          <button
                            key={t.key}
                            onClick={() => setDetailTab(t.key)}
                            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer ${
                              active ? 'bg-indigo-600 text-white' : 'bg-slate-950 text-slate-300 hover:bg-slate-800'
                            }`}
                          >
                            <Icon className="w-3.5 h-3.5" />
                            {t.label}
                          </button>
                        );
                      })}
                    </div>

                    <div className="flex items-center gap-2">
                      <div className="relative">
                        <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                        <input
                          value={detailSearch}
                          onChange={(e) => setDetailSearch(e.target.value)}
                          placeholder="Filtra..."
                          className="pl-8 pr-2.5 py-1.5 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
                        />
                      </div>
                      <label className="inline-flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={detailOnlyActive}
                          onChange={(e) => setDetailOnlyActive(e.target.checked)}
                        />
                        Solo attivi
                      </label>
                    </div>
                  </div>

                  {/* Tab content */}
                  <div className="overflow-x-auto">
                    {detailTab === 'panel' && (
                      <table className="w-full text-xs text-left">
                        <thead className="bg-slate-950 text-slate-400 uppercase">
                          <tr>
                            <th className="px-3 py-2">Username</th>
                            <th className="px-3 py-2">Azienda / Contatto</th>
                            <th className="px-3 py-2">Email</th>
                            <th className="px-3 py-2">Stato</th>
                            <th className="px-3 py-2">Cliente Associato</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800">
                          {detail.panel_users
                            .filter((u) => filterRow(u.active, u.username, u.company_name, u.contact_name, u.email))
                            .map((u) => (
                              <tr key={u.id}>
                                <td className="px-3 py-2 font-mono text-white">{u.username}</td>
                                <td className="px-3 py-2 text-slate-300">
                                  {[u.company_name, u.contact_name].filter(Boolean).join(' · ') || '—'}
                                </td>
                                <td className="px-3 py-2 text-slate-400">{u.email || '—'}</td>
                                <td className="px-3 py-2">
                                  <span className={u.active ? 'text-emerald-400' : 'text-rose-400'}>
                                    {u.active ? 'Attivo' : 'Disattivo'}
                                  </span>
                                </td>
                                <td className="px-3 py-2">
                                  {renderClientSelect(u.mapped_client_id, (cid) => handleMapPanelUser(u.id, cid))}
                                </td>
                              </tr>
                            ))}
                        </tbody>
                      </table>
                    )}

                    {detailTab === 'sites' && (
                      <table className="w-full text-xs text-left">
                        <thead className="bg-slate-950 text-slate-400 uppercase">
                          <tr>
                            <th className="px-3 py-2">Dominio</th>
                            <th className="px-3 py-2">Tipo / PHP / SSL</th>
                            <th className="px-3 py-2">Spazio Usato / Quota</th>
                            <th className="px-3 py-2">Stato</th>
                            <th className="px-3 py-2">Cliente Associato</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800">
                          {detail.web_domains
                            .filter((w) => filterRow(w.active, w.domain, w.effective_client_name, w.php_mode))
                            .map((w) => (
                              <tr key={w.id}>
                                <td className="px-3 py-2 font-semibold text-white">{w.domain}</td>
                                <td className="px-3 py-2 text-slate-300">
                                  {w.domain_type} · PHP {w.php_mode || '—'} ·{' '}
                                  {w.letsencrypt_enabled ? "Let's Encrypt" : w.ssl_enabled ? 'SSL' : 'No SSL'}
                                </td>
                                <td className="px-3 py-2 text-slate-300">
                                  {formatMb(w.used_mb)} / {formatMb(w.hd_quota_mb)}
                                </td>
                                <td className="px-3 py-2">
                                  <span className={w.active ? 'text-emerald-400' : 'text-rose-400'}>
                                    {w.active ? 'Attivo' : 'Disattivo'}
                                  </span>
                                </td>
                                <td className="px-3 py-2">
                                  {renderClientSelect(
                                    w.mapped_client_id,
                                    (cid) => handleMapWebDomain(w.id, cid),
                                    w.is_direct_mapping ? null : w.effective_client_name,
                                    w.is_direct_mapping,
                                  )}
                                </td>
                              </tr>
                            ))}
                        </tbody>
                      </table>
                    )}

                    {detailTab === 'access' && (
                      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                        <div className="bg-slate-950 border border-slate-800 rounded-xl p-3 space-y-2">
                          <div className="text-xs font-semibold text-indigo-300">
                            Utenti FTP ({detail.ftp_users.length})
                          </div>
                          <div className="space-y-1.5 max-h-80 overflow-y-auto">
                            {detail.ftp_users
                              .filter((f) => filterRow(f.active, f.username, f.parent_domain_name, f.effective_client_name))
                              .map((f) => (
                                <div key={f.id} className="p-2 rounded bg-slate-900 border border-slate-800 text-xs">
                                  <div className="flex justify-between">
                                    <span className="font-mono text-white">{f.username}</span>
                                    <span className={f.active ? 'text-emerald-400' : 'text-rose-400'}>
                                      {f.active ? 'attivo' : 'off'}
                                    </span>
                                  </div>
                                  <div className="text-slate-400">
                                    {f.parent_domain_name || '—'} · {f.effective_client_name || 'Non associato'}
                                  </div>
                                </div>
                              ))}
                          </div>
                        </div>

                        <div className="bg-slate-950 border border-slate-800 rounded-xl p-3 space-y-2">
                          <div className="text-xs font-semibold text-emerald-300">
                            Utenti SSH / Shell ({detail.shell_users.length})
                          </div>
                          <div className="space-y-1.5 max-h-80 overflow-y-auto">
                            {detail.shell_users
                              .filter((s) => filterRow(s.active, s.username, s.parent_domain_name, s.effective_client_name))
                              .map((s) => (
                                <div key={s.id} className="p-2 rounded bg-slate-900 border border-slate-800 text-xs">
                                  <div className="flex justify-between">
                                    <span className="font-mono text-white">{s.username}</span>
                                    <span className={s.active ? 'text-emerald-400' : 'text-rose-400'}>
                                      {s.active ? 'attivo' : 'off'}
                                    </span>
                                  </div>
                                  <div className="text-slate-400">
                                    {s.parent_domain_name || '—'} ({s.chroot || 'no-chroot'}) ·{' '}
                                    {s.effective_client_name || 'Non associato'}
                                  </div>
                                </div>
                              ))}
                          </div>
                        </div>

                        <div className="bg-slate-950 border border-slate-800 rounded-xl p-3 space-y-2">
                          <div className="text-xs font-semibold text-sky-300 flex items-center gap-1">
                            <KeyRound className="w-3.5 h-3.5" /> Utenti MySQL ({detail.db_users.length})
                          </div>
                          <div className="space-y-1.5 max-h-80 overflow-y-auto">
                            {detail.db_users
                              .filter((u) => filterRow(true, u.username, u.effective_client_name))
                              .map((u) => (
                                <div key={u.id} className="p-2 rounded bg-slate-900 border border-slate-800 text-xs">
                                  <div className="font-mono text-white">{u.username}</div>
                                  <div className="text-slate-400">{u.effective_client_name || 'Non associato'}</div>
                                </div>
                              ))}
                          </div>
                        </div>
                      </div>
                    )}

                    {detailTab === 'databases' && (
                      <table className="w-full text-xs text-left">
                        <thead className="bg-slate-950 text-slate-400 uppercase">
                          <tr>
                            <th className="px-3 py-2">Database</th>
                            <th className="px-3 py-2">Utente DB</th>
                            <th className="px-3 py-2">Sito Collegato</th>
                            <th className="px-3 py-2">Spazio Usato / Quota</th>
                            <th className="px-3 py-2">Stato</th>
                            <th className="px-3 py-2">Cliente Associato</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800">
                          {detail.databases
                            .filter((d) =>
                              filterRow(
                                d.active,
                                d.database_name,
                                d.database_user,
                                d.parent_domain_name,
                                d.effective_client_name,
                              ),
                            )
                            .map((d) => (
                              <tr key={d.id}>
                                <td className="px-3 py-2 font-mono text-white">{d.database_name}</td>
                                <td className="px-3 py-2 font-mono text-slate-300">{d.database_user || '—'}</td>
                                <td className="px-3 py-2 text-slate-400">{d.parent_domain_name || '—'}</td>
                                <td className="px-3 py-2 text-slate-300">
                                  {formatMb(d.used_mb)} / {formatMb(d.quota_mb)}
                                </td>
                                <td className="px-3 py-2">
                                  <span className={d.active ? 'text-emerald-400' : 'text-rose-400'}>
                                    {d.active ? 'Attivo' : 'Disattivo'}
                                  </span>
                                </td>
                                <td className="px-3 py-2">
                                  {renderClientSelect(
                                    d.mapped_client_id,
                                    (cid) => handleMapDatabase(d.id, cid),
                                    d.is_direct_mapping ? null : d.effective_client_name,
                                    d.is_direct_mapping,
                                  )}
                                </td>
                              </tr>
                            ))}
                        </tbody>
                      </table>
                    )}

                    {detailTab === 'mail' && (
                      <div className="space-y-4">
                        <div>
                          <div className="text-xs font-semibold uppercase text-slate-400 mb-2">
                            Domini Email ({detail.mail_domains.length})
                          </div>
                          <table className="w-full text-xs text-left">
                            <thead className="bg-slate-950 text-slate-400 uppercase">
                              <tr>
                                <th className="px-3 py-2">Dominio Email</th>
                                <th className="px-3 py-2">Stato</th>
                                <th className="px-3 py-2">Cliente Associato</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-800">
                              {detail.mail_domains
                                .filter((md) => filterRow(md.active, md.domain, md.effective_client_name))
                                .map((md) => (
                                  <tr key={md.id}>
                                    <td className="px-3 py-2 font-semibold text-white">{md.domain}</td>
                                    <td className="px-3 py-2">
                                      <span className={md.active ? 'text-emerald-400' : 'text-rose-400'}>
                                        {md.active ? 'Attivo' : 'Disattivo'}
                                      </span>
                                    </td>
                                    <td className="px-3 py-2">
                                      {renderClientSelect(
                                        md.mapped_client_id,
                                        (cid) => handleMapMailDomain(md.id, cid),
                                        md.is_direct_mapping ? null : md.effective_client_name,
                                        md.is_direct_mapping,
                                      )}
                                    </td>
                                  </tr>
                                ))}
                            </tbody>
                          </table>
                        </div>

                        <div>
                          <div className="text-xs font-semibold uppercase text-slate-400 mb-2">
                            Caselle Email ({detail.mailboxes.length})
                          </div>
                          <table className="w-full text-xs text-left">
                            <thead className="bg-slate-950 text-slate-400 uppercase">
                              <tr>
                                <th className="px-3 py-2">Email</th>
                                <th className="px-3 py-2">Nome</th>
                                <th className="px-3 py-2">Spazio Usato / Quota</th>
                                <th className="px-3 py-2">Stato</th>
                                <th className="px-3 py-2">Cliente</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-800">
                              {detail.mailboxes
                                .filter((m) => filterRow(m.active, m.email, m.name, m.effective_client_name))
                                .map((m) => (
                                  <tr key={m.id}>
                                    <td className="px-3 py-2 font-mono text-white">{m.email}</td>
                                    <td className="px-3 py-2 text-slate-300">{m.name || '—'}</td>
                                    <td className="px-3 py-2 text-slate-300">
                                      {formatMb(m.used_mb)} / {formatMb(m.quota_mb)}
                                    </td>
                                    <td className="px-3 py-2">
                                      <span className={m.active ? 'text-emerald-400' : 'text-rose-400'}>
                                        {m.active ? 'Attiva' : 'Disattiva'}
                                      </span>
                                    </td>
                                    <td className="px-3 py-2 text-slate-300">{m.effective_client_name || '—'}</td>
                                  </tr>
                                ))}
                            </tbody>
                          </table>
                        </div>

                        <div>
                          <div className="text-xs font-semibold uppercase text-slate-400 mb-2">
                            Alias & Forward Email ({detail.mail_forwards.length})
                          </div>
                          <table className="w-full text-xs text-left">
                            <thead className="bg-slate-950 text-slate-400 uppercase">
                              <tr>
                                <th className="px-3 py-2">Tipo</th>
                                <th className="px-3 py-2">Sorgente</th>
                                <th className="px-3 py-2">Destinazione</th>
                                <th className="px-3 py-2">Stato</th>
                                <th className="px-3 py-2">Cliente</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-800">
                              {detail.mail_forwards
                                .filter((fw) =>
                                  filterRow(fw.active, fw.source, fw.destination, fw.effective_client_name),
                                )
                                .map((fw) => (
                                  <tr key={fw.id}>
                                    <td className="px-3 py-2">
                                      <span className="px-1.5 py-0.5 rounded bg-slate-800 text-amber-300">
                                        {fw.entry_type}
                                      </span>
                                    </td>
                                    <td className="px-3 py-2 font-mono text-white">{fw.source}</td>
                                    <td className="px-3 py-2 font-mono text-slate-300 break-all">{fw.destination}</td>
                                    <td className="px-3 py-2">
                                      <span className={fw.active ? 'text-emerald-400' : 'text-rose-400'}>
                                        {fw.active ? 'Attivo' : 'Disattivo'}
                                      </span>
                                    </td>
                                    <td className="px-3 py-2 text-slate-300">{fw.effective_client_name || '—'}</td>
                                  </tr>
                                ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}
                  </div>
                </>
              )}
            </div>
          )}
        </>
      ) : (
        /* Client Summary View */
        <div className="space-y-4">
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="relative flex-1 min-w-[220px] max-w-sm">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                value={clientSearch}
                onChange={(e) => setClientSearch(e.target.value)}
                placeholder="Cerca cliente, dominio o server..."
                className="w-full pl-9 pr-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
              />
            </div>

            <label className="inline-flex items-center gap-2 text-xs text-slate-300 px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 cursor-pointer">
              <input
                type="checkbox"
                checked={onlyActiveSummary}
                onChange={(e) => setOnlyActiveSummary(e.target.checked)}
              />
              Conta solo servizi attivi
            </label>
          </div>

          {filteredSummaries.length === 0 ? (
            <div className="bg-slate-900 border border-slate-800 rounded-xl p-8 text-center text-sm text-slate-400">
              Nessun servizio ISPConfig sincronizzato trovato.
            </div>
          ) : (
            <div className="space-y-3">
              {filteredSummaries.map((c) => {
                const key = String(c.client_id ?? 'unassigned');
                const expanded = expandedClients[key] ?? true;
                return (
                  <div key={key} className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
                    <button
                      onClick={() => setExpandedClients((prev) => ({ ...prev, [key]: !expanded }))}
                      className="w-full px-5 py-4 flex flex-wrap items-center justify-between gap-3 hover:bg-slate-800/40 transition text-left cursor-pointer"
                    >
                      <div className="flex items-center gap-2.5">
                        {expanded ? (
                          <ChevronDown className="w-4 h-4 text-slate-400" />
                        ) : (
                          <ChevronRight className="w-4 h-4 text-slate-400" />
                        )}
                        <div>
                          <div className="font-bold text-white text-base">{c.client_name}</div>
                          <div className="text-xs text-slate-400">
                            Presente su <span className="text-indigo-300 font-semibold">{c.total_servers}</span>{' '}
                            server · Spazio usato: {formatMb(c.total_used_mb)}
                            {c.total_quota_mb > 0 ? ` / ${formatMb(c.total_quota_mb)}` : ''}
                          </div>
                        </div>
                      </div>

                      <div className="flex flex-wrap gap-2 text-xs">
                        <span className="px-2 py-1 rounded bg-slate-950 border border-slate-800 text-indigo-300">
                          {c.total_web_domains} siti
                        </span>
                        <span className="px-2 py-1 rounded bg-slate-950 border border-slate-800 text-emerald-300">
                          {c.total_databases} DB
                        </span>
                        <span className="px-2 py-1 rounded bg-slate-950 border border-slate-800 text-slate-300">
                          {c.total_ftp_users} FTP · {c.total_shell_users} SSH · {c.total_db_users} MySQL
                        </span>
                        <span className="px-2 py-1 rounded bg-slate-950 border border-slate-800 text-sky-300">
                          {c.total_mail_domains} dom. mail · {c.total_mailboxes} caselle
                        </span>
                        <span className="px-2 py-1 rounded bg-slate-950 border border-slate-800 text-amber-300">
                          {c.total_mail_forwards} alias/fwd
                        </span>
                      </div>
                    </button>

                    {expanded && (
                      <div className="border-t border-slate-800 overflow-x-auto">
                        <table className="w-full text-xs text-left">
                          <thead className="bg-slate-950/70 text-slate-400 uppercase">
                            <tr>
                              <th className="px-4 py-2.5">Server ISPConfig</th>
                              <th className="px-4 py-2.5">Siti Web</th>
                              <th className="px-4 py-2.5">FTP / SSH / MySQL</th>
                              <th className="px-4 py-2.5">Database</th>
                              <th className="px-4 py-2.5">Email (Dom / Cas / Fwd)</th>
                              <th className="px-4 py-2.5">Spazio Usato / Quota</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-800">
                            {c.servers.map((s) => (
                              <tr key={s.vm_id} className="hover:bg-slate-800/30">
                                <td className="px-4 py-2.5">
                                  <button
                                    onClick={() => {
                                      setViewMode('servers');
                                      openDetail(s.vm_id);
                                    }}
                                    className="font-semibold text-indigo-300 hover:underline cursor-pointer"
                                  >
                                    {s.vm_name}
                                  </button>
                                  <div className="font-mono text-[11px] text-slate-500">
                                    {s.public_ip_address || s.private_ip || '—'}
                                  </div>
                                </td>
                                <td className="px-4 py-2.5">
                                  <div className="font-semibold text-white">{s.web_domains_count}</div>
                                  {s.web_domains.length > 0 && (
                                    <div className="text-[11px] text-slate-400 max-w-xs truncate">
                                      {s.web_domains.join(', ')}
                                    </div>
                                  )}
                                </td>
                                <td className="px-4 py-2.5 text-slate-300">
                                  {s.ftp_users_count} / {s.shell_users_count} / {s.db_users_count}
                                </td>
                                <td className="px-4 py-2.5 text-emerald-300 font-semibold">{s.databases_count}</td>
                                <td className="px-4 py-2.5">
                                  <div className="text-sky-300 font-semibold">
                                    {s.mail_domains_count} / {s.mailboxes_count} / {s.mail_forwards_count}
                                  </div>
                                  {s.mail_domains.length > 0 && (
                                    <div className="text-[11px] text-slate-400 max-w-xs truncate">
                                      {s.mail_domains.join(', ')}
                                    </div>
                                  )}
                                </td>
                                <td className="px-4 py-2.5 text-slate-300">
                                  {formatMb(s.web_used_mb + s.db_used_mb + s.mail_used_mb)} /{' '}
                                  {formatMb(s.web_quota_mb + s.db_quota_mb + s.mail_quota_mb)}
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
        </div>
      )}

      {/* API Config Modal */}
      {configVm && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-lg overflow-hidden">
            <div className="flex items-center justify-between px-6 py-4 border-b border-slate-800">
              <h3 className="text-base font-semibold text-white">
                Configura API ISPConfig: {configVm.vm_name}
              </h3>
              <button onClick={() => setConfigVm(null)} className="text-slate-400 hover:text-white cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSaveConfig} className="p-6 space-y-4">
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">
                  URL Pannello / Remote JSON API *
                </label>
                <input
                  required
                  value={apiUrl}
                  onChange={(e) => setApiUrl(e.target.value)}
                  placeholder="https://panel.esempio.it:8080/remote/json.php"
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">Remote Username *</label>
                  <input
                    required
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">
                    Remote Password {configVm.has_password ? '(vuoto = mantieni)' : '*'}
                  </label>
                  <input
                    type="password"
                    required={!configVm.has_password}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={configVm.has_password ? '••••••••' : ''}
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center">
                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">
                    ISPConfig Server ID (opzionale)
                  </label>
                  <input
                    type="number"
                    min={1}
                    value={ispServerId}
                    onChange={(e) => setIspServerId(e.target.value)}
                    placeholder="Solo per multi-server"
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  />
                </div>
                <label className="inline-flex items-center gap-2 text-xs text-slate-300 pt-5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={verifySsl}
                    onChange={(e) => setVerifySsl(e.target.checked)}
                  />
                  Verifica certificato SSL
                </label>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">Note</label>
                <textarea
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setConfigVm(null)}
                  className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-sm text-slate-200 cursor-pointer"
                >
                  Annulla
                </button>
                <button
                  type="submit"
                  disabled={savingConfig}
                  className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-medium text-white cursor-pointer"
                >
                  {savingConfig ? 'Salvataggio...' : 'Salva'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
