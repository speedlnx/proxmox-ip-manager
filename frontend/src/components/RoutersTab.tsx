import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Copy,
  Download,
  Eye,
  FileDiff,
  HardDriveDownload,
  History,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Router as RouterIcon,
  Search,
  ShieldAlert,
  Trash2,
  Upload,
  Wifi,
  X,
} from 'lucide-react';
import { api } from '../api';
import type {
  Client,
  CustomerRouter,
  CustomerRouterPayload,
  RouterChangeEvent,
  RouterConfigBackup,
  RouterConfigBackupDetail,
  RouterDiffResult,
  RouterProtocol,
  RouterVendor,
} from '../types';

interface RoutersTabProps {
  routers: CustomerRouter[];
  clients: Client[];
  onRefresh: () => Promise<void>;
  onNotify: (type: 'success' | 'error', text: string) => void;
}

const emptyForm = (): CustomerRouterPayload => ({
  name: '',
  vendor: 'mikrotik',
  model: '',
  client_id: null,
  location: '',
  management_host: '',
  management_port: 8728,
  api_protocol: 'routeros_api',
  use_ssl: false,
  verify_ssl: false,
  rest_url: '',
  username: 'admin',
  password: '',
  wan_ip: '',
  lan_subnet: '',
  serial_number: '',
  firmware_version: '',
  notes: '',
  auto_check_enabled: false,
  check_interval_minutes: 60,
  auto_save_on_change: false,
  webhook_url: '',
});

const formatDateTime = (val: string | null) => {
  if (!val) return '—';
  const d = new Date(val);
  return Number.isNaN(d.getTime()) ? val : d.toLocaleString('it-IT');
};

const DiffViewer: React.FC<{ diffText: string | null | undefined }> = ({ diffText }) => {
  if (!diffText || !diffText.trim()) {
    return (
      <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-400">
        Nessuna differenza testuale da mostrare.
      </div>
    );
  }
  const lines = diffText.split('\n');
  return (
    <div className="rounded-xl bg-slate-950 border border-slate-800 overflow-auto max-h-96 font-mono text-xs p-3 space-y-0.5">
      {lines.map((line, idx) => {
        let cls = 'text-slate-300';
        if (line.startsWith('+++') || line.startsWith('---')) {
          cls = 'text-slate-400 font-semibold';
        } else if (line.startsWith('@@')) {
          cls = 'text-indigo-300 bg-indigo-500/10 px-1 rounded';
        } else if (line.startsWith('+')) {
          cls = 'text-emerald-300 bg-emerald-500/15 px-1 rounded';
        } else if (line.startsWith('-')) {
          cls = 'text-rose-300 bg-rose-500/15 px-1 rounded';
        }
        return (
          <div key={idx} className={`whitespace-pre-wrap break-all ${cls}`}>
            {line || ' '}
          </div>
        );
      })}
    </div>
  );
};

