<p align="center"><img src="agent/static/axiorhub-icon.png" alt="AxiorHub Pilote" width="96"></p>

<h1 align="center">AxiorHub Pilote</h1>

<p align="center"><strong>Der KI-Ausführungsagent für die Anwaltskanzlei</strong><br>
E-Mails, Akten, Anlagen, Fristen, Kalender und Schriftsatzentwürfe, auf Ihrem Computer, mit lokaler KI oder pseudonymisierter externer KI.</p>

<p align="center">Erstellt von <strong>Timo RAINIO</strong>, Rechtsanwalt (Barreau de Lyon) · Lizenz <a href="LICENSE">AGPL-3.0-or-later</a> · Version 5.6.135</p>

<p align="center"><a href="README.md">Français</a> · <a href="README.en.md">English</a> · <strong>Deutsch</strong> · <a href="README.es.md">Español</a></p>

<p align="center"><a href="https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/v5.6.107/axiorhub-demo-90s.de.mp4"><img src="docs/demo/axiorhub-demo.de.jpg" alt="Demo ansehen — 90 Sekunden" width="720"></a><br>
<a href="https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/v5.6.107/axiorhub-demo-90s.de.mp4"><strong>▶ Demo ansehen — 90 Sekunden</strong></a><br><sub>Fiktive Daten · synthetische Stimme · Untertitel auf der Release-Seite</sub></p>

<p align="center"><strong>Auf Ihrem Computer:</strong> <a href="docs/INSTALLATION-WINDOWS.md">Windows 11</a> · <a href="docs/INSTALLATION-MACOS.md">macOS</a> · <a href="docs/GUIDE-POSTE-10-MINUTES.md">Ubuntu 24.04 (zehn Minuten, mit Bildschirmfotos)</a> — ausführliche Anleitungen auf Französisch</p>

<p align="center">📖 <a href="https://github.com/Arthur-Llevelys/AxiorHub-Pilote/wiki"><strong>Vollständige Dokumentation: das Wiki (auf Französisch)</strong></a></p>

<p align="center"><img src="docs/captures/de/01-aujourdhui.png" alt="Heute: das Cockpit von AxiorHub Pilote" width="900"></p>

---

AxiorHub Pilote liest das Postfach und die Akten der Kanzlei, versteht, was eingeht, und **bereitet die Arbeit vor**: Antwortentwürfe,
Schriftsatzentwürfe, Anlagenverzeichnisse, Fristen, Aufgaben. Ohne Sie wird nichts versendet, unterschrieben oder eingereicht. Jedes
Ergebnis ist ein Entwurf, den der Rechtsanwalt prüft, korrigiert und freigibt.

**ATTENTION : VERSION EXPERIMENTALE** (experimentelle Version)

Der Reifegrad jeder Funktion (stabil, in Erprobung, experimentell) ist in **[docs/MATURITE.md](docs/MATURITE.md)** (auf Französisch)
beschrieben, entnommen dem Register der Software; nichts wird ohne Nachweis in den Tests als stabil angekündigt.

