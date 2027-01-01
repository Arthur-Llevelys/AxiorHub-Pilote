<p align="center"><img src="agent/static/axiorhub-icon.png" alt="AxiorHub Pilote" width="96"></p>

<h1 align="center">AxiorHub Pilote</h1>

<p align="center"><strong>El agente de IA de ejecución del despacho de abogados</strong><br>
Correos, expedientes, documentos, plazos, agenda y proyectos de escritos, en su ordenador, con una IA local o una IA externa seudonimizada.</p>

<p align="center">Creado por <strong>Timo RAINIO</strong>, abogado del Colegio de Lyon · Licencia <a href="LICENSE">AGPL-3.0-or-later</a> · Versión 5.6.135</p>

<p align="center"><a href="README.md">Français</a> · <a href="README.en.md">English</a> · <a href="README.de.md">Deutsch</a> · <strong>Español</strong></p>

<p align="center"><a href="https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/v5.6.107/axiorhub-demo-90s.es.mp4"><img src="docs/demo/axiorhub-demo.es.jpg" alt="Ver la demostración — 90 segundos" width="720"></a><br>
<a href="https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/v5.6.107/axiorhub-demo-90s.es.mp4"><strong>▶ Ver la demostración — 90 segundos</strong></a><br><sub>Datos ficticios · voz sintética · subtítulos en la página de la versión</sub></p>

<p align="center"><strong>En su ordenador:</strong> <a href="docs/INSTALLATION-WINDOWS.md">Windows 11</a> · <a href="docs/INSTALLATION-MACOS.md">macOS</a> · <a href="docs/GUIDE-POSTE-10-MINUTES.md">Ubuntu 24.04 (diez minutos, con capturas)</a> — guías detalladas en francés</p>

<p align="center">📖 <a href="https://github.com/Arthur-Llevelys/AxiorHub-Pilote/wiki"><strong>Documentación completa: el wiki (en francés)</strong></a></p>

<p align="center"><img src="docs/captures/es/01-aujourdhui.png" alt="Hoy: el puesto de pilotaje de AxiorHub Pilote" width="900"></p>

---

AxiorHub Pilote lee el correo y los expedientes del despacho, entiende lo que llega y **prepara el trabajo**: borradores de respuesta,
proyectos de escritos, índices de documentos, plazos, tareas. Nada se envía, se firma ni se presenta sin usted. Cada resultado es un
borrador o un proyecto que el abogado revisa, corrige y valida.

**ATTENTION : VERSION EXPERIMENTALE** (versión experimental)

La madurez de cada función (estable, en prueba, experimental) se detalla en **[docs/MATURITE.md](docs/MATURITE.md)** (en francés),
extraída del registro del programa; nada se anuncia como estable sin prueba en los tests.