export const RoutersTab: React.FC<RoutersTabProps> = ({ routers, clients, onRefresh, onNotify }) => {
  const [search, setSearch] = useState('');
  const [vendorFilter, setVendorFilter] = useState<'all' | RouterVendor>('all');
  const [clientFilter, setClientFilter] = useState<string>('all');
  const [onlyChanged, setOnlyChanged] = useState(false);

  const [showModal, setShowModal] = useState(false);
  const [editingRouter, setEditingRouter] = useState<CustomerRouter | null>(null);
  const [form, setForm] = useState<CustomerRouterPayload>(emptyForm());
  const [saving, setSaving] = useState(false);
  const [detectingModel, setDetectingModel] = useState(false);

  const [busyId, setBusyId] = useState<number | null>(null);
  const [checkingAll, setCheckingAll] = useState(false);

  // Detail / Config / Diff / Backup modal
  const [inspectRouter, setInspectRouter] = useState<CustomerRouter | null>(null);
  const [inspectTab, setInspectTab] = useState<'diff' | 'backups' | 'changes' | 'trigger'>('diff');
  const [backups, setBackups] = useState<RouterConfigBackup[]>([]);
  const [changes, setChanges] = useState<RouterChangeEvent[]>([]);
  const [selectedBackup, setSelectedBackup] = useState<RouterConfigBackupDetail | null>(null);
  const [compareFromId, setCompareFromId] = useState<number | ''>('');
  const [compareToId, setCompareToId] = useState<number | ''>('');
  const [compareResult, setCompareResult] = useState<RouterDiffResult | null>(null);
  const [loadingInspect, setLoadingInspect] = useState(false);

  const [manualText, setManualText] = useState('');
  const [manualNotes, setManualNotes] = useState('');
  const [uploadingManual, setUploadingManual] = useState(false);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return routers.filter((r) => {
      if (vendorFilter !== 'all' && r.vendor !== vendorFilter) return false;
      if (clientFilter !== 'all' && String(r.client_id ?? '') !== clientFilter) return false;
      if (onlyChanged && !r.has_unacknowledged_changes) return false;
      if (q) {
        const hay = [
          r.name,
          r.model || '',
          r.client_name || '',
          r.location || '',
          r.management_host || '',
          r.wan_ip || '',
          r.lan_subnet || '',
        ]
          .join(' ')
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [routers, vendorFilter, clientFilter, onlyChanged, search]);

  const mikrotikCount = routers.filter((r) => r.vendor === 'mikrotik').length;
  const ubiquitiCount = routers.filter((r) => r.vendor === 'ubiquiti').length;
  const changedCount = routers.filter((r) => r.has_unacknowledged_changes).length;
  const autoCount = routers.filter((r) => r.auto_check_enabled).length;

  const openCreate = () => {
    setEditingRouter(null);
    setForm(emptyForm());
    setShowModal(true);
  };

  const openEdit = (router: CustomerRouter) => {
    setEditingRouter(router);
    setForm({
      name: router.name,
      vendor: router.vendor,
      model: router.model || '',
      client_id: router.client_id,
      location: router.location || '',
      management_host: router.management_host,
      management_port: router.management_port,
      api_protocol: router.api_protocol,
      use_ssl: router.use_ssl,
      verify_ssl: router.verify_ssl,
      rest_url: router.rest_url || '',
      username: router.username || '',
      password: '',
      wan_ip: router.wan_ip || '',
      lan_subnet: router.lan_subnet || '',
      serial_number: router.serial_number || '',
      firmware_version: router.firmware_version || '',
      notes: router.notes || '',
      auto_check_enabled: router.auto_check_enabled,
      check_interval_minutes: router.check_interval_minutes,
      auto_save_on_change: router.auto_save_on_change,
      webhook_url: router.webhook_url || '',
    });
    setShowModal(true);
  };

  const handleVendorChange = (vendor: RouterVendor) => {
    if (vendor === 'mikrotik') {
      setForm((prev) => ({
        ...prev,
        vendor,
        api_protocol: prev.api_protocol === 'routeros_rest' ? 'routeros_rest' : 'routeros_api',
        management_port: prev.api_protocol === 'routeros_rest' ? (prev.use_ssl ? 443 : 80) : prev.use_ssl ? 8729 : 8728,
      }));
    } else {
      setForm((prev) => ({
        ...prev,
        vendor,
        api_protocol: 'unifi_api',
        management_port: 443,
        use_ssl: true,
        auto_check_enabled: false,
      }));
    }
  };

  const handleProtocolChange = (protocol: RouterProtocol) => {
    setForm((prev) => {
      let port = prev.management_port;
      if (protocol === 'routeros_api') port = prev.use_ssl ? 8729 : 8728;
      if (protocol === 'routeros_rest') port = prev.use_ssl ? 443 : 80;
      if (protocol === 'unifi_api') port = 443;
      if (protocol === 'ssh') port = 22;
      return { ...prev, api_protocol: protocol, management_port: port };
    });
  };

  const handleDetectModel = async () => {
    setDetectingModel(true);
    try {
      const info = await api.detectRouterInfo({
        router_id: editingRouter?.id ?? null,
        vendor: form.vendor,
        management_host: form.management_host,
        management_port: form.management_port,
        api_protocol: form.api_protocol,
        use_ssl: form.use_ssl,
        verify_ssl: form.verify_ssl,
        rest_url: form.rest_url?.trim() || null,
        username: form.username?.trim() || null,
        password: form.password || null,
      });
      const detectedModel = info.model || info.board_name || '';
      setForm((prev) => ({
        ...prev,
        model: detectedModel || prev.model || '',
        firmware_version: info.version || prev.firmware_version || '',
        serial_number: prev.serial_number || info.serial_number || '',
      }));
      onNotify(
        'success',
        `Rilevato: ${detectedModel || 'MikroTik'}${info.version ? ` · RouterOS ${info.version}` : ''}`,
      );
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Rilevamento modello fallito');
    } finally {
      setDetectingModel(false);
    }
  };

  const handleSaveRouter = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload: Partial<CustomerRouterPayload> = {
        ...form,
        model: form.model?.trim() || null,
        location: form.location?.trim() || null,
        rest_url: form.rest_url?.trim() || null,
        username: form.username?.trim() || null,
        wan_ip: form.wan_ip?.trim() || null,
        lan_subnet: form.lan_subnet?.trim() || null,
        serial_number: form.serial_number?.trim() || null,
        firmware_version: form.firmware_version?.trim() || null,
        notes: form.notes?.trim() || null,
        webhook_url: form.webhook_url?.trim() || null,
      };
      if (editingRouter && !form.password) {
        delete payload.password;
      }

      if (editingRouter) {
        await api.updateRouter(editingRouter.id, payload);
        onNotify('success', `Router "${form.name}" aggiornato.`);
      } else {
        await api.createRouter(payload as CustomerRouterPayload);
        onNotify('success', `Router "${form.name}" aggiunto.`);
      }
      setShowModal(false);
      await onRefresh();
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore salvataggio router');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (router: CustomerRouter) => {
    if (!confirm(`Eliminare il router "${router.name}" e tutti i relativi backup locali?`)) return;
    setBusyId(router.id);
    try {
      await api.deleteRouter(router.id);
      if (inspectRouter?.id === router.id) setInspectRouter(null);
      await onRefresh();
      onNotify('success', `Router "${router.name}" eliminato.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore eliminazione router');
    } finally {
      setBusyId(null);
    }
  };

  const handleTest = async (router: CustomerRouter) => {
    setBusyId(router.id);
    try {
      const res = await api.testRouter(router.id);
      const info = res.info || {};
      const details = [info.identity, info.board_name, info.version].filter(Boolean).join(' · ');
      await onRefresh();
      onNotify('success', `Connessione OK su ${router.name}${details ? ` (${details})` : ''}.`);
    } catch (err) {
      await onRefresh();
      onNotify('error', err instanceof Error ? err.message : 'Test connessione fallito');
    } finally {
      setBusyId(null);
    }
  };

  const loadInspectData = async (router: CustomerRouter) => {
    setLoadingInspect(true);
    try {
      const [bks, chgs] = await Promise.all([
        api.listRouterBackups(router.id),
        api.listRouterChanges(router.id),
      ]);
      setBackups(bks);
      setChanges(chgs);
      if (bks.length >= 2) {
        setCompareFromId(bks[1].id);
        setCompareToId(bks[0].id);
      } else if (bks.length === 1) {
        setCompareFromId(bks[0].id);
        setCompareToId('');
      } else {
        setCompareFromId('');
        setCompareToId('');
      }
      if (bks.length > 0) {
        const detail = await api.getRouterBackupDetail(router.id, bks[0].id);
        setSelectedBackup(detail);
      } else {
        setSelectedBackup(null);
      }
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore caricamento storico router');
    } finally {
      setLoadingInspect(false);
    }
  };

  const openInspect = async (
    router: CustomerRouter,
    initialTab: 'diff' | 'backups' | 'changes' | 'trigger' = 'diff',
  ) => {
    setInspectRouter(router);
    setInspectTab(initialTab);
    setCompareResult(null);
    setManualText('');
    setManualNotes('');
    await loadInspectData(router);
  };

  const handleCheckSingle = async (router: CustomerRouter) => {
    setBusyId(router.id);
    try {
      const res = await api.checkRouterConfig(router.id);
      await onRefresh();
      if (inspectRouter?.id === router.id) {
        setInspectRouter(res.router);
        await loadInspectData(res.router);
      }
      if (res.status === 'initial_backup') {
        onNotify('success', `${router.name}: creato backup iniziale locale v${res.backup_created?.version ?? 1}.`);
      } else if (res.status === 'unchanged') {
        onNotify('success', `${router.name}: nessuna modifica rispetto all'ultimo backup salvato.`);
      } else if (res.status === 'changed') {
        onNotify('error', `${router.name}: rilevate modifiche di configurazione (${res.diff_summary})!`);
        if (!inspectRouter) {
          await openInspect(res.router, 'diff');
        }
      } else {
        onNotify('error', `${router.name}: errore controllo (${res.error || 'sconosciuto'}).`);
      }
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore controllo configurazione');
    } finally {
      setBusyId(null);
    }
  };

  const handleBackupLive = async (router: CustomerRouter) => {
    setBusyId(router.id);
    try {
      const b = await api.backupRouterLive(router.id);
      await onRefresh();
      if (inspectRouter?.id === router.id) {
        const updated = (await api.listRouters()).find((r) => r.id === router.id) || router;
        setInspectRouter(updated);
        await loadInspectData(updated);
      }
      onNotify('success', `Backup v${b.version} salvato in locale per ${router.name}.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore backup configurazione');
    } finally {
      setBusyId(null);
    }
  };

  const handleCheckAll = async () => {
    setCheckingAll(true);
    try {
      const res = await api.checkAllRouters();
      await onRefresh();
      onNotify(
        res.changed > 0 || res.errors > 0 ? 'error' : 'success',
        `Controllo MikroTik completato: ${res.checked} verificati · ${res.unchanged} allineati · ${res.initialized} inizializzati · ${res.changed} modificati · ${res.errors} errori.`,
      );
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore controllo globale router');
    } finally {
      setCheckingAll(false);
    }
  };

  const handleAcceptChanges = async (router: CustomerRouter) => {
    setBusyId(router.id);
    try {
      const b = await api.acceptRouterChanges(router.id);
      await onRefresh();
      const updated = (await api.listRouters()).find((r) => r.id === router.id) || router;
      setInspectRouter(updated);
      await loadInspectData(updated);
      onNotify('success', `Nuova configurazione salvata come backup locale v${b.version}.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore salvataggio nuova versione');
    } finally {
      setBusyId(null);
    }
  };

  const handleAckChanges = async (router: CustomerRouter) => {
    setBusyId(router.id);
    try {
      const updated = await api.acknowledgeRouterChanges(router.id);
      await onRefresh();
      setInspectRouter(updated);
      await loadInspectData(updated);
      onNotify('success', `Modifiche su ${router.name} segnate come verificate.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore conferma modifiche');
    } finally {
      setBusyId(null);
    }
  };

  const handleCompareBackups = async () => {
    if (!inspectRouter || !compareFromId) return;
    try {
      const res = await api.diffRouterBackups(
        inspectRouter.id,
        Number(compareFromId),
        compareToId ? Number(compareToId) : null,
      );
      setCompareResult(res);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore confronto backup');
    }
  };

  const handleManualUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inspectRouter || !manualText.trim()) return;
    setUploadingManual(true);
    try {
      const b = await api.createManualRouterBackup(inspectRouter.id, {
        config_text: manualText,
        notes: manualNotes.trim() || null,
      });
      setManualText('');
      setManualNotes('');
      await onRefresh();
      const updated = (await api.listRouters()).find((r) => r.id === inspectRouter.id) || inspectRouter;
      setInspectRouter(updated);
      await loadInspectData(updated);
      onNotify('success', `Backup manuale v${b.version} salvato in locale.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore salvataggio backup manuale');
    } finally {
      setUploadingManual(false);
    }
  };

  const handleSelectBackup = async (backupId: number) => {
    if (!inspectRouter) return;
    try {
      const detail = await api.getRouterBackupDetail(inspectRouter.id, backupId);
      setSelectedBackup(detail);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore lettura backup');
    }
  };

  const renderStatusBadge = (r: CustomerRouter) => {
    if (r.has_unacknowledged_changes || r.last_check_status === 'changed') {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-amber-500/20 text-amber-300 border border-amber-500/40">
          <AlertTriangle className="w-3.5 h-3.5" />
          Modifiche rilevate
        </span>
      );
    }
    if (r.last_check_status === 'error') {
      return (
        <span
          title={r.last_error || 'Errore'}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-rose-500/20 text-rose-300 border border-rose-500/40"
        >
          <ShieldAlert className="w-3.5 h-3.5" />
          Errore API
        </span>
      );
    }
    if (r.last_check_status === 'ok') {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
          <CheckCircle2 className="w-3.5 h-3.5" />
          Allineato
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-slate-800 text-slate-400 border border-slate-700">
        <Clock className="w-3.5 h-3.5" />
        Mai controllato
      </span>
    );
  };

  const copyTriggerCurl = (router: CustomerRouter) => {
    const cmd = `curl -X POST "${window.location.origin}/api/routers/${router.id}/trigger-check" -H "Content-Type: application/json" -d '{"save_if_changed": false}'`;
    navigator.clipboard.writeText(cmd);
    onNotify('success', 'Comando curl trigger copiato negli appunti.');
  };

  return (
    <div className="space-y-4">
      {/* Stats cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Router Clienti Totali</div>
          <div className="text-2xl font-bold text-white mt-1">{routers.length}</div>
          <div className="text-xs text-slate-500 mt-1">
            {mikrotikCount} MikroTik · {ubiquitiCount} Ubiquiti
          </div>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Modifiche Non Verificate</div>
          <div className={`text-2xl font-bold mt-1 ${changedCount > 0 ? 'text-amber-400' : 'text-emerald-400'}`}>
            {changedCount}
          </div>
          <div className="text-xs text-slate-500 mt-1">Drift config vs backup locale</div>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Trigger Automatici Attivi</div>
          <div className="text-2xl font-bold text-indigo-400 mt-1">{autoCount}</div>
          <div className="text-xs text-slate-500 mt-1">Polling periodico scheduler</div>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Backup Salvati</div>
          <div className="text-2xl font-bold text-white mt-1">
            {routers.reduce((acc, r) => acc + r.backups_count, 0)}
          </div>
          <div className="text-xs text-slate-500 mt-1">Snapshot versionati su DB e disco</div>
        </div>
      </div>

      {/* Filters & actions */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5 flex-1 min-w-[260px]">
          <div className="relative flex-1 min-w-[200px] max-w-xs">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Cerca router, host, cliente, IP..."
              className="w-full pl-9 pr-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
            />
          </div>

          <select
            value={vendorFilter}
            onChange={(e) => setVendorFilter(e.target.value as 'all' | RouterVendor)}
            className="px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-200"
          >
            <option value="all">Tutti i vendor</option>
            <option value="mikrotik">MikroTik</option>
            <option value="ubiquiti">Ubiquiti</option>
          </select>

          <select
            value={clientFilter}
            onChange={(e) => setClientFilter(e.target.value)}
            className="px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-200 max-w-[220px]"
          >
            <option value="all">Tutti i clienti</option>
            {clients.map((c) => (
              <option key={c.id} value={String(c.id)}>
                {c.name}
              </option>
            ))}
          </select>

          <label className="inline-flex items-center gap-2 text-xs text-slate-300 px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-800 cursor-pointer">
            <input
              type="checkbox"
              checked={onlyChanged}
              onChange={(e) => setOnlyChanged(e.target.checked)}
              className="rounded border-slate-700"
            />
            Solo con modifiche
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={handleCheckAll}
            disabled={checkingAll || routers.every((r) => r.vendor !== 'mikrotik' && r.api_protocol !== 'unifi_api')}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-50 text-sm font-medium text-slate-100 transition cursor-pointer"
          >
            <RefreshCw className={`w-4 h-4 ${checkingAll ? 'animate-spin' : ''}`} />
            {checkingAll ? 'Controllo in corso...' : 'Controlla tutti via API'}
          </button>
          <button
            onClick={openCreate}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-sm font-medium text-white transition cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            Nuovo Router
          </button>
        </div>
      </div>

      {/* Table */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-950/70 text-xs uppercase text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-4 py-3">Router / Vendor</th>
                <th className="px-4 py-3">Cliente / Sede</th>
                <th className="px-4 py-3">Gestione & Rete</th>
                <th className="px-4 py-3">Stato Configurazione</th>
                <th className="px-4 py-3">Backup Locale</th>
                <th className="px-4 py-3">Trigger</th>
                <th className="px-4 py-3 text-right">Azioni</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-slate-400">
                    Nessun router configurato. Aggiungi il primo router MikroTik o Ubiquiti dei clienti.
                  </td>
                </tr>
              ) : (
                filtered.map((r) => {
                  const isBusy = busyId === r.id;
                  return (
                    <tr key={r.id} className="hover:bg-slate-800/40 transition">
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <RouterIcon className="w-4 h-4 text-indigo-400 shrink-0" />
                          <div>
                            <div className="font-semibold text-white">{r.name}</div>
                            <div className="flex items-center gap-1.5 mt-0.5">
                              <span
                                className={`text-[11px] px-1.5 py-0.5 rounded font-medium ${
                                  r.vendor === 'mikrotik'
                                    ? 'bg-sky-500/15 text-sky-300 border border-sky-500/30'
                                    : 'bg-cyan-500/15 text-cyan-300 border border-cyan-500/30'
                                }`}
                              >
                                {r.vendor === 'mikrotik' ? 'MikroTik' : 'Ubiquiti'}
                              </span>
                              {r.model && <span className="text-xs text-slate-400">{r.model}</span>}
                              {r.firmware_version && (
                                <span className="text-xs text-slate-500">v{r.firmware_version}</span>
                              )}
                            </div>
                          </div>
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        <div className="text-slate-200">{r.client_name || 'Uso interno / Non associato'}</div>
                        {r.location && <div className="text-xs text-slate-400">{r.location}</div>}
                      </td>

                      <td className="px-4 py-3">
                        <div className="font-mono text-xs text-slate-200">
                          {r.management_host ? `${r.management_host}:${r.management_port}` : '—'}
                        </div>
                        <div className="text-xs text-slate-400 mt-0.5">
                          {r.api_protocol}
                          {r.wan_ip ? ` · WAN ${r.wan_ip}` : ''}
                          {r.lan_subnet ? ` · LAN ${r.lan_subnet}` : ''}
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        <div>{renderStatusBadge(r)}</div>
                        {r.latest_diff_summary && (
                          <div className="text-xs text-amber-300/90 mt-1">{r.latest_diff_summary}</div>
                        )}
                        {r.last_error && r.last_check_status === 'error' && (
                          <div className="text-xs text-rose-400 mt-1 max-w-[240px] truncate" title={r.last_error}>
                            {r.last_error}
                          </div>
                        )}
                        <div className="text-[11px] text-slate-500 mt-0.5">
                          Ultimo check: {formatDateTime(r.last_check_at)}
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        <div className="text-xs text-slate-200">
                          {r.backups_count > 0 ? (
                            <>
                              <span className="font-semibold text-indigo-300">v{r.latest_backup_version}</span>
                              <span className="text-slate-400"> ({r.backups_count} totali)</span>
                            </>
                          ) : (
                            <span className="text-slate-500">Nessun backup</span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-500 mt-0.5">
                          Ultimo: {formatDateTime(r.last_backup_at)}
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        {r.vendor === 'mikrotik' || r.api_protocol === 'unifi_api' ? (
                          <div className="text-xs">
                            {r.auto_check_enabled ? (
                              <span className="inline-flex items-center gap-1 text-emerald-300">
                                <Clock className="w-3.5 h-3.5" /> Ogni {r.check_interval_minutes}m
                              </span>
                            ) : (
                              <span className="text-slate-500">Manuale / API</span>
                            )}
                            {r.auto_save_on_change && (
                              <div className="text-[11px] text-indigo-300">Auto-backup su diff</div>
                            )}
                          </div>
                        ) : (
                          <span className="text-xs text-slate-500">Inventario / Manuale</span>
                        )}
                      </td>

                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          {(r.vendor === 'mikrotik' || r.api_protocol === 'unifi_api') && (
                            <>
                              <button
                                onClick={() => handleTest(r)}
                                disabled={isBusy}
                                title="Test connessione API"
                                className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 disabled:opacity-50 cursor-pointer"
                              >
                                <Wifi className="w-4 h-4" />
                              </button>
                              <button
                                onClick={() => handleCheckSingle(r)}
                                disabled={isBusy}
                                title="Controlla modifiche config ora"
                                className="p-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 border border-amber-500/30 disabled:opacity-50 cursor-pointer"
                              >
                                <Play className="w-4 h-4" />
                              </button>
                              <button
                                onClick={() => handleBackupLive(r)}
                                disabled={isBusy}
                                title="Salva backup configurazione locale"
                                className="p-1.5 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 text-indigo-300 border border-indigo-500/30 disabled:opacity-50 cursor-pointer"
                              >
                                <HardDriveDownload className="w-4 h-4" />
                              </button>
                            </>
                          )}
                          <button
                            onClick={() => openInspect(r, r.has_unacknowledged_changes ? 'diff' : 'backups')}
                            title="Apri Diff & Backup locali"
                            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                          >
                            <FileDiff className="w-4 h-4" />
                          </button>
                          <button
                            onClick={() => openEdit(r)}
                            title="Modifica router"
                            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                          >
                            <Pencil className="w-4 h-4" />
                          </button>
                          <button
                            onClick={() => handleDelete(r)}
                            disabled={isBusy}
                            title="Elimina router"
                            className="p-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 cursor-pointer"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Create/Edit Modal */}
      {showModal && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-2xl max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between px-6 py-4 border-b border-slate-800">
              <h3 className="text-lg font-semibold text-white">
                {editingRouter ? `Modifica Router: ${editingRouter.name}` : 'Nuovo Router Cliente'}
              </h3>
              <button onClick={() => setShowModal(false)} className="text-slate-400 hover:text-white cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSaveRouter} className="p-6 space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">Nome Router *</label>
                  <input
                    required
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    placeholder="es. MikroTik Sede Acme"
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">Vendor *</label>
                  <select
                    value={form.vendor}
                    onChange={(e) => handleVendorChange(e.target.value as RouterVendor)}
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  >
                    <option value="mikrotik">MikroTik (RouterOS)</option>
                    <option value="ubiquiti">Ubiquiti (UniFi / EdgeRouter)</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">Cliente</label>
                  <select
                    value={form.client_id ?? ''}
                    onChange={(e) => setForm({ ...form, client_id: e.target.value ? Number(e.target.value) : null })}
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  >
                    <option value="">— Nessun cliente associato —</option>
                    {clients.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="block text-xs font-medium text-slate-400">Modello</label>
                    {(form.vendor === 'mikrotik' ? form.api_protocol !== 'ssh' : form.api_protocol === 'unifi_api') && (
                      <button
                        type="button"
                        onClick={handleDetectModel}
                        disabled={detectingModel || (!form.management_host.trim() && !form.rest_url?.trim())}
                        className="text-xs text-indigo-400 hover:text-indigo-300 disabled:opacity-50 cursor-pointer"
                      >
                        {detectingModel ? 'Rilevamento...' : 'Rileva da API'}
                      </button>
                    )}
                  </div>
                  <input
                    value={form.model || ''}
                    onChange={(e) => setForm({ ...form, model: e.target.value })}
                    placeholder={form.vendor === 'mikrotik' ? 'es. RB5009 / CCR2004' : 'es. UDM Pro / EdgeRouter 4'}
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">Sede / Location</label>
                  <input
                    value={form.location || ''}
                    onChange={(e) => setForm({ ...form, location: e.target.value })}
                    placeholder="es. Sede Milano"
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">Protocollo API / Gestione</label>
                  <select
                    value={form.api_protocol}
                    onChange={(e) => handleProtocolChange(e.target.value as RouterProtocol)}
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  >
                    {form.vendor === 'mikrotik' ? (
                      <>
                        <option value="routeros_api">RouterOS API Binaria (8728/8729)</option>
                        <option value="routeros_rest">RouterOS REST API v7+ (HTTP/HTTPS)</option>
                        <option value="ssh">Solo SSH / Manuale</option>
                      </>
                    ) : (
                      <>
                        <option value="unifi_api">UniFi Network / Controller</option>
                        <option value="ssh">EdgeOS / SSH</option>
                        <option value="manual">Gestione Manuale</option>
                      </>
                    )}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">Host / IP Gestione</label>
                  <input
                    value={form.management_host}
                    onChange={(e) => setForm({ ...form, management_host: e.target.value })}
                    placeholder="es. 192.168.88.1 o vpn.cliente.it"
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">Porta</label>
                  <input
                    type="number"
                    min={1}
                    max={65535}
                    value={form.management_port}
                    onChange={(e) => setForm({ ...form, management_port: Number(e.target.value) || 8728 })}
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  />
                </div>

                {form.api_protocol === 'routeros_rest' && (
                  <div className="sm:col-span-2">
                    <label className="block text-xs font-medium text-slate-400 mb-1">
                      REST URL custom (opzionale, es. https://router.cliente.it/rest)
                    </label>
                    <input
                      value={form.rest_url || ''}
                      onChange={(e) => setForm({ ...form, rest_url: e.target.value })}
                      placeholder="Se vuoto viene costruito da Host, Porta e SSL"
                      className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                    />
                  </div>
                )}

                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">Username</label>
                  <input
                    value={form.username || ''}
                    onChange={(e) => setForm({ ...form, username: e.target.value })}
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">
                    Password {editingRouter?.has_password ? '(lascia vuoto per mantenere)' : ''}
                  </label>
                  <input
                    type="password"
                    value={form.password || ''}
                    onChange={(e) => setForm({ ...form, password: e.target.value })}
                    placeholder={editingRouter?.has_password ? '••••••••' : ''}
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">IP WAN</label>
                  <input
                    value={form.wan_ip || ''}
                    onChange={(e) => setForm({ ...form, wan_ip: e.target.value })}
                    placeholder="es. 93.x.x.x"
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1">Subnet LAN</label>
                  <input
                    value={form.lan_subnet || ''}
                    onChange={(e) => setForm({ ...form, lan_subnet: e.target.value })}
                    placeholder="es. 192.168.10.0/24"
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                  />
                </div>
              </div>

              <div className="flex flex-wrap gap-4 pt-1">
                <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={form.use_ssl}
                    onChange={(e) => setForm({ ...form, use_ssl: e.target.checked })}
                  />
                  Usa SSL/TLS
                </label>
                <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={form.verify_ssl}
                    onChange={(e) => setForm({ ...form, verify_ssl: e.target.checked })}
                  />
                  Verifica certificato SSL
                </label>
              </div>

              {(form.vendor === 'mikrotik' || form.api_protocol === 'unifi_api') && (
                <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 space-y-3">
                  <div className="text-xs font-semibold uppercase text-indigo-300">
                    Trigger & Monitoraggio Configurazione ({form.vendor === 'mikrotik' ? 'MikroTik' : 'UniFi'})
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <label className="inline-flex items-center gap-2 text-xs text-slate-200 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={form.auto_check_enabled}
                        onChange={(e) => setForm({ ...form, auto_check_enabled: e.target.checked })}
                      />
                      Abilita controllo automatico periodico
                    </label>
                    <label className="inline-flex items-center gap-2 text-xs text-slate-200 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={form.auto_save_on_change}
                        onChange={(e) => setForm({ ...form, auto_save_on_change: e.target.checked })}
                      />
                      Salva nuovo backup automatico su modifica
                    </label>
                    <div>
                      <label className="block text-xs text-slate-400 mb-1">Intervallo controllo (minuti)</label>
                      <input
                        type="number"
                        min={1}
                        max={10080}
                        value={form.check_interval_minutes}
                        onChange={(e) =>
                          setForm({ ...form, check_interval_minutes: Math.max(1, Number(e.target.value) || 60) })
                        }
                        className="w-full px-3 py-1.5 bg-slate-900 border border-slate-800 rounded-lg text-sm text-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-slate-400 mb-1">Webhook URL su modifica (opzionale)</label>
                      <input
                        value={form.webhook_url || ''}
                        onChange={(e) => setForm({ ...form, webhook_url: e.target.value })}
                        placeholder="https://..."
                        className="w-full px-3 py-1.5 bg-slate-900 border border-slate-800 rounded-lg text-sm text-white"
                      />
                    </div>
                  </div>
                </div>
              )}

              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">Note</label>
                <textarea
                  rows={2}
                  value={form.notes || ''}
                  onChange={(e) => setForm({ ...form, notes: e.target.value })}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowModal(false)}
                  className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-sm text-slate-200 cursor-pointer"
                >
                  Annulla
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-medium text-white cursor-pointer"
                >
                  {saving ? 'Salvataggio...' : editingRouter ? 'Salva modifiche' : 'Crea router'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Inspect / Diff / Backup Modal */}
      {inspectRouter && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-5xl max-h-[92vh] flex flex-col overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 px-6 py-4 border-b border-slate-800">
              <div>
                <div className="flex items-center gap-2">
                  <h3 className="text-lg font-semibold text-white">{inspectRouter.name}</h3>
                  {renderStatusBadge(inspectRouter)}
                </div>
                <div className="text-xs text-slate-400 mt-0.5">
                  {inspectRouter.vendor.toUpperCase()} · {inspectRouter.client_name || 'Nessun cliente'} ·{' '}
                  {inspectRouter.management_host || 'Host non impostato'}
                </div>
              </div>

              <div className="flex items-center gap-2">
                {(inspectRouter.vendor === 'mikrotik' || inspectRouter.api_protocol === 'unifi_api') && (
                  <>
                    <button
                      onClick={() => handleCheckSingle(inspectRouter)}
                      disabled={busyId === inspectRouter.id}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 text-amber-200 border border-amber-500/40 text-xs font-medium cursor-pointer"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${busyId === inspectRouter.id ? 'animate-spin' : ''}`} />
                      Controlla ora
                    </button>
                    <button
                      onClick={() => handleBackupLive(inspectRouter)}
                      disabled={busyId === inspectRouter.id}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium cursor-pointer"
                    >
                      <HardDriveDownload className="w-3.5 h-3.5" />
                      Nuovo Backup API
                    </button>
                  </>
                )}
                <button
                  onClick={() => setInspectRouter(null)}
                  className="p-1.5 text-slate-400 hover:text-white cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>

            <div className="px-6 pt-3 border-b border-slate-800 flex gap-2 overflow-x-auto">
              {(
                [
                  { key: 'diff', label: 'Stato & Diff', icon: FileDiff },
                  { key: 'backups', label: `Backup Locali (${backups.length})`, icon: HardDriveDownload },
                  { key: 'changes', label: `Storico Modifiche (${changes.length})`, icon: History },
                  { key: 'trigger', label: 'Trigger API', icon: Play },
                ] as const
              ).map((t) => {
                const Icon = t.icon;
                const active = inspectTab === t.key;
                return (
                  <button
                    key={t.key}
                    onClick={() => setInspectTab(t.key)}
                    className={`inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium border-b-2 cursor-pointer ${
                      active
                        ? 'border-indigo-500 text-indigo-300'
                        : 'border-transparent text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <Icon className="w-3.5 h-3.5" />
                    {t.label}
                  </button>
                );
              })}
            </div>

            <div className="p-6 overflow-y-auto space-y-4 flex-1">
              {loadingInspect ? (
                <div className="text-sm text-slate-400">Caricamento dati router...</div>
              ) : (
                <>
                  {inspectTab === 'diff' && (
                    <div className="space-y-4">
                      {inspectRouter.has_unacknowledged_changes && (
                        <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/40 flex flex-wrap items-center justify-between gap-3">
                          <div>
                            <div className="text-sm font-semibold text-amber-300">
                              Configurazione modificata rispetto al backup locale
                            </div>
                            <div className="text-xs text-amber-200/80 mt-0.5">
                              {inspectRouter.latest_diff_summary || 'Differenza rilevata rispetto alla versione salvata.'}
                            </div>
                          </div>
                          <div className="flex flex-wrap gap-2">
                            <button
                              onClick={() => handleAcceptChanges(inspectRouter)}
                              disabled={busyId === inspectRouter.id}
                              className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium cursor-pointer"
                            >
                              Salva attuale come nuovo backup
                            </button>
                            <button
                              onClick={() => handleAckChanges(inspectRouter)}
                              disabled={busyId === inspectRouter.id}
                              className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium cursor-pointer"
                            >
                              Segna come verificato
                            </button>
                          </div>
                        </div>
                      )}

                      <div>
                        <div className="text-xs font-medium text-slate-400 mb-2">
                          Ultimo diff rilevato {inspectRouter.latest_diff_summary ? `(${inspectRouter.latest_diff_summary})` : ''}
                        </div>
                        <DiffViewer diffText={inspectRouter.latest_diff_text} />
                      </div>
                    </div>
                  )}

                  {inspectTab === 'backups' && (
                    <div className="space-y-4">
                      {backups.length >= 2 && (
                        <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 flex flex-wrap items-center gap-2">
                          <span className="text-xs text-slate-400">Confronta versioni:</span>
                          <select
                            value={compareFromId}
                            onChange={(e) => setCompareFromId(e.target.value ? Number(e.target.value) : '')}
                            className="px-2.5 py-1.5 bg-slate-900 border border-slate-800 rounded-lg text-xs text-white"
                          >
                            {backups.map((b) => (
                              <option key={b.id} value={b.id}>
                                v{b.version} ({b.source})
                              </option>
                            ))}
                          </select>
                          <span className="text-xs text-slate-500">→</span>
                          <select
                            value={compareToId}
                            onChange={(e) => setCompareToId(e.target.value ? Number(e.target.value) : '')}
                            className="px-2.5 py-1.5 bg-slate-900 border border-slate-800 rounded-lg text-xs text-white"
                          >
                            <option value="">Live (ultima rilevata)</option>
                            {backups.map((b) => (
                              <option key={b.id} value={b.id}>
                                v{b.version} ({b.source})
                              </option>
                            ))}
                          </select>
                          <button
                            onClick={handleCompareBackups}
                            className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white cursor-pointer"
                          >
                            Calcola Diff
                          </button>
                        </div>
                      )}

                      {compareResult && (
                        <div className="space-y-2">
                          <div className="text-xs text-indigo-300 font-medium">
                            Diff {compareResult.from_label} → {compareResult.to_label}: {compareResult.summary}
                          </div>
                          <DiffViewer diffText={compareResult.diff_text} />
                        </div>
                      )}

                      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                        <div className="space-y-2">
                          <div className="text-xs font-semibold uppercase text-slate-400">Versioni Salvate</div>
                          {backups.length === 0 ? (
                            <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-400">
                              Nessun backup presente.
                            </div>
                          ) : (
                            <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
                              {backups.map((b) => (
                                <div
                                  key={b.id}
                                  className={`p-3 rounded-xl border text-xs flex items-center justify-between gap-2 ${
                                    selectedBackup?.id === b.id
                                      ? 'bg-indigo-500/10 border-indigo-500/50'
                                      : 'bg-slate-950 border-slate-800'
                                  }`}
                                >
                                  <div>
                                    <div className="font-semibold text-white">
                                      v{b.version} · <span className="text-indigo-300">{b.source}</span>
                                    </div>
                                    <div className="text-slate-400 mt-0.5">{formatDateTime(b.created_at)}</div>
                                    <div className="font-mono text-[11px] text-slate-500 mt-0.5">
                                      SHA256: {b.config_hash.slice(0, 12)}…
                                    </div>
                                    {b.local_file_path && (
                                      <div className="text-[11px] text-slate-500 truncate max-w-[260px]" title={b.local_file_path}>
                                        {b.local_file_path}
                                      </div>
                                    )}
                                  </div>
                                  <div className="flex items-center gap-1.5">
                                    <button
                                      onClick={() => handleSelectBackup(b.id)}
                                      title="Visualizza contenuto"
                                      className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                                    >
                                      <Eye className="w-3.5 h-3.5" />
                                    </button>
                                    <a
                                      href={api.getRouterBackupDownloadUrl(inspectRouter.id, b.id)}
                                      title="Scarica file locale"
                                      className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200"
                                    >
                                      <Download className="w-3.5 h-3.5" />
                                    </a>
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}

                          {/* Manual upload form (also for Ubiquiti) */}
                          <form onSubmit={handleManualUpload} className="p-3 rounded-xl bg-slate-950 border border-slate-800 space-y-2 mt-3">
                            <div className="text-xs font-semibold text-slate-300 flex items-center gap-1.5">
                              <Upload className="w-3.5 h-3.5 text-indigo-400" />
                              Carica snapshot/backup manuale ({inspectRouter.vendor === 'ubiquiti' ? 'Ubiquiti .cfg/JSON' : '.rsc'})
                            </div>
                            <textarea
                              rows={3}
                              value={manualText}
                              onChange={(e) => setManualText(e.target.value)}
                              placeholder="Incolla qui la configurazione esportata dal router..."
                              className="w-full px-2.5 py-2 bg-slate-900 border border-slate-800 rounded-lg text-xs font-mono text-white"
                            />
                            <div className="flex gap-2">
                              <input
                                value={manualNotes}
                                onChange={(e) => setManualNotes(e.target.value)}
                                placeholder="Note (es. post cambio firewall)"
                                className="flex-1 px-2.5 py-1.5 bg-slate-900 border border-slate-800 rounded-lg text-xs text-white"
                              />
                              <button
                                type="submit"
                                disabled={uploadingManual || !manualText.trim()}
                                className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-medium text-white cursor-pointer"
                              >
                                Salva Backup
                              </button>
                            </div>
                          </form>
                        </div>

                        <div>
                          <div className="text-xs font-semibold uppercase text-slate-400 mb-2">
                            Anteprima {selectedBackup ? `v${selectedBackup.version}` : ''}
                          </div>
                          <pre className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-xs font-mono text-slate-300 max-h-[420px] overflow-auto whitespace-pre-wrap">
                            {selectedBackup ? selectedBackup.config_text : 'Seleziona una versione per visualizzarla.'}
                          </pre>
                        </div>
                      </div>
                    </div>
                  )}

                  {inspectTab === 'changes' && (
                    <div className="space-y-3">
                      {changes.length === 0 ? (
                        <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-400">
                          Nessuna modifica di configurazione registrata nello storico.
                        </div>
                      ) : (
                        changes.map((ev) => (
                          <div key={ev.id} className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
                            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                              <div className="flex items-center gap-2">
                                <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 font-medium">
                                  {ev.trigger_type}
                                </span>
                                <span className="text-emerald-300">+{ev.added_lines}</span>
                                <span className="text-rose-300">-{ev.removed_lines}</span>
                                <span className="text-slate-400">{formatDateTime(ev.detected_at)}</span>
                              </div>
                              <span className={ev.acknowledged ? 'text-emerald-400' : 'text-amber-300'}>
                                {ev.acknowledged ? 'Verificato' : 'Da verificare'}
                              </span>
                            </div>
                            <DiffViewer diffText={ev.diff_text} />
                          </div>
                        ))
                      )}
                    </div>
                  )}

                  {inspectTab === 'trigger' && (
                    <div className="space-y-3 text-xs text-slate-300">
                      <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
                        <div className="font-semibold text-white">Trigger Singolo Router via API</div>
                        <p className="text-slate-400">
                          Puoi invocare questo endpoint da cron, webhook, n8n o script di deploy per verificare subito
                          le modifiche su <span className="text-white font-medium">{inspectRouter.name}</span>:
                        </p>
                        <div className="flex items-center justify-between gap-2 p-2.5 rounded-lg bg-slate-900 border border-slate-800 font-mono text-[11px] text-indigo-200 overflow-x-auto">
                          <code>
                            POST {window.location.origin}/api/routers/{inspectRouter.id}/trigger-check
                          </code>
                          <button
                            onClick={() => copyTriggerCurl(inspectRouter)}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 shrink-0 cursor-pointer"
                          >
                            <Copy className="w-3 h-3" /> Copia curl
                          </button>
                        </div>
                      </div>

                      <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1.5">
                        <div className="font-semibold text-white">Trigger Batch / Cliente</div>
                        <p className="text-slate-400">
                          Endpoint generico: <code>POST /api/routers/triggers/run</code> con body JSON opzionale{' '}
                          <code>{'{"client_id": ..., "only_auto_enabled": true, "save_if_changed": false}'}</code>.
                        </p>
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
