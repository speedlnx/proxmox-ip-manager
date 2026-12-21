import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Database,
  FileText,
  Forward,
  Globe,
  HardDrive,
  KeyRound,
  Mail,
  Printer,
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
import { SearchableClientSelect } from './SearchableClientSelect';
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

const escapeHtml = (val: string | number | null | undefined) =>
  String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');

export const IspConfigTab: React.FC<IspConfigTabProps> = ({ clients, onRefresh, onNotify }) => {
  const [viewMode, setViewMode] = useState<'servers' | 'clients'>('servers');
  const [servers, setServers] = useState<IspConfigServerSummary[]>([]);
  const [clientSummaries, setClientSummaries] = useState<IspConfigClientSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncingAll, setSyncingAll] = useState(false);
  const [busyVmId, setBusyVmId] = useState<number | null>(null);

  // Shared & summary filters ([] = all servers)
  const [selectedServerIds, setSelectedServerIds] = useState<number[]>([]);
  const [assignedFilter, setAssignedFilter] = useState<'all' | 'yes' | 'no'>('all');
  const [clientFilter, setClientFilter] = useState<string>('all');
  const [clientSearch, setClientSearch] = useState('');
  const [onlyActiveSummary, setOnlyActiveSummary] = useState(true);
  const [expandedClients, setExpandedClients] = useState<Record<string, boolean>>({});

  // Report preview modal
  const [showReportModal, setShowReportModal] = useState(false);
  const [reportTargets, setReportTargets] = useState<IspConfigClientSummary[] | null>(null);

  // Config modal
  const [configVm, setConfigVm] = useState<IspConfigServerSummary | null>(null);
  const [apiUrl, setApiUrl] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [verifySsl, setVerifySsl] = useState(false);
  const [ispServerId, setIspServerId] = useState('');
  const [notes, setNotes] = useState('');
  const [savingConfig, setSavingConfig] = useState(false);

  // Unified server details across all (or selected) servers
  const [detailsByVmId, setDetailsByVmId] = useState<Record<number, IspConfigServerDetail>>({});
  const [loadingDetails, setLoadingDetails] = useState(false);
  const [detailTab, setDetailTab] = useState<'panel' | 'sites' | 'access' | 'databases' | 'mail' | 'forwards'>('sites');
  const [detailSearch, setDetailSearch] = useState('');
  const [detailOnlyActive, setDetailOnlyActive] = useState(true);
  const detailSectionRef = useRef<HTMLDivElement | null>(null);

  const loadAllDetails = useCallback(async (srvs: IspConfigServerSummary[], silent = false) => {
    if (srvs.length === 0) {
      setDetailsByVmId({});
      return;
    }
    if (!silent) setLoadingDetails(true);
    try {
      const results = await Promise.all(
        srvs.map(async (s) => {
          try {
            const d = await api.getIspConfigServerDetail(s.vm_id);
            return [s.vm_id, d] as const;
          } catch {
            return null;
          }
        }),
      );
      const map: Record<number, IspConfigServerDetail> = {};
      for (const entry of results) {
        if (entry) map[entry[0]] = entry[1];
      }
      setDetailsByVmId(map);
    } finally {
      if (!silent) setLoadingDetails(false);
    }
  }, []);

  const loadData = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      try {
        const [srvs, cs] = await Promise.all([
          api.listIspConfigServers(),
          api.getIspConfigClientSummary({
            only_active: onlyActiveSummary,
            vm_id: selectedServerIds.length === 1 ? selectedServerIds[0] : undefined,
            assigned: assignedFilter,
            client_id: clientFilter !== 'all' ? Number(clientFilter) : undefined,
          }),
        ]);
        setServers(srvs);
        setClientSummaries(cs);
        await loadAllDetails(srvs, silent);
      } catch (err) {
        onNotify('error', err instanceof Error ? err.message : 'Errore caricamento server ISPConfig');
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [onlyActiveSummary, selectedServerIds, assignedFilter, clientFilter, onNotify, loadAllDetails],
  );

  useEffect(() => {
    loadData();
  }, [loadData]);

  const reloadServerDetail = useCallback(async (vmId: number) => {
    try {
      const d = await api.getIspConfigServerDetail(vmId);
      setDetailsByVmId((prev) => ({ ...prev, [vmId]: d }));
    } catch {
      // ignore
    }
  }, []);

  const toggleSelectServer = (vmId: number) => {
    setSelectedServerIds((prev) =>
      prev.includes(vmId) ? prev.filter((id) => id !== vmId) : [...prev, vmId],
    );
  };

  const handleKpiClick = (tab: 'sites' | 'databases' | 'mail' | 'forwards') => {
    setViewMode('servers');
    setDetailTab(tab);
    setTimeout(() => {
      detailSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 50);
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
      await loadData(true);
      await reloadServerDetail(configVm.vm_id);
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
      await loadData(true);
      await onRefresh();
      const warnMsg = res.warnings.length ? ` (Avvisi: ${res.warnings.length})` : '';
      onNotify(
        'success',
        `Sync ${res.vm_name}: ${res.panel_users} utenti, ${res.web_domains} siti, ${res.databases} DB, ${res.mailboxes} caselle, ${res.mail_forwards} alias/forward.${warnMsg}`,
      );
    } catch (err) {
      await loadData(true);
      onNotify('error', err instanceof Error ? err.message : 'Errore sincronizzazione ISPConfig');
    } finally {
      setBusyVmId(null);
    }
  };

  const handleSyncAll = async () => {
    setSyncingAll(true);
    try {
      const results = await api.syncAllIspConfigServers();
      await loadData(true);
      await onRefresh();
      onNotify('success', `Sincronizzazione completata su ${results.length} server ISPConfig configurati.`);
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : 'Errore sync globale ISPConfig');
    } finally {
      setSyncingAll(false);
    }
  };

  const runWithPreservedScroll = async (
    action: () => Promise<void>,
    vmId: number,
    successMsg: string,
    errorMsg: string,
  ) => {
    const scrollY = window.scrollY;
    try {
      await action();
      await Promise.all([loadData(true), reloadServerDetail(vmId)]);
      onNotify('success', successMsg);
      requestAnimationFrame(() => window.scrollTo(0, scrollY));
    } catch (err) {
      onNotify('error', err instanceof Error ? err.message : errorMsg);
    }
  };

  const handleMapPanelUser = (vmId: number, id: number, clientId: number | null) =>
    runWithPreservedScroll(
      () => api.assignIspPanelUserClient(id, clientId).then(() => undefined),
      vmId,
      'Associazione utente pannello aggiornata.',
      'Errore associazione cliente',
    );

  const handleMapWebDomain = (vmId: number, id: number, clientId: number | null) =>
    runWithPreservedScroll(
      () => api.assignIspWebDomainClient(id, clientId).then(() => undefined),
      vmId,
      'Associazione dominio web aggiornata.',
      'Errore associazione dominio',
    );

  const handleMapDatabase = (vmId: number, id: number, clientId: number | null) =>
    runWithPreservedScroll(
      () => api.assignIspDatabaseClient(id, clientId).then(() => undefined),
      vmId,
      'Associazione database aggiornata.',
      'Errore associazione database',
    );

  const handleMapMailDomain = (vmId: number, id: number, clientId: number | null) =>
    runWithPreservedScroll(
      () => api.assignIspMailDomainClient(id, clientId).then(() => undefined),
      vmId,
      'Associazione dominio email aggiornata.',
      'Errore associazione dominio email',
    );

  const activeServers = useMemo(() => {
    if (selectedServerIds.length === 0) return servers;
    return servers.filter((s) => selectedServerIds.includes(s.vm_id));
  }, [servers, selectedServerIds]);

  const aggregatedDetail = useMemo(() => {
    const targets = activeServers;
    return {
      panel_users: targets.flatMap((s) =>
        (detailsByVmId[s.vm_id]?.panel_users || []).map((u) => ({ ...u, _serverName: s.vm_name, _vmId: s.vm_id })),
      ),
      web_domains: targets.flatMap((s) =>
        (detailsByVmId[s.vm_id]?.web_domains || []).map((w) => ({ ...w, _serverName: s.vm_name, _vmId: s.vm_id })),
      ),
      ftp_users: targets.flatMap((s) =>
        (detailsByVmId[s.vm_id]?.ftp_users || []).map((f) => ({ ...f, _serverName: s.vm_name, _vmId: s.vm_id })),
      ),
      shell_users: targets.flatMap((s) =>
        (detailsByVmId[s.vm_id]?.shell_users || []).map((sh) => ({ ...sh, _serverName: s.vm_name, _vmId: s.vm_id })),
      ),
      db_users: targets.flatMap((s) =>
        (detailsByVmId[s.vm_id]?.db_users || []).map((du) => ({ ...du, _serverName: s.vm_name, _vmId: s.vm_id })),
      ),
      databases: targets.flatMap((s) =>
        (detailsByVmId[s.vm_id]?.databases || []).map((d) => ({ ...d, _serverName: s.vm_name, _vmId: s.vm_id })),
      ),
      mail_domains: targets.flatMap((s) =>
        (detailsByVmId[s.vm_id]?.mail_domains || []).map((md) => ({ ...md, _serverName: s.vm_name, _vmId: s.vm_id })),
      ),
      mailboxes: targets.flatMap((s) =>
        (detailsByVmId[s.vm_id]?.mailboxes || []).map((m) => ({ ...m, _serverName: s.vm_name, _vmId: s.vm_id })),
      ),
      mail_forwards: targets.flatMap((s) =>
        (detailsByVmId[s.vm_id]?.mail_forwards || []).map((fw) => ({ ...fw, _serverName: s.vm_name, _vmId: s.vm_id })),
      ),
    };
  }, [activeServers, detailsByVmId]);

  const filteredSummaries = useMemo(() => {
    const base =
      selectedServerIds.length > 1
        ? clientSummaries
            .map((c) => {
              const filteredSrvs = c.servers.filter((s) => selectedServerIds.includes(s.vm_id));
              if (filteredSrvs.length === 0) return null;
              return {
                ...c,
                total_servers: filteredSrvs.length,
                total_web_domains: filteredSrvs.reduce((a, s) => a + s.web_domains_count, 0),
                total_ftp_users: filteredSrvs.reduce((a, s) => a + s.ftp_users_count, 0),
                total_shell_users: filteredSrvs.reduce((a, s) => a + s.shell_users_count, 0),
                total_db_users: filteredSrvs.reduce((a, s) => a + s.db_users_count, 0),
                total_databases: filteredSrvs.reduce((a, s) => a + s.databases_count, 0),
                total_mail_domains: filteredSrvs.reduce((a, s) => a + s.mail_domains_count, 0),
                total_mailboxes: filteredSrvs.reduce((a, s) => a + s.mailboxes_count, 0),
                total_mail_forwards: filteredSrvs.reduce((a, s) => a + s.mail_forwards_count, 0),
                servers: filteredSrvs,
              };
            })
            .filter((x): x is IspConfigClientSummary => x !== null)
        : clientSummaries;

    const q = clientSearch.trim().toLowerCase();
    if (!q) return base;
    return base.filter((c) => {
      if (c.client_name.toLowerCase().includes(q)) return true;
      return c.servers.some(
        (s) =>
          s.vm_name.toLowerCase().includes(q) ||
          s.panel_users.some((u) => u.toLowerCase().includes(q)) ||
          s.web_domains.some((d) => d.toLowerCase().includes(q)) ||
          s.databases.some((d) => d.toLowerCase().includes(q)) ||
          s.mail_domains.some((d) => d.toLowerCase().includes(q)) ||
          s.mailboxes.some((m) => m.toLowerCase().includes(q)) ||
          s.mail_forwards.some((f) => f.toLowerCase().includes(q)),
      );
    });
  }, [clientSummaries, clientSearch, selectedServerIds]);

  const filterRow = (
    active: boolean,
    effectiveClientId: number | null,
    ...texts: Array<string | null | undefined>
  ) => {
    if (detailOnlyActive && !active) return false;
    if (assignedFilter === 'yes' && effectiveClientId === null) return false;
    if (assignedFilter === 'no' && effectiveClientId !== null) return false;
    if (clientFilter !== 'all' && String(effectiveClientId ?? '') !== clientFilter) return false;
    const q = detailSearch.trim().toLowerCase();
    if (!q) return true;
    return texts.some((t) => (t || '').toLowerCase().includes(q));
  };

  const activeFilterLabels = useMemo(() => {
    const labels: string[] = [];
    if (selectedServerIds.length > 0) {
      const names = activeServers.map((s) => s.vm_name).join(', ');
      if (names) labels.push(`Server: ${names}`);
    }
    if (assignedFilter === 'yes') labels.push('Cliente associato: Sì');
    if (assignedFilter === 'no') labels.push('Cliente associato: No');
    if (clientFilter !== 'all') {
      const cl = clients.find((c) => String(c.id) === clientFilter);
      if (cl) labels.push(`Cliente: ${cl.name}`);
    }
    if (onlyActiveSummary) labels.push('Solo servizi attivi');
    if (clientSearch.trim()) labels.push(`Ricerca: "${clientSearch.trim()}"`);
    return labels;
  }, [selectedServerIds, activeServers, assignedFilter, clientFilter, onlyActiveSummary, clientSearch, clients]);

  const openReportModal = (targets?: IspConfigClientSummary[]) => {
    setReportTargets(targets ?? null);
    setShowReportModal(true);
  };

  const handlePrintReport = (targets?: IspConfigClientSummary[]) => {
    const list = targets ?? filteredSummaries;
    const win = window.open('', '_blank', 'width=1200,height=850');
    if (!win) {
      onNotify('error', 'Impossibile aprire la finestra di stampa. Consenti i popup per questo sito.');
      return;
    }

    const totalClients = list.length;
    const totalSites = list.reduce((a, c) => a + c.total_web_domains, 0);
    const totalDbs = list.reduce((a, c) => a + c.total_databases, 0);
    const totalMailboxes = list.reduce((a, c) => a + c.total_mailboxes, 0);
    const totalForwards = list.reduce((a, c) => a + c.total_mail_forwards, 0);
    const totalUsed = list.reduce((a, c) => a + c.total_used_mb, 0);

    const fmtList = (items: string[]) =>
      items.length ? items.map((x) => `<code>${escapeHtml(x)}</code>`).join(', ') : '<span class="muted">—</span>';

    const clientsHtml = list
      .map((c) => {
        const srvRows = c.servers
          .map(
            (s) => `<tr>
              <td><strong>${escapeHtml(s.vm_name)}</strong><div class="small mono">${escapeHtml(s.public_ip_address || s.private_ip || '—')}</div></td>
              <td class="small">${fmtList(s.panel_users)}</td>
              <td class="small"><strong>${s.web_domains_count}</strong>: ${fmtList(s.web_domains)}</td>
              <td class="small">
                <div>FTP (${s.ftp_users_count}): ${fmtList(s.ftp_users)}</div>
                <div>SSH (${s.shell_users_count}): ${fmtList(s.shell_users)}</div>
                <div>MySQL (${s.db_users_count}): ${fmtList(s.db_users)}</div>
              </td>
              <td class="small"><strong>${s.databases_count}</strong>: ${fmtList(s.databases)}</td>
              <td class="small">
                <div>Domini (${s.mail_domains_count}): ${fmtList(s.mail_domains)}</div>
                <div>Caselle (${s.mailboxes_count}): ${fmtList(s.mailboxes)}</div>
                <div>Alias/Fwd (${s.mail_forwards_count}): ${fmtList(s.mail_forwards)}</div>
              </td>
              <td class="mono small">${escapeHtml(formatMb(s.web_used_mb + s.db_used_mb + s.mail_used_mb))} / ${escapeHtml(formatMb(s.web_quota_mb + s.db_quota_mb + s.mail_quota_mb))}</td>
            </tr>`,
          )
          .join('');

        return `<section class="client-block">
          <div class="client-head">
            <div>
              <h2>${escapeHtml(c.client_name)}</h2>
              <div class="meta">Server: <strong>${c.total_servers}</strong> · Utenti pannello: <strong>${c.total_panel_users}</strong> · Siti: <strong>${c.total_web_domains}</strong> · DB: <strong>${c.total_databases}</strong> · FTP/SSH/MySQL: <strong>${c.total_ftp_users}/${c.total_shell_users}/${c.total_db_users}</strong> · Domini Mail: <strong>${c.total_mail_domains}</strong> · Caselle: <strong>${c.total_mailboxes}</strong> · Alias/Fwd: <strong>${c.total_mail_forwards}</strong> · Spazio: <strong>${escapeHtml(formatMb(c.total_used_mb))}${c.total_quota_mb > 0 ? ` / ${escapeHtml(formatMb(c.total_quota_mb))}` : ''}</strong></div>
            </div>
          </div>
          <table>
            <thead>
              <tr>
                <th>Server ISPConfig</th>
                <th>Utenti Pannello</th>
                <th>Siti Web</th>
                <th>Utenti FTP / SSH / MySQL</th>
                <th>Database</th>
                <th>Email (Domini, Caselle, Alias/Fwd)</th>
                <th>Spazio Usato / Quota</th>
              </tr>
            </thead>
            <tbody>${srvRows}</tbody>
          </table>
        </section>`;
      })
      .join('');

    const html = `<!doctype html>
<html lang="it">
<head>
  <meta charset="utf-8" />
  <title>Report Servizi ISPConfig per Cliente</title>
  <style>
    @page { size: A4 landscape; margin: 10mm; }
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #0f172a; margin: 0; padding: 14px; font-size: 10.5px; }
    .header { display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #1e293b; padding-bottom: 8px; margin-bottom: 10px; }
    h1 { font-size: 17px; margin: 0 0 3px 0; }
    h2 { font-size: 13px; margin: 0 0 2px 0; color: #0f172a; }
    .meta { color: #475569; font-size: 10px; }
    .stats { display: flex; gap: 14px; flex-wrap: wrap; margin-bottom: 12px; padding: 7px 10px; background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; }
    .client-block { margin-bottom: 14px; break-inside: avoid; page-break-inside: avoid; }
    .client-head { background: #eef2ff; border: 1px solid #c7d2fe; border-bottom: none; padding: 6px 8px; border-radius: 6px 6px 0 0; }
    table { width: 100%; border-collapse: collapse; }
    th, td { border: 1px solid #cbd5e1; padding: 5px 6px; text-align: left; vertical-align: top; }
    th { background: #f1f5f9; font-size: 9.5px; text-transform: uppercase; letter-spacing: 0.03em; color: #334155; }
    code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 9.5px; background: #f1f5f9; padding: 1px 3px; border-radius: 3px; }
    .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; white-space: nowrap; }
    .small { font-size: 9.5px; line-height: 1.4; }
    .muted { color: #94a3b8; }
    @media print { body { padding: 0; } }
  </style>
</head>
<body>
  <div class="header">
    <div>
      <h1>Report Servizi ISPConfig per Cliente</h1>
      <div class="meta">Generato il ${escapeHtml(new Date().toLocaleString('it-IT'))}${activeFilterLabels.length ? ` • Filtri: ${escapeHtml(activeFilterLabels.join(' | '))}` : ''}</div>
    </div>
    <div class="meta">Proxmox &amp; MikroTik IP Manager</div>
  </div>
  <div class="stats">
    <div>Clienti/Gruppi: <strong>${totalClients}</strong></div>
    <div>Siti Web: <strong>${totalSites}</strong></div>
    <div>Database: <strong>${totalDbs}</strong></div>
    <div>Caselle Email: <strong>${totalMailboxes}</strong></div>
    <div>Alias/Forward: <strong>${totalForwards}</strong></div>
    <div>Spazio Usato Totale: <strong>${escapeHtml(formatMb(totalUsed))}</strong></div>
  </div>
  ${clientsHtml || '<div class="meta" style="padding:16px;text-align:center;">Nessun servizio corrispondente ai filtri selezionati.</div>'}
  <script>window.onload = function() { window.focus(); window.print(); };</script>
</body>
</html>`;

    win.document.open();
    win.document.write(html);
    win.document.close();
  };

  const renderClientSelect = (
    value: number | null,
    onChange: (cid: number | null) => void,
    inheritedLabel?: string | null,
    isDirect?: boolean,
  ) => (
    <div className="space-y-0.5">
      <SearchableClientSelect
        clients={clients}
        value={value}
        onChange={(val) => onChange(val ? Number(val) : null)}
        emptyLabel={inheritedLabel ? `Ereditato (${inheritedLabel})` : '— Non associato —'}
        className="max-w-[210px]"
      />
      {isDirect !== undefined && (
        <div className="text-[10px] text-slate-500">
          {isDirect ? 'Override diretto' : inheritedLabel ? `Da utente: ${inheritedLabel}` : 'Nessuno'}
        </div>
      )}
    </div>
  );

  const totals = useMemo(
    () => ({
      servers: activeServers.length,
      sites: activeServers.reduce((a, s) => a + s.web_domains_active, 0),
      dbs: activeServers.reduce((a, s) => a + s.databases_active, 0),
      mailboxes: activeServers.reduce((a, s) => a + s.mailboxes_active, 0),
      forwards: activeServers.reduce((a, s) => a + s.mail_forwards_active, 0),
    }),
    [activeServers],
  );

  return (
    <div className="space-y-4">
      {/* Top stats */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <button
          type="button"
          onClick={() => {
            setSelectedServerIds([]);
            setViewMode('servers');
          }}
          className="text-left bg-slate-900 border border-slate-800 hover:border-slate-600 rounded-xl p-4 transition cursor-pointer"
        >
          <div className="text-xs text-slate-400">Server ISPConfig</div>
          <div className="text-2xl font-bold text-white mt-1">{totals.servers}</div>
          <div className="text-xs text-slate-500 mt-1">
            {selectedServerIds.length > 0 ? 'Selezionati (clicca per tutti)' : 'VM/LXC con servizio ISPConfig'}
          </div>
        </button>
        <button
          type="button"
          onClick={() => handleKpiClick('sites')}
          className={`text-left bg-slate-900 border rounded-xl p-4 transition cursor-pointer ${
            viewMode === 'servers' && detailTab === 'sites'
              ? 'border-indigo-500 ring-1 ring-indigo-500/40'
              : 'border-slate-800 hover:border-indigo-500/50'
          }`}
        >
          <div className="text-xs text-slate-400">Siti Web Attivi</div>
          <div className="text-2xl font-bold text-indigo-400 mt-1">{totals.sites}</div>
          <div className="text-xs text-slate-500 mt-1">Clicca per vedere tutti i siti</div>
        </button>
        <button
          type="button"
          onClick={() => handleKpiClick('databases')}
          className={`text-left bg-slate-900 border rounded-xl p-4 transition cursor-pointer ${
            viewMode === 'servers' && detailTab === 'databases'
              ? 'border-emerald-500 ring-1 ring-emerald-500/40'
              : 'border-slate-800 hover:border-emerald-500/50'
          }`}
        >
          <div className="text-xs text-slate-400">Database Attivi</div>
          <div className="text-2xl font-bold text-emerald-400 mt-1">{totals.dbs}</div>
          <div className="text-xs text-slate-500 mt-1">Clicca per vedere tutti i DB</div>
        </button>
        <button
          type="button"
          onClick={() => handleKpiClick('mail')}
          className={`text-left bg-slate-900 border rounded-xl p-4 transition cursor-pointer ${
            viewMode === 'servers' && detailTab === 'mail'
              ? 'border-sky-500 ring-1 ring-sky-500/40'
              : 'border-slate-800 hover:border-sky-500/50'
          }`}
        >
          <div className="text-xs text-slate-400">Caselle Email Attive</div>
          <div className="text-2xl font-bold text-sky-400 mt-1">{totals.mailboxes}</div>
          <div className="text-xs text-slate-500 mt-1">Clicca per vedere tutte le caselle</div>
        </button>
        <button
          type="button"
          onClick={() => handleKpiClick('forwards')}
          className={`text-left bg-slate-900 border rounded-xl p-4 transition cursor-pointer ${
            viewMode === 'servers' && detailTab === 'forwards'
              ? 'border-amber-500 ring-1 ring-amber-500/40'
              : 'border-slate-800 hover:border-amber-500/50'
          }`}
        >
          <div className="text-xs text-slate-400">Alias &amp; Forward Attivi</div>
          <div className="text-2xl font-bold text-amber-400 mt-1">{totals.forwards}</div>
          <div className="text-xs text-slate-500 mt-1">Clicca per vedere tutti gli alias</div>
        </button>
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

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => openReportModal()}
            disabled={filteredSummaries.length === 0}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-50 text-sm font-medium text-indigo-300 cursor-pointer"
          >
            <FileText className="w-4 h-4" />
            Mostra Report
          </button>
          <button
            onClick={() => handlePrintReport()}
            disabled={filteredSummaries.length === 0}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-50 text-sm font-medium text-slate-100 cursor-pointer"
          >
            <Printer className="w-4 h-4" />
            Stampa Report
          </button>
          <button
            onClick={handleSyncAll}
            disabled={syncingAll || servers.every((s) => !s.configured)}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-medium text-white cursor-pointer"
          >
            <RefreshCw className={`w-4 h-4 ${syncingAll ? 'animate-spin' : ''}`} />
            {syncingAll ? 'Sincronizzazione...' : 'Sincronizza Tutti'}
          </button>
        </div>
      </div>

      {/* Global ISPConfig Filters */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center gap-3">
        <select
          value={selectedServerIds.length === 1 ? String(selectedServerIds[0]) : 'all'}
          onChange={(e) => {
            const val = e.target.value;
            setSelectedServerIds(val === 'all' ? [] : [Number(val)]);
          }}
          className="px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-200"
        >
          <option value="all">
            {selectedServerIds.length > 1
              ? `Selezione multipla (${selectedServerIds.length} server)`
              : 'Tutti i server ISPConfig'}
          </option>
          {servers.map((s) => (
            <option key={s.vm_id} value={String(s.vm_id)}>
              {s.vm_name} ({s.public_ip_address || s.private_ip || s.node})
            </option>
          ))}
        </select>

        <select
          value={assignedFilter}
          onChange={(e) => setAssignedFilter(e.target.value as 'all' | 'yes' | 'no')}
          className="px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-slate-200"
        >
          <option value="all">Cliente associato: Tutti</option>
          <option value="yes">Cliente associato: Sì</option>
          <option value="no">Cliente associato: No</option>
        </select>

        <SearchableClientSelect
          clients={clients}
          value={clientFilter === 'all' ? '' : clientFilter}
          onChange={(val) => {
            const next = val || 'all';
            setClientFilter(next);
            if (next !== 'all' && assignedFilter === 'no') {
              setAssignedFilter('all');
            }
          }}
          emptyLabel="Tutti i clienti"
          className="min-w-[200px] max-w-[260px] py-2 text-sm"
        />

        {(selectedServerIds.length > 0 || assignedFilter !== 'all' || clientFilter !== 'all') && (
          <button
            onClick={() => {
              setSelectedServerIds([]);
              setAssignedFilter('all');
              setClientFilter('all');
            }}
            className="px-2.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-300 cursor-pointer"
          >
            Reset filtri
          </button>
        )}
      </div>

      {loading ? (
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-8 text-center text-sm text-slate-400">
          Caricamento dati ISPConfig...
        </div>
      ) : viewMode === 'servers' ? (
        <>
          {servers.length === 0 ? (
            <div className="bg-slate-900 border border-slate-800 rounded-xl p-8 text-center text-sm text-slate-400">
              Nessuna VM o LXC trovata con tipologia di servizio{' '}
              <span className="text-white font-semibold">ISPConfig</span>. Assegna la tipologia{' '}
              <span className="text-indigo-300">ISPConfig</span> a uno o più server nella scheda{' '}
              <span className="text-white">VM &amp; LXC</span> per gestirli qui.
            </div>
          ) : (
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
              {servers.map((srv) => {
                const isBusy = busyVmId === srv.vm_id;
                const isSelected = selectedServerIds.includes(srv.vm_id);
                return (
                  <div
                    key={srv.vm_id}
                    className={`bg-slate-900 border rounded-xl p-5 space-y-4 transition ${
                      isSelected ? 'border-indigo-500 ring-1 ring-indigo-500/40' : 'border-slate-800'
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
                          onClick={() => toggleSelectServer(srv.vm_id)}
                          className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition ${
                            isSelected
                              ? 'bg-indigo-600 text-white'
                              : 'bg-slate-800 hover:bg-slate-700 text-indigo-300'
                          }`}
                        >
                          {isSelected && <Check className="w-3.5 h-3.5" />}
                          {isSelected ? 'Selezionato' : 'Seleziona'}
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

          {/* Unified Detail Panel (all servers by default, or selected servers) */}
          {servers.length > 0 && (
            <div ref={detailSectionRef} className="bg-slate-900 border border-slate-800 rounded-2xl p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
                <div>
                  <h3 className="text-lg font-bold text-white">
                    {selectedServerIds.length === 0
                      ? `Dettaglio Tutti i Server ISPConfig (${servers.length})`
                      : selectedServerIds.length === 1
                        ? `Dettaglio Server: ${activeServers[0]?.vm_name || ''}`
                        : `Dettaglio Server Selezionati (${activeServers.map((s) => s.vm_name).join(', ')})`}
                  </h3>
                  <p className="text-xs text-slate-400">
                    Associa gli utenti del pannello ai tuoi clienti (eredita su tutte le risorse) oppure fai override su
                    singoli siti, database o domini email.
                  </p>
                </div>
                {selectedServerIds.length > 0 && (
                  <button
                    onClick={() => setSelectedServerIds([])}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 cursor-pointer"
                  >
                    Mostra tutti i server
                  </button>
                )}
              </div>

              {loadingDetails ? (
                <div className="text-sm text-slate-400 py-4">Caricamento configurazione server...</div>
              ) : (
                <>
                  {activeServers.some((s) => s.disk_partitions.length > 0) && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
                      {activeServers.flatMap((s) =>
                        s.disk_partitions.map((p, i) => (
                          <div
                            key={`${s.vm_id}-${i}`}
                            className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-xs space-y-1"
                          >
                            <div className="flex items-center justify-between">
                              <span className="inline-flex items-center gap-1 text-slate-300 font-semibold">
                                <HardDrive className="w-3.5 h-3.5 text-indigo-400" /> {s.vm_name} · {p.mountpoint}
                              </span>
                              <span className="text-slate-400">{p.used_percent}%</span>
                            </div>
                            <div className="text-slate-400 font-mono text-[11px] truncate">{p.filesystem}</div>
                            <div className="text-slate-200">
                              {formatMb(p.used_mb)} / {formatMb(p.total_mb)}
                            </div>
                          </div>
                        )),
                      )}
                    </div>
                  )}

                  {/* Subtabs + filter */}
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-2">
                    <div className="flex flex-wrap gap-1.5">
                      {(
                        [
                          { key: 'sites', label: `Siti Web (${aggregatedDetail.web_domains.length})`, icon: Globe },
                          { key: 'panel', label: `Utenti Pannello (${aggregatedDetail.panel_users.length})`, icon: UserCheck },
                          {
                            key: 'access',
                            label: `FTP / SSH / MySQL (${
                              aggregatedDetail.ftp_users.length +
                              aggregatedDetail.shell_users.length +
                              aggregatedDetail.db_users.length
                            })`,
                            icon: Terminal,
                          },
                          { key: 'databases', label: `Database (${aggregatedDetail.databases.length})`, icon: Database },
                          {
                            key: 'mail',
                            label: `Email (${aggregatedDetail.mail_domains.length} dom · ${aggregatedDetail.mailboxes.length} cas)`,
                            icon: Mail,
                          },
                          {
                            key: 'forwards',
                            label: `Alias & Forward (${aggregatedDetail.mail_forwards.length})`,
                            icon: Forward,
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
                            <th className="px-3 py-2">Server</th>
                            <th className="px-3 py-2">Username</th>
                            <th className="px-3 py-2">Azienda / Contatto</th>
                            <th className="px-3 py-2">Email</th>
                            <th className="px-3 py-2">Stato</th>
                            <th className="px-3 py-2">Cliente Associato</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800">
                          {aggregatedDetail.panel_users
                            .filter((u) =>
                              filterRow(
                                u.active,
                                u.effective_client_id,
                                u._serverName,
                                u.username,
                                u.company_name,
                                u.contact_name,
                                u.email,
                                u.effective_client_name,
                              ),
                            )
                            .map((u) => (
                              <tr key={`${u._vmId}-${u.id}`}>
                                <td className="px-3 py-2 text-slate-400 whitespace-nowrap">{u._serverName}</td>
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
                                  {renderClientSelect(u.mapped_client_id, (cid) => handleMapPanelUser(u._vmId, u.id, cid))}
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
                            <th className="px-3 py-2">Server</th>
                            <th className="px-3 py-2">Dominio</th>
                            <th className="px-3 py-2">Tipo / PHP / SSL</th>
                            <th className="px-3 py-2">Quota</th>
                            <th className="px-3 py-2">Stato</th>
                            <th className="px-3 py-2">Cliente Associato</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800">
                          {aggregatedDetail.web_domains
                            .filter((w) =>
                              filterRow(
                                w.active,
                                w.effective_client_id,
                                w._serverName,
                                w.domain,
                                w.effective_client_name,
                                w.php_mode,
                              ),
                            )
                            .map((w) => (
                              <tr key={`${w._vmId}-${w.id}`}>
                                <td className="px-3 py-2 text-slate-400 whitespace-nowrap">{w._serverName}</td>
                                <td className="px-3 py-2 font-semibold text-white">{w.domain}</td>
                                <td className="px-3 py-2 text-slate-300">
                                  {w.domain_type} · PHP {w.php_mode || '—'} ·{' '}
                                  {w.letsencrypt_enabled ? "Let's Encrypt" : w.ssl_enabled ? 'SSL' : 'No SSL'}
                                </td>
                                <td className="px-3 py-2 text-slate-300">{formatMb(w.hd_quota_mb)}</td>
                                <td className="px-3 py-2">
                                  <span className={w.active ? 'text-emerald-400' : 'text-rose-400'}>
                                    {w.active ? 'Attivo' : 'Disattivo'}
                                  </span>
                                </td>
                                <td className="px-3 py-2">
                                  {renderClientSelect(
                                    w.mapped_client_id,
                                    (cid) => handleMapWebDomain(w._vmId, w.id, cid),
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
                            Utenti FTP ({aggregatedDetail.ftp_users.length})
                          </div>
                          <div className="space-y-1.5 max-h-80 overflow-y-auto">
                            {aggregatedDetail.ftp_users
                              .filter((f) =>
                                filterRow(
                                  f.active,
                                  f.effective_client_id,
                                  f._serverName,
                                  f.username,
                                  f.parent_domain_name,
                                  f.effective_client_name,
                                ),
                              )
                              .map((f) => (
                                <div key={`${f._vmId}-${f.id}`} className="p-2 rounded bg-slate-900 border border-slate-800 text-xs">
                                  <div className="flex justify-between">
                                    <span className="font-mono text-white">{f.username}</span>
                                    <span className={f.active ? 'text-emerald-400' : 'text-rose-400'}>
                                      {f.active ? 'attivo' : 'off'}
                                    </span>
                                  </div>
                                  <div className="text-slate-400">
                                    {f._serverName} · {f.parent_domain_name || '—'} · {f.effective_client_name || 'Non associato'}
                                  </div>
                                </div>
                              ))}
                          </div>
                        </div>

                        <div className="bg-slate-950 border border-slate-800 rounded-xl p-3 space-y-2">
                          <div className="text-xs font-semibold text-emerald-300">
                            Utenti SSH / Shell ({aggregatedDetail.shell_users.length})
                          </div>
                          <div className="space-y-1.5 max-h-80 overflow-y-auto">
                            {aggregatedDetail.shell_users
                              .filter((s) =>
                                filterRow(
                                  s.active,
                                  s.effective_client_id,
                                  s._serverName,
                                  s.username,
                                  s.parent_domain_name,
                                  s.effective_client_name,
                                ),
                              )
                              .map((s) => (
                                <div key={`${s._vmId}-${s.id}`} className="p-2 rounded bg-slate-900 border border-slate-800 text-xs">
                                  <div className="flex justify-between">
                                    <span className="font-mono text-white">{s.username}</span>
                                    <span className={s.active ? 'text-emerald-400' : 'text-rose-400'}>
                                      {s.active ? 'attivo' : 'off'}
                                    </span>
                                  </div>
                                  <div className="text-slate-400">
                                    {s._serverName} · {s.parent_domain_name || '—'} ({s.chroot || 'no-chroot'}) ·{' '}
                                    {s.effective_client_name || 'Non associato'}
                                  </div>
                                </div>
                              ))}
                          </div>
                        </div>

                        <div className="bg-slate-950 border border-slate-800 rounded-xl p-3 space-y-2">
                          <div className="text-xs font-semibold text-sky-300 flex items-center gap-1">
                            <KeyRound className="w-3.5 h-3.5" /> Utenti MySQL ({aggregatedDetail.db_users.length})
                          </div>
                          <div className="space-y-1.5 max-h-80 overflow-y-auto">
                            {aggregatedDetail.db_users
                              .filter((u) =>
                                filterRow(true, u.effective_client_id, u._serverName, u.username, u.effective_client_name),
                              )
                              .map((u) => (
                                <div key={`${u._vmId}-${u.id}`} className="p-2 rounded bg-slate-900 border border-slate-800 text-xs">
                                  <div className="font-mono text-white">{u.username}</div>
                                  <div className="text-slate-400">
                                    {u._serverName} · {u.effective_client_name || 'Non associato'}
                                  </div>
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
                            <th className="px-3 py-2">Server</th>
                            <th className="px-3 py-2">Database</th>
                            <th className="px-3 py-2">Utente DB</th>
                            <th className="px-3 py-2">Sito Collegato</th>
                            <th className="px-3 py-2">Quota</th>
                            <th className="px-3 py-2">Stato</th>
                            <th className="px-3 py-2">Cliente Associato</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800">
                          {aggregatedDetail.databases
                            .filter((d) =>
                              filterRow(
                                d.active,
                                d.effective_client_id,
                                d._serverName,
                                d.database_name,
                                d.database_user,
                                d.parent_domain_name,
                                d.effective_client_name,
                              ),
                            )
                            .map((d) => (
                              <tr key={`${d._vmId}-${d.id}`}>
                                <td className="px-3 py-2 text-slate-400 whitespace-nowrap">{d._serverName}</td>
                                <td className="px-3 py-2 font-mono text-white">{d.database_name}</td>
                                <td className="px-3 py-2 font-mono text-slate-300">{d.database_user || '—'}</td>
                                <td className="px-3 py-2 text-slate-400">{d.parent_domain_name || '—'}</td>
                                <td className="px-3 py-2 text-slate-300">{formatMb(d.quota_mb)}</td>
                                <td className="px-3 py-2">
                                  <span className={d.active ? 'text-emerald-400' : 'text-rose-400'}>
                                    {d.active ? 'Attivo' : 'Disattivo'}
                                  </span>
                                </td>
                                <td className="px-3 py-2">
                                  {renderClientSelect(
                                    d.mapped_client_id,
                                    (cid) => handleMapDatabase(d._vmId, d.id, cid),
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
                            Domini Email ({aggregatedDetail.mail_domains.length})
                          </div>
                          <table className="w-full text-xs text-left">
                            <thead className="bg-slate-950 text-slate-400 uppercase">
                              <tr>
                                <th className="px-3 py-2">Server</th>
                                <th className="px-3 py-2">Dominio Email</th>
                                <th className="px-3 py-2">Stato</th>
                                <th className="px-3 py-2">Cliente Associato</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-800">
                              {aggregatedDetail.mail_domains
                                .filter((md) =>
                                  filterRow(
                                    md.active,
                                    md.effective_client_id,
                                    md._serverName,
                                    md.domain,
                                    md.effective_client_name,
                                  ),
                                )
                                .map((md) => (
                                  <tr key={`${md._vmId}-${md.id}`}>
                                    <td className="px-3 py-2 text-slate-400 whitespace-nowrap">{md._serverName}</td>
                                    <td className="px-3 py-2 font-semibold text-white">{md.domain}</td>
                                    <td className="px-3 py-2">
                                      <span className={md.active ? 'text-emerald-400' : 'text-rose-400'}>
                                        {md.active ? 'Attivo' : 'Disattivo'}
                                      </span>
                                    </td>
                                    <td className="px-3 py-2">
                                      {renderClientSelect(
                                        md.mapped_client_id,
                                        (cid) => handleMapMailDomain(md._vmId, md.id, cid),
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
                            Caselle Email ({aggregatedDetail.mailboxes.length})
                          </div>
                          <table className="w-full text-xs text-left">
                            <thead className="bg-slate-950 text-slate-400 uppercase">
                              <tr>
                                <th className="px-3 py-2">Server</th>
                                <th className="px-3 py-2">Email</th>
                                <th className="px-3 py-2">Nome</th>
                                <th className="px-3 py-2">Quota</th>
                                <th className="px-3 py-2">Stato</th>
                                <th className="px-3 py-2">Cliente</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-800">
                              {aggregatedDetail.mailboxes
                                .filter((m) =>
                                  filterRow(
                                    m.active,
                                    m.effective_client_id,
                                    m._serverName,
                                    m.email,
                                    m.name,
                                    m.effective_client_name,
                                  ),
                                )
                                .map((m) => (
                                  <tr key={`${m._vmId}-${m.id}`}>
                                    <td className="px-3 py-2 text-slate-400 whitespace-nowrap">{m._serverName}</td>
                                    <td className="px-3 py-2 font-mono text-white">{m.email}</td>
                                    <td className="px-3 py-2 text-slate-300">{m.name || '—'}</td>
                                    <td className="px-3 py-2 text-slate-300">{formatMb(m.quota_mb)}</td>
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
                      </div>
                    )}

                    {detailTab === 'forwards' && (
                      <table className="w-full text-xs text-left">
                        <thead className="bg-slate-950 text-slate-400 uppercase">
                          <tr>
                            <th className="px-3 py-2">Server</th>
                            <th className="px-3 py-2">Tipo</th>
                            <th className="px-3 py-2">Sorgente</th>
                            <th className="px-3 py-2">Destinazione</th>
                            <th className="px-3 py-2">Stato</th>
                            <th className="px-3 py-2">Cliente</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800">
                          {aggregatedDetail.mail_forwards
                            .filter((fw) =>
                              filterRow(
                                fw.active,
                                fw.effective_client_id,
                                fw._serverName,
                                fw.source,
                                fw.destination,
                                fw.effective_client_name,
                              ),
                            )
                            .map((fw) => (
                              <tr key={`${fw._vmId}-${fw.id}`}>
                                <td className="px-3 py-2 text-slate-400 whitespace-nowrap">{fw._serverName}</td>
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
                    <div className="px-5 py-4 flex flex-wrap items-center justify-between gap-3 hover:bg-slate-800/40 transition">
                      <button
                        onClick={() => setExpandedClients((prev) => ({ ...prev, [key]: !expanded }))}
                        className="flex items-center gap-2.5 text-left cursor-pointer flex-1 min-w-[240px]"
                      >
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
                      </button>

                      <div className="flex flex-wrap items-center gap-2 text-xs">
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
                        <button
                          onClick={() => openReportModal([c])}
                          title="Mostra report cliente"
                          className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-indigo-300 cursor-pointer"
                        >
                          <FileText className="w-3.5 h-3.5" />
                        </button>
                        <button
                          onClick={() => handlePrintReport([c])}
                          title="Stampa report cliente"
                          className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                        >
                          <Printer className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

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
                                      setSelectedServerIds([s.vm_id]);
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

      {/* Report Preview Modal */}
      {showReportModal && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-6xl max-h-[92vh] flex flex-col overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 px-6 py-4 border-b border-slate-800">
              <div>
                <h3 className="text-lg font-semibold text-white">Report Servizi ISPConfig per Cliente</h3>
                <div className="text-xs text-slate-400 mt-0.5">
                  {activeFilterLabels.length > 0
                    ? `Filtri attivi: ${activeFilterLabels.join(' · ')}`
                    : 'Tutti i server e clienti'}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => handlePrintReport(reportTargets ?? undefined)}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white cursor-pointer"
                >
                  <Printer className="w-4 h-4" />
                  Stampa Report
                </button>
                <button
                  onClick={() => setShowReportModal(false)}
                  className="p-1.5 rounded-lg text-slate-400 hover:text-white cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>

            <div className="p-6 overflow-y-auto space-y-4">
              {(() => {
                const list = reportTargets ?? filteredSummaries;
                if (list.length === 0) {
                  return (
                    <div className="p-8 text-center text-sm text-slate-400">
                      Nessun servizio corrispondente ai filtri selezionati.
                    </div>
                  );
                }
                return list.map((c) => (
                  <div
                    key={String(c.client_id ?? 'unassigned')}
                    className="rounded-xl border border-slate-800 bg-slate-950/60 overflow-hidden"
                  >
                    <div className="px-4 py-3 bg-indigo-500/10 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="font-bold text-white text-sm">{c.client_name}</div>
                        <div className="text-xs text-slate-400">
                          {c.total_servers} server · {c.total_panel_users} utenti pannello · {c.total_web_domains}{' '}
                          siti · {c.total_databases} DB · {c.total_ftp_users}/{c.total_shell_users}/{c.total_db_users}{' '}
                          FTP/SSH/MySQL · {c.total_mail_domains} domini mail · {c.total_mailboxes} caselle ·{' '}
                          {c.total_mail_forwards} alias/fwd · Spazio: {formatMb(c.total_used_mb)}
                          {c.total_quota_mb > 0 ? ` / ${formatMb(c.total_quota_mb)}` : ''}
                        </div>
                      </div>
                    </div>
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs text-left">
                        <thead className="bg-slate-950 text-slate-400 uppercase">
                          <tr>
                            <th className="px-3 py-2">Server</th>
                            <th className="px-3 py-2">Utenti Pannello</th>
                            <th className="px-3 py-2">Siti Web</th>
                            <th className="px-3 py-2">FTP / SSH / MySQL</th>
                            <th className="px-3 py-2">Database</th>
                            <th className="px-3 py-2">Email (Domini, Caselle, Alias/Fwd)</th>
                            <th className="px-3 py-2">Spazio</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800">
                          {c.servers.map((s) => (
                            <tr key={s.vm_id}>
                              <td className="px-3 py-2 align-top">
                                <div className="font-semibold text-white">{s.vm_name}</div>
                                <div className="font-mono text-[11px] text-slate-500">
                                  {s.public_ip_address || s.private_ip || '—'}
                                </div>
                              </td>
                              <td className="px-3 py-2 align-top font-mono text-[11px] text-slate-300">
                                {s.panel_users.length ? s.panel_users.join(', ') : '—'}
                              </td>
                              <td className="px-3 py-2 align-top text-slate-300">
                                <div className="font-semibold text-indigo-300">{s.web_domains_count}</div>
                                <div className="font-mono text-[11px]">
                                  {s.web_domains.length ? s.web_domains.join(', ') : '—'}
                                </div>
                              </td>
                              <td className="px-3 py-2 align-top text-[11px] text-slate-300 space-y-0.5">
                                <div>
                                  <span className="text-slate-400">FTP ({s.ftp_users_count}):</span>{' '}
                                  <span className="font-mono">{s.ftp_users.join(', ') || '—'}</span>
                                </div>
                                <div>
                                  <span className="text-slate-400">SSH ({s.shell_users_count}):</span>{' '}
                                  <span className="font-mono">{s.shell_users.join(', ') || '—'}</span>
                                </div>
                                <div>
                                  <span className="text-slate-400">MySQL ({s.db_users_count}):</span>{' '}
                                  <span className="font-mono">{s.db_users.join(', ') || '—'}</span>
                                </div>
                              </td>
                              <td className="px-3 py-2 align-top text-slate-300">
                                <div className="font-semibold text-emerald-300">{s.databases_count}</div>
                                <div className="font-mono text-[11px]">
                                  {s.databases.length ? s.databases.join(', ') : '—'}
                                </div>
                              </td>
                              <td className="px-3 py-2 align-top text-[11px] text-slate-300 space-y-0.5">
                                <div>
                                  <span className="text-slate-400">Domini ({s.mail_domains_count}):</span>{' '}
                                  <span className="font-mono">{s.mail_domains.join(', ') || '—'}</span>
                                </div>
                                <div>
                                  <span className="text-slate-400">Caselle ({s.mailboxes_count}):</span>{' '}
                                  <span className="font-mono">{s.mailboxes.join(', ') || '—'}</span>
                                </div>
                                <div>
                                  <span className="text-slate-400">Alias/Fwd ({s.mail_forwards_count}):</span>{' '}
                                  <span className="font-mono">{s.mail_forwards.join(', ') || '—'}</span>
                                </div>
                              </td>
                              <td className="px-3 py-2 align-top font-mono text-[11px] text-slate-300 whitespace-nowrap">
                                {formatMb(s.web_used_mb + s.db_used_mb + s.mail_used_mb)} /{' '}
                                {formatMb(s.web_quota_mb + s.db_quota_mb + s.mail_quota_mb)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ));
              })()}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
