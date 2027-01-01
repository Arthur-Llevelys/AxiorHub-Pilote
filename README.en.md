<p align="center"><img src="agent/static/axiorhub-icon.png" alt="AxiorHub Pilote" width="96"></p>

<h1 align="center">AxiorHub Pilote</h1>

<p align="center"><strong>The AI execution agent for law firms</strong><br>
Emails, case files, exhibits, deadlines, calendar and draft documents, on your computer, with a local AI or a pseudonymised external AI.</p>

<p align="center">Created by <strong>Timo RAINIO</strong>, member of the Lyon Bar · Licence <a href="LICENSE">AGPL-3.0-or-later</a> · Version 5.6.135</p>

<p align="center"><a href="README.md">Français</a> · <strong>English</strong> · <a href="README.de.md">Deutsch</a> · <a href="README.es.md">Español</a></p>

<p align="center"><a href="https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/v5.6.107/axiorhub-demo-90s.en.mp4"><img src="docs/demo/axiorhub-demo.en.jpg" alt="Watch the demo — 90 seconds" width="720"></a><br>
<a href="https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/v5.6.107/axiorhub-demo-90s.en.mp4"><strong>▶ Watch the demo — 90 seconds</strong></a><br><sub>Fictitious data · synthetic voice · subtitles attached to the release page</sub></p>

<p align="center"><strong>On your computer:</strong> <a href="docs/INSTALLATION-WINDOWS.md">Windows 11</a> · <a href="docs/INSTALLATION-MACOS.md">macOS</a> · <a href="docs/GUIDE-POSTE-10-MINUTES.md">Ubuntu 24.04 (ten minutes, with screenshots)</a> — detailed guides in French</p>

<p align="center">📖 <a href="https://github.com/Arthur-Llevelys/AxiorHub-Pilote/wiki"><strong>Full documentation: the wiki (in French)</strong></a></p>

<p align="center"><img src="docs/captures/en/01-aujourdhui.png" alt="Today: the AxiorHub Pilote cockpit" width="900"></p>

---

AxiorHub Pilote reads the firm's mailbox and case files, understands what comes in and **prepares the work**: draft replies,
draft documents, exhibit lists, deadlines, tasks. Nothing is sent, signed or filed without you. Every output is a draft that
the lawyer reviews, corrects and approves.

**ATTENTION : VERSION EXPERIMENTALE** (experimental version)

The maturity of each function (stable, on trial, experimental) is detailed in **[docs/MATURITE.md](docs/MATURITE.md)** (in French),
taken from the software's register; nothing is presented as stable without proof in the tests.