| | |
|---|---|
| **Para quién** | Abogados que ejercen solos o en estructuras pequeñas, con sus colaboradores y asistentes. |
| **Dónde** | En su ordenador (Windows, macOS, Ubuntu); varios ordenadores enlazados por la red local o Tailscale; un servidor como opción. |
| **Con qué IA** | Local (motor integrado u Ollama), externa (Anthropic, OpenAI, Mistral…) **seudonimizada**, o ambas. |
| **Lo que no hace por sí mismo** | Enviar un correo (solo su clic en «Enviar» lo hace, si lo ha autorizado), firmar, presentar, fijar una fecha procesal. |
| **Fuentes** | Controladas en la medida de lo posible, nunca garantizadas: véase «[Fuentes y controles](#fuentes-y-controles-qué-se-verifica-y-qué-le-corresponde-a-usted)». |

## Primero su ordenador, el servidor como opción

1. **Un ordenador**: un abogado en su ordenador con Windows 11, macOS o Ubuntu 24.04. Instalación en unos minutos, datos en el
   ordenador, IA local posible. Archivos y copias de seguridad sin Nextcloud: [docs/POSTE-SANS-NEXTCLOUD.md](docs/POSTE-SANS-NEXTCLOUD.md).
2. **Varios ordenadores enlazados**, sin servidor: por la **red local** del despacho, o por **Tailscale** (o Headscale) para trabajar a
   distancia y desde un teléfono, sin abrir ningún puerto en Internet. Operaciones firmadas, canal cifrado:
   [docs/LIAISON-POSTES-5.6.103.md](docs/LIAISON-POSTES-5.6.103.md), [docs/ACCES-DISTANCE.md](docs/ACCES-DISTANCE.md).
3. **Un servidor, como opción** (Linux, con Nextcloud), preferiblemente con un proveedor que lo mantenga actualizado.

> **IA local.** Configuración recomendada: **32 GB de memoria RAM y una tarjeta gráfica de 8 GB** (NVIDIA, AMD o Intel); AxiorHub
> instala en ella con un botón el modelo Gemma 4 26B. Sin tarjeta gráfica, propone un modelo más ligero (Gemma 4 E2B), claramente más
> lento. Qué modelo para qué ordenador: [docs/CHOIX-MODELE-IA.md](docs/CHOIX-MODELE-IA.md).

> **Seguridad, con franqueza.** Un servidor mal mantenido es a veces peor que un SaaS. Sin proveedor, o sin los conocimientos para
> actualizar y proteger un servidor Linux, elija la versión de puesto.

## Lo que hace el agente

| | |
|---|---|
| **Hoy** | Una zona de entrada («Prepara la respuesta al compañero sobre el calendario procesal»), los proyectos **Por revisar**, lo que hace el agente, la jornada, el briefing de la mañana (escrito o leído en voz alta), la vigilancia jurídica. |
| **Revisar y validar** | Cada proyecto se abre con sus fuentes y sus puntos «POR COMPLETAR»: validar, ignorar, abrir en el editor o pedir una nueva versión en una frase. |
| **Correos** | Clasificación, vinculación al expediente correcto, borradores de respuesta guardados en sus Borradores (IMAP), correo completo; envío desactivado por defecto, siempre confirmado. |
| **Documentos** | Conclusiones, demandas, cartas, requerimientos, notas, contratos, a partir de los documentos del expediente y de los modelos del despacho; nuevas versiones sin sobrescribir el original. |
| **Documentos aportados** | Orden, títulos, numeración, sello, índice, PDF único, división para e-Barreau; en local, sin IA. |
| **Plazos y agenda** | Fechas detectadas en los escritos, plazos calculados por reglas deterministas (nunca por la IA), propuestos «por confirmar»; agendas de Nextcloud, CalDAV, Google. |
| **Expedientes** | Ficha de trabajo con fuentes, cronología, hechos por validar, búsqueda en todo el despacho, conflictos de intereses. |
| **Conducción de expedientes** | Un plan por expediente, preparado paso a paso; usted valida, corrige o rechaza en una sola lista de decisiones. En pruebas, para impagos comerciales en derecho francés. |
| **Búsqueda y control** | Búsqueda jurídica trazada en fuentes oficiales, control de las referencias de un escrito (controlada, identificada, por verificar, anómala). |
| **Estilo del despacho** | Sus hábitos de redacción propuestos, aplicados solo tras su validación. |
| **IA externa seudonimizada** | Nombres, sociedades, direcciones y números sustituidos por marcadores antes de cualquier envío; la vista previa muestra lo que saldría. |

El detalle de cada función está en la **guía de uso** del programa y en [docs/](docs/) (en francés). Cuentas y funciones:
[docs/COMPTES-ET-ROLES.md](docs/COMPTES-ET-ROLES.md).

<table>
<tr><td><img src="docs/captures/es/07-pilote.png" alt="El Piloto: una instrucción, un resultado esperado" width="440"></td>
<td><img src="docs/captures/es/02-dossiers.png" alt="Los expedientes del despacho" width="440"></td></tr>
<tr><td><img src="docs/captures/es/03-agenda.png" alt="Agenda y tareas" width="440"></td>
<td><img src="docs/captures/es/04-corporate.png" alt="Corporate: secretaría societaria" width="440"></td></tr>
<tr><td><img src="docs/captures/es/09-ia-externe.png" alt="Ajustes › Inteligencia artificial: modelos locales, enrutamiento, IA externa seudonimizada" width="440"></td>
<td><img src="docs/captures/es/08-mode-sombre.png" alt="Modo oscuro" width="440"></td></tr>
</table>

## Pruebas públicas

- **Fiabilidad medida**: de veinte expedientes ficticios nuevos, tratados una sola vez por la IA local Muse, **8 no contienen ningún error grave** (1 de enero de 2027).
  El objetivo del 90 % no se alcanza: todo escrito debe revisarse. Errores por causa, método y reservas (en francés): [docs/MESURE-FIABILITE-5.6.135.md](docs/MESURE-FIABILITE-5.6.135.md).
- **Madurez, función por función**: [docs/MATURITE.md](docs/MATURITE.md).
- **Banco público**: casos ficticios, método, puntuación y comandos para medir usted mismo los modelos locales: [docs/BANC-PUBLIC.md](docs/BANC-PUBLIC.md).
  No se anuncia ninguna puntuación antes de haberla medido.
- **Seguridad**: lo que sale del ordenador, firmas de las versiones, controles de cada entrega: [docs/SECURITE.md](docs/SECURITE.md);
  comunicar una vulnerabilidad: [SECURITY.md](SECURITY.md).

## Fuentes y controles: qué se verifica y qué le corresponde a usted

AxiorHub reduce el riesgo de error; no lo elimina. Un modelo de IA puede equivocarse, resumir mal o atribuir una frase al documento
equivocado.

- **Controlado**: cada hecho, fecha o importe extraído de un documento cita su extracto («documentado» solo si figura en él; si no, «por
  verificar»); una resolución solo se considera verificada tras su lectura en la fuente oficial activada; las referencias de un escrito
  se controlan a la fecha pertinente; cada cifra del resumen oral se compara con el briefing escrito.
- **Límites**: la correspondencia de un extracto es textual; un documento mal digitalizado puede falsear un extracto; el sentido, el
  alcance y la vigencia de una norma no están garantizados; las traducciones no las revisa un traductor jurídico.
- **Lo que le corresponde a usted**: abrir la fuente oficial antes de cualquier cita, revisar cada proyecto antes de validarlo, tratar
  todo elemento «por verificar». Ningún resultado de AxiorHub sustituye su control profesional.

## La confidencialidad primero

- **Una instalación = un despacho.** Los datos permanecen en su poder (ordenador, correo, Nextcloud si lo hay).
- **IA local por defecto.** Una IA externa solo se activa con su consentimiento explícito, y todo texto que sale está seudonimizado.
- **No se transmite ningún dato al autor del programa.** Sin telemetría.
- Las capturas de este documento solo utilizan **datos ficticios**.

Detalles: [docs/CONFIDENTIALITE.md](docs/CONFIDENTIALITE.md).

## Instalar

| Versión | Para qué | Acceso | Guía detallada (en francés) |
|---|---|---|---|
| **Puesto Windows 11** | un abogado en su ordenador | este ordenador, y luego los ordenadores enlazados | [docs/INSTALLATION-WINDOWS.md](docs/INSTALLATION-WINDOWS.md) |
| **Puesto macOS** (12 o posterior, Apple Silicon o Intel) | un abogado en su Mac | este Mac, y luego los ordenadores enlazados | [docs/INSTALLATION-MACOS.md](docs/INSTALLATION-MACOS.md) |
| **Puesto Ubuntu 24.04** | un abogado en su ordenador | este ordenador, y luego los ordenadores enlazados | [docs/GUIDE-POSTE-10-MINUTES.md](docs/GUIDE-POSTE-10-MINUTES.md) |
| **Servidor Linux** (Ubuntu 24.04 LTS, Debian 12) — opción, con un proveedor | el despacho, todos sus ordenadores, la aplicación Nextcloud | HTTPS, desde todos los ordenadores | más abajo, [VPS llave en mano](docs/INSTALLATION-VPS.md), [servidor existente](docs/INSTALLATION-SERVEUR.md), [Docker](DOCKER-INSTALLATION.md) |
| **ExApp de Nextcloud** (desarrollo 0.1, solo pruebas) | motor instalado desde la tienda de Nextcloud | cuentas de Nextcloud | [AxiorHub-Pilote-ExApp](https://github.com/Arthur-Llevelys/AxiorHub-Pilote-ExApp) |

### 1. Versión servidor (Linux) — con un proveedor

Opción para el despacho que quiere un acceso HTTPS desde todos sus ordenadores y la aplicación Nextcloud. Requisitos: Ubuntu 24.04 LTS o
Debian 12 (64 bits), acceso `sudo`, al menos 8 GB de memoria sin IA local, 80 GB de disco, un nombre de dominio con HTTPS, el correo
del despacho (IMAP, SMTP) y Nextcloud.

```bash
sudo git clone --branch v5.6.135 https://github.com/Arthur-Llevelys/AxiorHub-Pilote.git /opt/axiorhub-src
cd /opt/axiorhub-src && sudo python3 scripts/build-release.py /tmp/axiorhub-mail-agent-5.6.135.tar.gz
cd /tmp && tar -xzf axiorhub-mail-agent-5.6.135.tar.gz && cd axiorhub-mail-agent-5.6.135
sudo bash install.sh                                              # código en /opt/axiorhub-mail-agent, ajustes en /etc/axiorhub-mail-agent
sudo axiorhub-mail configure && sudo axiorhub-mail doctor
sudo python3 /opt/axiorhub-mail-agent/current/install-interface.py   # publicación con el nombre HTTPS existente
```

Variante: paquete Debian `axiorhub-pilote_5.6.135_all.deb`. Si falla una actualización, la versión anterior sigue activa
(`sudo python3 upgrade.py --rollback`). Servidor completo nuevo (Nextcloud, Roundcube, OnlyOffice, HTTPS): véase más abajo.

### 2. Puesto Windows 11

1. Descargue `AxiorHub-Pilote-Setup-5.6.135.exe` y su `.sha256` desde la página de versiones (*Releases*).
2. Verifique la huella: `Get-FileHash .\AxiorHub-Pilote-Setup-5.6.135.exe -Algorithm SHA256`.
3. Ejecute el instalador (sin derechos de administrador) y luego **AxiorHub Pilote** desde el menú Inicio.

Requisitos, SmartScreen, datos y actualización: [docs/INSTALLATION-WINDOWS.md](docs/INSTALLATION-WINDOWS.md). En Mac:
[docs/INSTALLATION-MACOS.md](docs/INSTALLATION-MACOS.md).

### 3. Puesto Ubuntu 24.04

```bash
sha256sum -c axiorhub-pilote-poste_5.6.135_amd64.deb.sha256
sudo apt install ./axiorhub-pilote-poste_5.6.135_amd64.deb
```

Inicie **AxiorHub Pilote** desde el menú de aplicaciones; contraseña local: `axiorhub-pilote --print-password`. Una versión de puesto
solo escucha en su propio ordenador (`http://127.0.0.1:8769`); para los demás ordenadores, enlácelos (red local o Tailscale).

### 4. Primeros ajustes (todas las versiones)

La **guía de instalación** (Ajustes › Guía de instalación) le lleva pantalla a pantalla; durante la guía no se envía nada ni se escribe
nada en el correo. Después, **Ajustes › Conexiones**: carpetas, inteligencia artificial, correo y agendas, cada uno con su botón de
prueba. Empiece en modo **observación**, pase al modo **borradores** después de unos días y active luego los automatismos uno a uno.

<p align="center"><img src="docs/captures/es/06-guide-installation.png" alt="Guía de instalación, paso 1: sus funciones" width="440">
&nbsp;<img src="docs/captures/es/05-parametres.png" alt="Ajustes › Conexiones" width="440"></p>

### 5. Aplicación Nextcloud «AxiorHub Pilote»

La [aplicación Nextcloud](https://github.com/Arthur-Llevelys/AxiorHub-Pilote-Nextcloud) muestra AxiorHub dentro de Nextcloud. Requiere
la **versión servidor**; la versión de puesto se basta a sí misma (sola o enlazada a los demás ordenadores).

### Instalación completa en un VPS (servidor, opción)

AxiorHub Pilote, Nextcloud, Roundcube, OnlyOffice, Apache y HTTPS de Let's Encrypt de una vez, en una hora aproximadamente:

1. alquilar un VPS (Debian 12 o Ubuntu 24.04, centro de datos en la Unión Europea);
2. crear cuatro nombres DNS hacia su dirección: `agent.`, `cloud.`, `webmail.`, `office.` + su dominio;
3. ejecutar `sudo bash deploy/vps/install-vps.sh` desde `/opt/axiorhub-src`: genera las contraseñas, obtiene los certificados y
   configura Nextcloud;
4. crear el primer administrador en `https://agent.su-dominio/signup` con el código privado de primera inscripción;
5. programar la copia de seguridad cifrada fuera del servidor (`deploy/vps/backup.sh`) y probar una restauración.

Paso a paso, archivo `.env`, actualizaciones y problemas frecuentes: [docs/INSTALLATION-VPS.md](docs/INSTALLATION-VPS.md); paso a paso completo (DNS, `.env` detallado, doce pasos): [docs/INSTALLATION-VPS-PAS-A-PAS.md](docs/INSTALLATION-VPS-PAS-A-PAS.md).

## Garantías y continuidad

- **Base activada por defecto**: correo, expedientes, redacción, agenda y plazos; el resto se activa según sus necesidades, con su
  madurez indicada. El programa nunca es la única fuente de sus plazos.
- **Continuidad** (si el proyecto se detiene, exportación íntegra, firma de las actualizaciones): [CONTINUITE.md](CONTINUITE.md).
- **Conformidad** (RGPD, secreto profesional, Ley 25 de Quebec), que el despacho debe adaptar: [docs/CONFORMITE-CABINET.md](docs/CONFORMITE-CABINET.md).
- **Adopción medida y probadores**: [docs/PROTOCOLE-ADOPTION.md](docs/PROTOCOLE-ADOPTION.md), [docs/TESTEURS-PACKS.md](docs/TESTEURS-PACKS.md).
- **Herramientas del despacho** (Word, Outlook, e-Barreau, Portalis): [docs/INTEGRATIONS-OUTILS.md](docs/INTEGRATIONS-OUTILS.md).
- **Modelo económico**: el programa sigue siendo gratuito y libre. La instalación, el soporte y el alojamiento pueden confiarse a
  proveedores designados, o al autor como actividad accesoria; condiciones previa solicitud.

Arquitectura: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Desarrollar

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -q
python3 scripts/privacy-scan.py
python3 scripts/build-release.py dist/axiorhub-mail-agent-5.6.135.tar.gz
python3 scripts/build-deb.py dist/axiorhub-pilote-poste_5.6.135_amd64.deb --archive dist/axiorhub-mail-agent-5.6.135.tar.gz --variant poste
python scripts/build-windows.py dist/windows   # en Windows, tras pip install -r scripts/windows-requirements.txt
```

Python 3.11 o posterior, biblioteca estándar para el núcleo, Waitress para el servidor web; Poppler, Tesseract y LibreOffice para los
PDF, el OCR y los documentos. Contribuir: [CONTRIBUTING.md](CONTRIBUTING.md) · Seguridad: [SECURITY.md](SECURITY.md) · Historial:
[CHANGELOG.md](CHANGELOG.md).

## Licencia y mención de autor

El código se distribuye bajo la **GNU Affero General Public License v3.0 o posterior**. Puede utilizarlo, estudiarlo, modificarlo y
redistribuirlo; si ofrece una versión modificada a usuarios a través de una red, debe darles acceso a su código fuente.

Condición adicional (artículo 7 b de la AGPL): toda versión modificada o redistribuida conserva la mención
**«AxiorHub Pilote — créé par Timo RAINIO»** en el archivo `NOTICE`, la página «Acerca de» y el pie del menú.

El nombre AxiorHub Pilote y el logotipo no están cubiertos por la AGPL: véanse [TRADEMARKS.md](TRADEMARKS.md) y
[LOGO-LICENSE.md](LOGO-LICENSE.md). Una versión modificada debe llevar su propio nombre.

> AxiorHub Pilote es una herramienta de preparación. No sustituye ni el criterio ni la responsabilidad del abogado: todo resultado
> debe revisarse antes de enviarlo, firmarlo, presentarlo o comunicarlo a un tercero.