| | |
|---|---|
| **Für wen** | Einzelanwälte und kleine Kanzleien, mit ihren Mitarbeitern und Assistenzkräften. |
| **Wo** | Auf Ihrem Computer (Windows, macOS, Ubuntu); mehrere Computer, verbunden über das lokale Netz oder Tailscale; ein Server als Option. |
| **Mit welcher KI** | Lokal (integrierte Engine oder Ollama), extern (Anthropic, OpenAI, Mistral…) **pseudonymisiert**, oder beides. |
| **Was es nicht von selbst tut** | Eine E-Mail senden (nur Ihr Klick auf „Senden“ tut das, sofern Sie es erlaubt haben), unterschreiben, einreichen, ein Verfahrensdatum festlegen. |
| **Quellen** | Soweit möglich geprüft, nie garantiert: siehe „[Quellen und Kontrollen](#quellen-und-kontrollen-was-geprüft-wird-was-bei-ihnen-bleibt)“. |

## Zuerst Ihr Computer, der Server als Option

1. **Ein Computer**: ein Rechtsanwalt an seinem Computer mit Windows 11, macOS oder Ubuntu 24.04. Installation in wenigen Minuten,
   Daten auf dem Computer, lokale KI möglich. Dateien und Sicherungen ohne Nextcloud: [docs/POSTE-SANS-NEXTCLOUD.md](docs/POSTE-SANS-NEXTCLOUD.md).
2. **Mehrere verbundene Computer**, ohne Server: über das **lokale Netz** der Kanzlei oder über **Tailscale** (oder Headscale), um
   von unterwegs und vom Telefon aus zu arbeiten, ohne einen Port im Internet zu öffnen. Signierte Vorgänge, verschlüsselter Kanal:
   [docs/LIAISON-POSTES-5.6.103.md](docs/LIAISON-POSTES-5.6.103.md), [docs/ACCES-DISTANCE.md](docs/ACCES-DISTANCE.md).
3. **Ein Server, als Option** (Linux, mit Nextcloud), möglichst mit einem Dienstleister, der ihn aktuell hält.

> **Lokale KI.** Empfohlene Ausstattung: **32 GB Arbeitsspeicher und eine Grafikkarte mit 8 GB** (NVIDIA, AMD oder Intel); AxiorHub
> installiert darauf mit einem Klick das Modell Gemma 4 26B. Ohne Grafikkarte schlägt es ein leichteres Modell vor (Gemma 4 E2B),
> deutlich langsamer. Welches Modell für welchen Computer: [docs/CHOIX-MODELE-IA.md](docs/CHOIX-MODELE-IA.md).

> **Sicherheit, offen gesagt.** Ein schlecht gewarteter Server ist manchmal schlimmer als ein SaaS. Ohne Dienstleister oder ohne die
> Kenntnisse, einen Linux-Server zu aktualisieren und abzusichern, wählen Sie die Arbeitsplatzversion.

## Was der Agent tut

| | |
|---|---|
| **Heute** | Ein Eingabefeld („Bereite die Antwort an den Kollegen zum Verfahrenskalender vor“), die Entwürfe **Zu prüfen**, was der Agent tut, der Tag, das Morgen-Briefing (geschrieben oder vorgelesen), die Rechtsbeobachtung. |
| **Prüfen und freigeben** | Jeder Entwurf öffnet sich mit seinen Quellen und seinen Punkten „ZU ERGÄNZEN“: freigeben, ignorieren, im Editor öffnen oder in einem Satz eine neue Fassung verlangen. |
| **E-Mails** | Sortierung, Zuordnung zur richtigen Akte, Antwortentwürfe in Ihren Entwürfen (IMAP), vollständiges Postfach; Versand standardmäßig deaktiviert, stets bestätigt. |
| **Dokumente** | Schriftsätze, Klagen, Schreiben, Mahnungen, Vermerke, Verträge, aus den Unterlagen der Akte und den Vorlagen der Kanzlei; neue Fassungen, ohne das Original zu überschreiben. |
| **Anlagen** | Reihenfolge, Bezeichnungen, Nummerierung, Stempel, Anlagenverzeichnis, ein einziges PDF, Aufteilung für e-Barreau; lokal, ohne KI. |
| **Fristen und Kalender** | In den Schriftstücken erkannte Daten, Fristen nach deterministischen Regeln berechnet (nie durch die KI), „zu bestätigen“ vorgeschlagen; Kalender von Nextcloud, CalDAV, Google. |
| **Akten** | Belegte Arbeitsübersicht, Chronologie, freizugebende Tatsachen, Suche in der ganzen Kanzlei, Interessenkonflikte. |
| **Aktenführung** | Ein Plan je Akte, Schritt für Schritt vorbereitet; Sie bestätigen, korrigieren oder lehnen in einer einzigen Entscheidungsliste ab. In Erprobung, für offene Handelsforderungen nach französischem Recht. |
| **Recherche und Kontrolle** | Nachvollziehbare juristische Recherche in amtlichen Quellen, Kontrolle der Fundstellen eines Schriftstücks (geprüft, identifiziert, zu prüfen, auffällig). |
| **Kanzleistil** | Ihre Schreibgewohnheiten werden vorgeschlagen und erst nach Freigabe angewandt. |
| **Pseudonymisierte externe KI** | Namen, Gesellschaften, Adressen und Nummern werden vor jedem Versand durch Platzhalter ersetzt; die Vorschau zeigt, was gesendet würde. |

Die Einzelheiten jeder Funktion stehen im **Benutzerhandbuch** der Software und in [docs/](docs/) (auf Französisch). Konten und Rollen:
[docs/COMPTES-ET-ROLES.md](docs/COMPTES-ET-ROLES.md).

<table>
<tr><td><img src="docs/captures/de/07-pilote.png" alt="Der Pilot: eine Anweisung, ein erwartetes Ergebnis" width="440"></td>
<td><img src="docs/captures/de/02-dossiers.png" alt="Die Akten der Kanzlei" width="440"></td></tr>
<tr><td><img src="docs/captures/de/03-agenda.png" alt="Kalender und Aufgaben" width="440"></td>
<td><img src="docs/captures/de/04-corporate.png" alt="Corporate: Gesellschaftssekretariat" width="440"></td></tr>
<tr><td><img src="docs/captures/de/09-ia-externe.png" alt="Einstellungen › Künstliche Intelligenz: lokale Modelle, Routing, pseudonymisierte externe KI" width="440"></td>
<td><img src="docs/captures/de/08-mode-sombre.png" alt="Dunkler Modus" width="440"></td></tr>
</table>

## Öffentliche Nachweise

- **Gemessene Zuverlässigkeit**: Von zwanzig neuen fiktiven Akten, die die lokale KI Muse je einmal bearbeitet hat, sind **8 ohne schweren Fehler** (1. Januar 2027).
  Das Ziel von 90 % ist nicht erreicht: Jedes Schriftstück muss geprüft werden. Fehler nach Ursache, Methode und Vorbehalte (auf Französisch): [docs/MESURE-FIABILITE-5.6.135.md](docs/MESURE-FIABILITE-5.6.135.md).
- **Reifegrad, Funktion für Funktion**: [docs/MATURITE.md](docs/MATURITE.md).
- **Öffentlicher Prüfstand**: fiktive Fälle, Methode, Bewertung und Befehle, um die lokalen Modelle selbst zu messen: [docs/BANC-PUBLIC.md](docs/BANC-PUBLIC.md).
  Dort wird kein Ergebnis angekündigt, bevor es gemessen wurde.
- **Sicherheit**: was den Computer verlässt, Signaturen der Versionen, Kontrollen jeder Auslieferung: [docs/SECURITE.md](docs/SECURITE.md);
  eine Sicherheitslücke melden: [SECURITY.md](SECURITY.md).

## Quellen und Kontrollen: was geprüft wird, was bei Ihnen bleibt

AxiorHub verringert das Fehlerrisiko; es beseitigt es nicht. Ein KI-Modell kann sich irren, falsch zusammenfassen oder einen Satz dem
falschen Dokument zuschreiben.

- **Geprüft**: jede Tatsache, jedes Datum und jeder Betrag aus einem Dokument zitiert seinen Auszug („belegt“ nur, wenn er dort steht,
  sonst „zu prüfen“); eine Entscheidung gilt erst nach Lektüre in der aktivierten amtlichen Quelle als geprüft; die Fundstellen eines
  Schriftstücks werden zum maßgeblichen Datum kontrolliert; jede Zahl der gesprochenen Zusammenfassung wird mit dem schriftlichen Briefing
  verglichen.
- **Grenzen**: die Übereinstimmung eines Auszugs ist textuell; ein schlecht gescanntes Dokument kann einen Auszug verfälschen; Sinn,
  Tragweite und Aktualität einer Regel sind nicht garantiert; die Übersetzungen werden nicht von einem juristischen Übersetzer geprüft.
- **Was bei Ihnen bleibt**: vor jedem Zitat die amtliche Quelle öffnen, jeden Entwurf vor der Freigabe prüfen, jedes Element „zu prüfen“
  bearbeiten. Kein Ergebnis von AxiorHub ersetzt Ihre berufliche Kontrolle.

## Vertraulichkeit zuerst

- **Eine Installation = eine Kanzlei.** Die Daten bleiben bei Ihnen (Computer, Postfach, gegebenenfalls Nextcloud).
- **Standardmäßig lokale KI.** Eine externe KI wird nur mit Ihrer ausdrücklichen Zustimmung aktiviert, und jeder ausgehende Text ist pseudonymisiert.
- **Keine Daten werden an den Autor der Software übermittelt.** Keine Telemetrie.
- Die Bildschirmfotos dieses Dokuments verwenden nur **fiktive Daten**.

Einzelheiten: [docs/CONFIDENTIALITE.md](docs/CONFIDENTIALITE.md).

## Installation

| Version | Wofür | Zugriff | Ausführliche Anleitung (auf Französisch) |
|---|---|---|---|
| **Arbeitsplatz Windows 11** | ein Rechtsanwalt an seinem Computer | dieser Computer, dann die verbundenen Computer | [docs/INSTALLATION-WINDOWS.md](docs/INSTALLATION-WINDOWS.md) |
| **Arbeitsplatz macOS** (12 oder neuer, Apple Silicon oder Intel) | ein Rechtsanwalt an seinem Mac | dieser Mac, dann die verbundenen Computer | [docs/INSTALLATION-MACOS.md](docs/INSTALLATION-MACOS.md) |
| **Arbeitsplatz Ubuntu 24.04** | ein Rechtsanwalt an seinem Computer | dieser Computer, dann die verbundenen Computer | [docs/GUIDE-POSTE-10-MINUTES.md](docs/GUIDE-POSTE-10-MINUTES.md) |
| **Linux-Server** (Ubuntu 24.04 LTS, Debian 12) — Option, mit einem Dienstleister | die Kanzlei, alle ihre Computer, die Nextcloud-App | HTTPS, von allen Computern | unten, [schlüsselfertiger VPS](docs/INSTALLATION-VPS.md), [vorhandener Server](docs/INSTALLATION-SERVEUR.md), [Docker](DOCKER-INSTALLATION.md) |
| **Nextcloud-ExApp** (Entwicklung 0.1, nur Tests) | Engine aus dem Nextcloud App Store installiert | Nextcloud-Konten | [AxiorHub-Pilote-ExApp](https://github.com/Arthur-Llevelys/AxiorHub-Pilote-ExApp) |

### 1. Serverversion (Linux) — mit einem Dienstleister

Option für die Kanzlei, die HTTPS-Zugriff von allen ihren Computern und die Nextcloud-App wünscht. Voraussetzungen: Ubuntu 24.04 LTS
oder Debian 12 (64 Bit), `sudo`-Zugang, mindestens 8 GB Arbeitsspeicher ohne lokale KI, 80 GB Festplatte, ein Domainname mit HTTPS,
das Postfach der Kanzlei (IMAP, SMTP) und Nextcloud.

```bash
sudo git clone --branch v5.6.135 https://github.com/Arthur-Llevelys/AxiorHub-Pilote.git /opt/axiorhub-src
cd /opt/axiorhub-src && sudo python3 scripts/build-release.py /tmp/axiorhub-mail-agent-5.6.135.tar.gz
cd /tmp && tar -xzf axiorhub-mail-agent-5.6.135.tar.gz && cd axiorhub-mail-agent-5.6.135
sudo bash install.sh                                              # Code in /opt/axiorhub-mail-agent, Einstellungen in /etc/axiorhub-mail-agent
sudo axiorhub-mail configure && sudo axiorhub-mail doctor
sudo python3 /opt/axiorhub-mail-agent/current/install-interface.py   # Veröffentlichung unter dem vorhandenen HTTPS-Namen
```

Alternative: Debian-Paket `axiorhub-pilote_5.6.135_all.deb`. Schlägt eine Aktualisierung fehl, bleibt die vorherige Version aktiv
(`sudo python3 upgrade.py --rollback`). Neuer vollständiger Server (Nextcloud, Roundcube, OnlyOffice, HTTPS): siehe unten.

### 2. Arbeitsplatz Windows 11

1. Laden Sie `AxiorHub-Pilote-Setup-5.6.135.exe` und die zugehörige `.sha256` von der Versionsseite (*Releases*) herunter.
2. Prüfen Sie die Prüfsumme: `Get-FileHash .\AxiorHub-Pilote-Setup-5.6.135.exe -Algorithm SHA256`.
3. Starten Sie das Installationsprogramm (ohne Administratorrechte), dann **AxiorHub Pilote** aus dem Startmenü.

Voraussetzungen, SmartScreen, Daten und Aktualisierung: [docs/INSTALLATION-WINDOWS.md](docs/INSTALLATION-WINDOWS.md). Auf dem Mac:
[docs/INSTALLATION-MACOS.md](docs/INSTALLATION-MACOS.md).

### 3. Arbeitsplatz Ubuntu 24.04

```bash
sha256sum -c axiorhub-pilote-poste_5.6.135_amd64.deb.sha256
sudo apt install ./axiorhub-pilote-poste_5.6.135_amd64.deb
```

Starten Sie **AxiorHub Pilote** aus dem Anwendungsmenü; lokales Passwort: `axiorhub-pilote --print-password`. Eine Arbeitsplatzversion
lauscht nur auf ihrem eigenen Computer (`http://127.0.0.1:8769`); die anderen Computer verbinden Sie (lokales Netz oder Tailscale).

### 4. Erste Einstellungen (alle Versionen)

Die **Installationsanleitung** (Einstellungen › Installationsanleitung) führt Sie Bildschirm für Bildschirm; während der Anleitung wird
nichts gesendet und nichts ins Postfach geschrieben. Dann **Einstellungen › Verbindungen**: Ordner, künstliche Intelligenz, Postfach
und Kalender, jeweils mit eigenem Testknopf. Beginnen Sie im Modus **Beobachtung**, wechseln Sie nach einigen Tagen in den Modus
**Entwürfe** und aktivieren Sie dann die Automatismen einzeln.

<p align="center"><img src="docs/captures/de/06-guide-installation.png" alt="Installationsanleitung, Schritt 1: Ihre Funktionen" width="440">
&nbsp;<img src="docs/captures/de/05-parametres.png" alt="Einstellungen › Verbindungen" width="440"></p>

### 5. Nextcloud-App „AxiorHub Pilote“

Die [Nextcloud-App](https://github.com/Arthur-Llevelys/AxiorHub-Pilote-Nextcloud) zeigt AxiorHub in Nextcloud an. Sie erfordert die
**Serverversion**; die Arbeitsplatzversion genügt sich selbst (allein oder mit den anderen Computern verbunden).

### Vollständige Installation auf einem VPS (Server, Option)

AxiorHub Pilote, Nextcloud, Roundcube, OnlyOffice, Apache und HTTPS mit Let's Encrypt in einem Durchgang, in etwa einer Stunde:

1. einen VPS mieten (Debian 12 oder Ubuntu 24.04, Rechenzentrum in der Europäischen Union);
2. vier DNS-Namen auf seine Adresse anlegen: `agent.`, `cloud.`, `webmail.`, `office.` + Ihre Domain;
3. `sudo bash deploy/vps/install-vps.sh` aus `/opt/axiorhub-src` starten: es erzeugt die Passwörter, holt die Zertifikate und richtet
   Nextcloud ein;
4. den ersten Administrator unter `https://agent.ihre-domain/signup` mit dem privaten Code für die erste Registrierung anlegen;
5. die verschlüsselte Sicherung außerhalb des Servers planen (`deploy/vps/backup.sh`) und eine Wiederherstellung testen.

Schritt für Schritt, Datei `.env`, Aktualisierungen und häufige Probleme: [docs/INSTALLATION-VPS.md](docs/INSTALLATION-VPS.md); vollständige Anleitung (DNS, ausführliche `.env`, zwölf Schritte): [docs/INSTALLATION-VPS-PAS-A-PAS.md](docs/INSTALLATION-VPS-PAS-A-PAS.md).

## Garantien und Kontinuität

- **Standardmäßig aktivierte Grundausstattung**: Postfach, Akten, Schriftsätze, Kalender und Fristen; der Rest wird nach Bedarf aktiviert,
  mit angezeigtem Reifegrad. Die Software ist nie die einzige Quelle Ihrer Fristen.
- **Kontinuität** (falls das Projekt endet, vollständiger Export, Signatur der Aktualisierungen): [CONTINUITE.md](CONTINUITE.md).
- **Konformität** (DSGVO, Berufsgeheimnis, Loi 25 in Québec), von der Kanzlei anzupassen: [docs/CONFORMITE-CABINET.md](docs/CONFORMITE-CABINET.md).
- **Gemessene Einführung und Tester**: [docs/PROTOCOLE-ADOPTION.md](docs/PROTOCOLE-ADOPTION.md), [docs/TESTEURS-PACKS.md](docs/TESTEURS-PACKS.md).
- **Werkzeuge der Kanzlei** (Word, Outlook, e-Barreau, Portalis): [docs/INTEGRATIONS-OUTILS.md](docs/INTEGRATIONS-OUTILS.md).
- **Geschäftsmodell**: die Software bleibt kostenlos und frei. Installation, Support und Hosting können benannten Dienstleistern oder
  dem Autor als Nebentätigkeit übertragen werden; Bedingungen auf Anfrage.

Architektur: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Entwickeln

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -q
python3 scripts/privacy-scan.py
python3 scripts/build-release.py dist/axiorhub-mail-agent-5.6.135.tar.gz
python3 scripts/build-deb.py dist/axiorhub-pilote-poste_5.6.135_amd64.deb --archive dist/axiorhub-mail-agent-5.6.135.tar.gz --variant poste
python scripts/build-windows.py dist/windows   # unter Windows, nach pip install -r scripts/windows-requirements.txt
```

Python 3.11 oder neuer, Standardbibliothek für den Kern, Waitress für den Webserver; Poppler, Tesseract und LibreOffice für PDF, OCR
und Dokumente. Mitwirken: [CONTRIBUTING.md](CONTRIBUTING.md) · Sicherheit: [SECURITY.md](SECURITY.md) · Historie:
[CHANGELOG.md](CHANGELOG.md).

## Lizenz und Urhebervermerk

Der Code wird unter der **GNU Affero General Public License v3.0 oder später** verbreitet. Sie dürfen ihn nutzen, untersuchen,
ändern und weitergeben; wenn Sie Nutzern über ein Netzwerk eine geänderte Fassung anbieten, müssen Sie ihnen Zugang zu deren
Quellcode geben.

Zusätzliche Bedingung (Abschnitt 7 b der AGPL): jede geänderte oder weitergegebene Fassung behält den Vermerk
**„AxiorHub Pilote — créé par Timo RAINIO“** in der Datei `NOTICE`, auf der Seite „Über“ und in der Fußzeile des Menüs.

Der Name AxiorHub Pilote und das Logo fallen nicht unter die AGPL: siehe [TRADEMARKS.md](TRADEMARKS.md) und
[LOGO-LICENSE.md](LOGO-LICENSE.md). Eine geänderte Fassung muss einen eigenen Namen tragen.

> AxiorHub Pilote ist ein Vorbereitungswerkzeug. Es ersetzt weder das Urteil noch die Verantwortung des Rechtsanwalts: jedes
> Ergebnis muss vor dem Senden, Unterschreiben, Einreichen oder der Weitergabe an Dritte geprüft werden.
