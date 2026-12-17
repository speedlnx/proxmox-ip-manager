# Proxmox & MikroTik IP Manager

Applicazione web per la gestione centralizzata di VM e container LXC su Proxmox VE, rubrica clienti sincronizzata da Fatture in Cloud e assegnazione di classi di IP pubblici su router MikroTik via API.

## Stack Tecnologico
- **Backend**: FastAPI, SQLAlchemy, Pydantic v2, HTTPX, `routeros-api`, SQLite (configurabile su PostgreSQL via `DATABASE_URL`)
- **Frontend**: React 19, TypeScript, Vite, Tailwind CSS v4, Lucide Icons
- **Container**: Docker multi-stage (immagine unica con FastAPI che serve API e build statica React)

## Funzionalità Principali
- **Sincronizzazione Proxmox VE**: importa automaticamente VM (QEMU) e container (LXC) via API Token, rilevando l'IP privato quando disponibile e consentendo l'inserimento manuale in caso contrario.
- **Gestione & Clienti Fatture in Cloud**: distingue macchine a gestione diretta da macchine di clienti, con rubrica clienti sincronizzata via API v2 da Fatture in Cloud e rilevamento automatico del `Company ID` dal token.
- **Tipologia Servizio**: associa a ogni VM/LXC il servizio erogato (`Software cliente`, `Server web e mail`, `Server web`, `Mailserver`, ecc., personalizzabile).
- **Classi IP Pubblici & MikroTik**: gestione subnet CIDR con conteggio immediato di IP liberi/assegnati/riservati. Supporta sia l'API binaria RouterOS (`8728`/`8729`) sia la REST API v7+, con connessione SSL/TLS e opzione per accettare certificati autofirmati. L'assegnazione di un IP pubblico a una VM/LXC esegue automaticamente su MikroTik:
  1. Inserimento in `/ip/address` con `network` e `interface` della classe configurata.
  2. Inserimento di due regole `netmap` in `/ip/firewall/nat` (`dstnat` in ingresso e `srcnat` in uscita verso l'IP privato).
- **Stampa Riepilogativa**: esporta una scheda di stampa A4 orizzontale delle VM/LXC attive (rispettando i filtri applicati) con risorse, cliente/gestione, servizio, IP privato, IP pubblico, stato MikroTik e note.
- **Archiviazione Automatica**: quando una VM o un LXC viene eliminato da Proxmox (o archiviato manualmente), i suoi dati storici vengono conservati nell'Archivio e l'IP pubblico viene rilasciato (con rimozione delle regole su MikroTik) tornando immediatamente disponibile.
- **Router Clienti (MikroTik & Ubiquiti)**: censimento dei router dei clienti con collegamento alla rubrica, lettura automatica delle configurazioni MikroTik via RouterOS API/REST, salvataggio locale versionato (DB + file `.rsc` su disco in `./data/router_backups`), rilevamento modifiche (unified diff) su richiesta, tramite scheduler periodico configurabile o trigger API/webhook.
- **Gestione Server ISPConfig**: per tutte le VM/LXC con tipologia di servizio `ISPConfig`, collegamento via JSON Remote API (`/remote/json.php`) per sincronizzare utenti pannello, siti web, utenti FTP/SSH/MySQL, database, domini/caselle email, alias/forward e statistiche spazio disco/quota, con associazione ai clienti a due livelli (utente pannello o singolo dominio/servizio) e riepilogo aggregato per cliente su tutti i server.
- **Backup & Ripristino Completo**: esportazione e restore atomico in formato JSON di tutti i dati dell'applicazione (VM/LXC, IP pubblici, subnet, clienti, router clienti e backup configurazioni, dati e associazioni ISPConfig, tipologie servizio, impostazioni e registro operazioni).

## Avvio con Docker (Container Unico)

```bash
docker compose up -d --build
```

L'applicazione sarà disponibile su `http://localhost:8000` con persistenza del database SQLite nella directory `./data` (`restart: unless-stopped`).

## Avvio in Locale (Sviluppo)

### 1. Backend (FastAPI)
```bash
cd backend
cp .env.example .env   # opzionale, le credenziali possono essere inserite anche dalla UI
.venv/bin/uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (React + Vite)
```bash
cd frontend
npm run dev
```
Apri `http://localhost:5173` nel browser.

### 3. Test Backend
```bash
cd backend
.venv/bin/pytest
```