| | |
|---|---|
| **For whom** | Lawyers practising alone or in small firms, with their associates and assistants. |
| **Where** | On your computer (Windows, macOS, Ubuntu); several computers linked through the local network or Tailscale; a server as an option. |
| **Which AI** | Local (built-in engine or Ollama), external (Anthropic, OpenAI, Mistral…) **pseudonymised**, or both. |
| **What it does not do on its own** | Send an email (only your click on “Send” does, if you have allowed it), sign, file, set a procedural date. |
| **Sources** | Checked as far as possible, never guaranteed: see “[Sources and checks](#sources-and-checks-what-is-verified-what-remains-yours)”. |

## Your computer first, the server as an option

1. **One computer**: a lawyer on their Windows 11, macOS or Ubuntu 24.04 computer. Installed in a few minutes, data on the
   computer, local AI possible. Files and backups without Nextcloud: [docs/POSTE-SANS-NEXTCLOUD.md](docs/POSTE-SANS-NEXTCLOUD.md).
2. **Several linked computers**, without a server: through the firm's **local network**, or through **Tailscale** (or Headscale) to work
   remotely and from a phone, without opening any port on the internet. Signed operations, encrypted channel: [docs/LIAISON-POSTES-5.6.103.md](docs/LIAISON-POSTES-5.6.103.md),
   [docs/ACCES-DISTANCE.md](docs/ACCES-DISTANCE.md).
3. **A server, as an option** (Linux, with Nextcloud), preferably with a service provider who keeps it up to date.

> **Local AI.** Recommended configuration: **32 GB of RAM and an 8 GB graphics card** (NVIDIA, AMD or Intel); AxiorHub
> installs the Gemma 4 26B model on it with one button. Without a graphics card, it offers a lighter model (Gemma 4 E2B), noticeably
> slower. Which model for which computer: [docs/CHOIX-MODELE-IA.md](docs/CHOIX-MODELE-IA.md).

> **Security, plainly.** A badly maintained server is sometimes worse than a SaaS. If you have no service provider, or not the skills
> to update and secure a Linux server, choose the workstation version.

## What the agent does

| | |
|---|---|
| **Today** | An input box (“Prepare the reply to opposing counsel on the procedural timetable”), the drafts **To review**, what the agent is doing, the day ahead, the morning briefing (written or read aloud), legal watch. |
| **Review and approve** | Each draft opens with its sources and its “TO COMPLETE” points: approve, ignore, open in the editor, or ask for a new version in one sentence. |
| **Emails** | Sorting, linking to the right case file, draft replies saved in your Drafts (IMAP), full mail client; sending disabled by default, always confirmed. |
| **Documents** | Submissions, writs, letters, formal notices, memos, contracts, from the documents in the case file and the firm's templates; new versions without overwriting the original. |
| **Exhibits** | Order, titles, numbering, stamp, exhibit list, single PDF, splitting for e-Barreau; locally, without AI. |
| **Deadlines and calendar** | Dates found in documents, time limits calculated by deterministic rules (never by the AI), proposed “to be confirmed”; Nextcloud, CalDAV and Google calendars. |
| **Case files** | Sourced working summary, chronology, facts to approve, search across the whole firm, conflicts of interest. |
| **Case conduct** | One plan per case, prepared step by step; you approve, correct or refuse from a single “To decide” list. On trial, for French commercial unpaid invoices. |
| **Research and checks** | Traced legal research on official sources, checking of the references in a document (checked, identified, to verify, abnormal). |
| **Firm style** | Your writing habits proposed, applied only after approval. |
| **Pseudonymised external AI** | Names, companies, addresses and numbers replaced by markers before anything is sent; the preview shows what would leave. |

The details of each function are in the software's **user guide** and in [docs/](docs/) (in French). Accounts and roles:
[docs/COMPTES-ET-ROLES.md](docs/COMPTES-ET-ROLES.md).

<table>
<tr><td><img src="docs/captures/en/07-pilote.png" alt="The Pilot: one instruction, one expected result" width="440"></td>
<td><img src="docs/captures/en/02-dossiers.png" alt="The firm's case files" width="440"></td></tr>
<tr><td><img src="docs/captures/en/03-agenda.png" alt="Calendar and tasks" width="440"></td>
<td><img src="docs/captures/en/04-corporate.png" alt="Corporate: corporate secretarial work" width="440"></td></tr>
<tr><td><img src="docs/captures/en/09-ia-externe.png" alt="Settings › Artificial intelligence: local models, routing, pseudonymised external AI" width="440"></td>
<td><img src="docs/captures/en/08-mode-sombre.png" alt="Dark mode" width="440"></td></tr>
</table>

## Public evidence

- **Measured reliability**: out of twenty new fictitious matters, each handled once by the local AI Muse, **8 contain no serious error** (1 January 2027).
  The 90% target is not met: every document must be reviewed. Errors by cause, method and reservations (in French): [docs/MESURE-FIABILITE-5.6.135.md](docs/MESURE-FIABILITE-5.6.135.md).
- **Maturity, function by function**: [docs/MATURITE.md](docs/MATURITE.md).
- **Public benchmark**: fictitious cases, method, scoring and commands to measure the local models yourself: [docs/BANC-PUBLIC.md](docs/BANC-PUBLIC.md).
  No score is announced there before it has been measured.
- **Security**: what leaves the computer, release signatures, checks on each delivery: [docs/SECURITE.md](docs/SECURITE.md);
  reporting a vulnerability: [SECURITY.md](SECURITY.md).

## Sources and checks: what is verified, what remains yours

AxiorHub reduces the risk of error; it does not eliminate it. An AI model can be wrong, summarise inaccurately or attribute a sentence
to the wrong document.

- **Checked**: every fact, date or amount taken from a document cites its extract (“documented” only if it appears there, otherwise “to
  verify”); a decision is only called verified after being read on the enabled official source; the references in a document are
  checked as at the relevant date; every figure in the spoken summary is compared with the written briefing.
- **Limits**: the match of an extract is textual; a badly scanned document can distort an extract; the meaning, scope and currency of a
  rule are not guaranteed; translations are not reviewed by a legal translator.
- **What remains yours**: open the official source before any citation, review each draft before approving it, deal with every item
  marked “to verify”. No AxiorHub output replaces your professional review.

## Privacy first

- **One installation = one firm.** Data stays with you (computer, mailbox, Nextcloud if any).
- **Local AI by default.** An external AI is only enabled with your explicit consent, and all text that leaves is pseudonymised.
- **No data is sent to the author of the software.** No telemetry.
- The screenshots in this document use **fictitious data** only.

Details: [docs/CONFIDENTIALITE.md](docs/CONFIDENTIALITE.md).

## Installation

| Version | For | Access | Detailed guide (in French) |
|---|---|---|---|
| **Windows 11 workstation** | one lawyer on their computer | this computer, then the linked computers | [docs/INSTALLATION-WINDOWS.md](docs/INSTALLATION-WINDOWS.md) |
| **macOS workstation** (12 or later, Apple Silicon or Intel) | one lawyer on their Mac | this Mac, then the linked computers | [docs/INSTALLATION-MACOS.md](docs/INSTALLATION-MACOS.md) |
| **Ubuntu 24.04 workstation** | one lawyer on their computer | this computer, then the linked computers | [docs/GUIDE-POSTE-10-MINUTES.md](docs/GUIDE-POSTE-10-MINUTES.md) |
| **Linux server** (Ubuntu 24.04 LTS, Debian 12) — option, with a service provider | the firm, all its computers, the Nextcloud app | HTTPS, from every computer | below, [turnkey VPS](docs/INSTALLATION-VPS.md), [existing server](docs/INSTALLATION-SERVEUR.md), [Docker](DOCKER-INSTALLATION.md) |
| **Nextcloud ExApp** (development 0.1, tests only) | engine installed from the Nextcloud App Store | Nextcloud accounts | [AxiorHub-Pilote-ExApp](https://github.com/Arthur-Llevelys/AxiorHub-Pilote-ExApp) |

### 1. Server version (Linux) — with a service provider

Option for the firm that wants HTTPS access from all its computers and the Nextcloud app. Requirements: Ubuntu 24.04 LTS or
Debian 12 (64-bit), `sudo` access, at least 8 GB of memory without local AI, 80 GB of disk, a domain name with HTTPS, the firm's
mailbox (IMAP, SMTP) and Nextcloud.

```bash
sudo git clone --branch v5.6.135 https://github.com/Arthur-Llevelys/AxiorHub-Pilote.git /opt/axiorhub-src
cd /opt/axiorhub-src && sudo python3 scripts/build-release.py /tmp/axiorhub-mail-agent-5.6.135.tar.gz
cd /tmp && tar -xzf axiorhub-mail-agent-5.6.135.tar.gz && cd axiorhub-mail-agent-5.6.135
sudo bash install.sh                                              # code in /opt/axiorhub-mail-agent, settings in /etc/axiorhub-mail-agent
sudo axiorhub-mail configure && sudo axiorhub-mail doctor
sudo python3 /opt/axiorhub-mail-agent/current/install-interface.py   # published under the existing HTTPS name
```

Alternative: the Debian package `axiorhub-pilote_5.6.135_all.deb`. If an update fails, the previous version stays active
(`sudo python3 upgrade.py --rollback`). Brand-new full server (Nextcloud, Roundcube, OnlyOffice, HTTPS): see below.

### 2. Windows 11 workstation

1. Download `AxiorHub-Pilote-Setup-5.6.135.exe` and its `.sha256` from the *Releases* page.
2. Check the checksum: `Get-FileHash .\AxiorHub-Pilote-Setup-5.6.135.exe -Algorithm SHA256`.
3. Run the installer (no administrator rights needed), then open **AxiorHub Pilote** from the Start menu.

Requirements, SmartScreen, data and updates: [docs/INSTALLATION-WINDOWS.md](docs/INSTALLATION-WINDOWS.md). On a Mac:
[docs/INSTALLATION-MACOS.md](docs/INSTALLATION-MACOS.md).

### 3. Ubuntu 24.04 workstation

```bash
sha256sum -c axiorhub-pilote-poste_5.6.135_amd64.deb.sha256
sudo apt install ./axiorhub-pilote-poste_5.6.135_amd64.deb
```

Start **AxiorHub Pilote** from the applications menu; local password: `axiorhub-pilote --print-password`. A workstation version only
listens on its own computer (`http://127.0.0.1:8769`); for the other computers, link them (local network or Tailscale).

### 4. First settings (all versions)

The **Setup guide** (Settings › Setup guide) takes you one screen at a time; nothing is sent or written to the mailbox during the
guide. Then **Settings › Connections**: folders, artificial intelligence, mail and calendars, each with its own test button. Start in
**observation** mode, switch to **drafts** mode after a few days, then enable the automations one by one.

<p align="center"><img src="docs/captures/en/06-guide-installation.png" alt="Setup guide, step 1: your functions" width="440">
&nbsp;<img src="docs/captures/en/05-parametres.png" alt="Settings › Connections" width="440"></p>

### 5. Nextcloud app “AxiorHub Pilote”

The [Nextcloud app](https://github.com/Arthur-Llevelys/AxiorHub-Pilote-Nextcloud) shows AxiorHub inside Nextcloud. It requires the
**server version**; the workstation version is self-sufficient (on its own or linked to the other computers).

### Full installation on a VPS (server, option)

AxiorHub Pilote, Nextcloud, Roundcube, OnlyOffice, Apache and Let's Encrypt HTTPS in one go, in about an hour:

1. rent a VPS (Debian 12 or Ubuntu 24.04, data centre in the European Union);
2. create four DNS names pointing to its address: `agent.`, `cloud.`, `webmail.`, `office.` + your domain;
3. run `sudo bash deploy/vps/install-vps.sh` from `/opt/axiorhub-src`: it generates the passwords, obtains the certificates and
   configures Nextcloud;
4. create the first administrator at `https://agent.your-domain/signup` with the private first sign-up code;
5. schedule the encrypted backup off the server (`deploy/vps/backup.sh`) and test a restore.

Step by step, `.env` file, updates and common problems: [docs/INSTALLATION-VPS.md](docs/INSTALLATION-VPS.md); full walkthrough (DNS, detailed `.env`, twelve steps): [docs/INSTALLATION-VPS-PAS-A-PAS.md](docs/INSTALLATION-VPS-PAS-A-PAS.md).

## Guarantees and continuity

- **Core enabled by default**: mail, case files, drafting, calendar and deadlines; everything else is enabled when you need it, with its
  maturity shown. The software is never the only source for your deadlines.
- **Continuity** (if the project stops, full export, signing of updates): [CONTINUITE.md](CONTINUITE.md).
- **Compliance** (GDPR, professional secrecy, Quebec Law 25), to be adapted by the firm: [docs/CONFORMITE-CABINET.md](docs/CONFORMITE-CABINET.md).
- **Measured adoption and testers**: [docs/PROTOCOLE-ADOPTION.md](docs/PROTOCOLE-ADOPTION.md), [docs/TESTEURS-PACKS.md](docs/TESTEURS-PACKS.md).
- **The firm's tools** (Word, Outlook, e-Barreau, Portalis): [docs/INTEGRATIONS-OUTILS.md](docs/INTEGRATIONS-OUTILS.md).
- **Business model**: the software stays free and open source. Installation, support and hosting can be entrusted to named service
  providers, or to the author as an ancillary activity; terms on request.

Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Development

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -q
python3 scripts/privacy-scan.py
python3 scripts/build-release.py dist/axiorhub-mail-agent-5.6.135.tar.gz
python3 scripts/build-deb.py dist/axiorhub-pilote-poste_5.6.135_amd64.deb --archive dist/axiorhub-mail-agent-5.6.135.tar.gz --variant poste
python scripts/build-windows.py dist/windows   # on Windows, after pip install -r scripts/windows-requirements.txt
```

Python 3.11 or later, standard library for the core, Waitress for the web server; Poppler, Tesseract and LibreOffice for PDFs, OCR
and documents. Contributing: [CONTRIBUTING.md](CONTRIBUTING.md) · Security: [SECURITY.md](SECURITY.md) · History:
[CHANGELOG.md](CHANGELOG.md).

## Licence and attribution

The code is distributed under the **GNU Affero General Public License v3.0 or later**. You may use, study, modify and
redistribute it; if you offer a modified version to users over a network, you must give them access to its source code.

Additional condition (section 7 b of the AGPL): any modified or redistributed version keeps the notice
**"AxiorHub Pilote — créé par Timo RAINIO"** in the `NOTICE` file, the "About" page and the menu footer.

The AxiorHub Pilote name and logo are not covered by the AGPL: see [TRADEMARKS.md](TRADEMARKS.md) and
[LOGO-LICENSE.md](LOGO-LICENSE.md). A modified version must carry its own name.

> AxiorHub Pilote is a preparation tool. It replaces neither the lawyer's judgement nor their responsibility: every output
> must be reviewed before sending, signing, filing or communicating it to a third party.
