# SPARKX nyomtatóvezérlő

**English version below. / Az angol változat alább olvasható.**

**Figyelem:** Ez az alkalmazás tesztverzió. Használata saját felelősségre történik. A készítő nem vállal felelősséget az esetleges hibákért, károkért, adatvesztésért vagy a nyomtató és más eszközök meghibásodásáért.

Az alkalmazás teljes mértékben mesterséges intelligenciával (AI) készült.

Egyszerű, böngészőből használható felület a SPARKX i7 nyomtató kezeléséhez. A webes alkalmazás a `sparkx.py` parancssori programot használja a nyomtatás ellenőrzésére, indítására és időzítésére.

## Szükséges

- Docker
- A konténerből elérhető nyomtató; a program a nyomtató 9999-es WebSocket- és 7125-ös Moonraker-portját használja.
- A nyomtatóra előre feltöltött G-code fájl.

## Indítás

Docker Compose használatával a projekt könyvtárában indítsd el az alkalmazást:

```bash
docker compose up -d --build
```

A nyomtató IP-címét megadhatod a webes felületen, vagy a mellékelt `.env` fájlban `PRINTER_IP=nyomtató-ip-címe` formában. Ugyanitt állítható be a `TZ` és szükség esetén a `MOONRAKER_API_KEY`. A `.env` módosítása után a konténer újralétrehozásához futtasd újra a `docker compose up -d` parancsot. A leállítás parancsa: `docker compose down`. A fájl API-kulcsot tartalmazhat, ezért ne tedd közzé a benne megadott titkos értéket.

Compose nélkül:

A projekt könyvtárában építsd meg a képet:

```bash
docker build -t sparkx-web .
```

Indítsd el a konténert, a példában szereplő címet a nyomtató IP-címére cserélve:

```bash
docker run --name sparkx-web -d -p 8080:8080 -e PRINTER_IP=192.168.0.225 sparkx-web
```

Nyisd meg a `http://localhost:8080` címet. Másik eszközről a Docker-t futtató számítógép IP-címével és a 8080-as porttal érheted el, ha a hálózat és a tűzfal ezt engedi.

A nyomtató címét a `PRINTER_IP` környezeti változóban vagy a felületen kell megadni; nincs beépített alapértelmezett cím. A böngészőben korábban elmentett cím elsőbbséget élvez a környezeti változóval szemben. Ha a Moonraker API-kulcsot kér, add át a konténernek a `MOONRAKER_API_KEY` környezeti változóban. Az időzóna alapértelmezés szerint `Europe/Budapest`, és a `TZ` környezeti változóval módosítható.

## Használat

A fejlécben magyar és angol nyelv között válthatsz; a választást a böngésző megjegyzi. A nyomtatóvezérlő részletes naplóüzenetei angol felület mellett is magyarok maradnak.

1. Ellenőrizd a nyomtató IP-címét a **Kapcsolat és lista** részen. A **Kapcsolat tesztelése** gombbal ellenőrizheted, hogy a nyomtató elérhető és válaszol-e.
2. Kattints a **G-code fájlok listája** gombra, majd válaszd ki a fájlt. A **CFS rekeszek** gomb a rendelkezésre álló anyagokat listázza a naplóban.
3. Szükség esetén állítsd be a CFS rekeszt és a további opciókat. Többszínű fájlnál a hozzárendelés például `T1A=B, T1B=C` formában adható meg.
4. A **Futtatás** gomb alaphelyzetben tesztet végez: ellenőrzi a fájlt, a CFS-t és a nyomtató állapotát, de nem indít nyomtatást.
5. Tényleges nyomtatáshoz jelöld be az **Éles indítás** kapcsolót, majd kattints a **Futtatás** gombra. A napló mutatja az eredményt.

Az éles indításnál megadhatsz egy helyi időpontot `YYYY-MM-DD HH:MM` formában, vagy késleltetést percben. Ha mindkettőt kitöltöd, az időpont érvényesül. Időzítés nélkül az indítás az ellenőrzések után történik. A konténernek az időzített indításig futnia kell; a konténer leállításakor vagy újraindításakor a várakozó feladat elveszik. Az oldal bezárása önmagában nem állítja le a feladatot.

Az IP-címet és a nyomtatási beállításokat a böngésző helyben megjegyzi. Ezek másik böngészőbe vagy eszközre nem kerülnek át. Az éles indítás kapcsolója nem marad bekapcsolva az oldal újranyitásakor.

Az OrcaSlicer CFS mód kihagyja a külön CFS-hozzárendelési visszaigazolást; használatakor ellenőrizd a tényleges rekeszeket a gyári felületen. Az alapul szolgáló program az 1. CFS egység A–D rekeszeit támogatja.

## Frissítés és leállítás

Fájlmódosítás után építsd újra a képet, majd hozd létre újra a konténert:

```bash
docker stop sparkx-web
docker rm sparkx-web
docker build -t sparkx-web .
docker run --name sparkx-web -d -p 8080:8080 -e PRINTER_IP=192.168.0.225 sparkx-web
```

A konténer leállítása: `docker stop sparkx-web`. A naplók és a várakozó feladatok a konténer újraindításakor nem maradnak meg.

## Biztonság

A webes felület nem kér jelszót, és HTTP-t használ. Bárki indíthat rajta nyomtatást, aki eléri, ezért csak megbízható hálózaton használd, és ne tedd közvetlenül elérhetővé az interneten. Ha egy indítás eredménye bizonytalan, ellenőrizd a nyomtatót, mielőtt újraindítanád.

## Fájlok

- `sparkx.py` – nyomtatóvezérlés és ellenőrzések
- `app.py` – webes kiszolgáló
- `index.html` – kezelőfelület
- `Dockerfile` és `requirements.txt` – futtatókörnyezet és függőségek

---

# SPARKX Printer Controller

**Warning:** This application is a test version. Use it at your own risk. The author accepts no responsibility or liability for errors, damage, data loss, or failure of the printer or other equipment.

This application was created entirely with artificial intelligence (AI).

A simple browser-based interface for the SPARKX i7 printer. The web application uses the `sparkx.py` command-line program to check, start and schedule prints.

## Requirements

- Docker
- A printer reachable from the container; the application uses the printer's WebSocket port 9999 and Moonraker port 7125.
- A G-code file already uploaded to the printer.

## Getting started

To start the application with Docker Compose, run this from the project directory:

```bash
docker compose up -d --build
```

Enter the printer's IP address in the web interface, or set `PRINTER_IP=your-printer-ip` in the included `.env` file. You can also set `TZ` and, if needed, `MOONRAKER_API_KEY` there. After changing `.env`, run `docker compose up -d` again to recreate the container. To stop it, run `docker compose down`. The file can contain an API key, so do not publish any secret value entered in it.

Without Compose:

Build the image from the project directory:

```bash
docker build -t sparkx-web .
```

Start the container, replacing the example address with your printer's IP address:

```bash
docker run --name sparkx-web -d -p 8080:8080 -e PRINTER_IP=192.168.0.225 sparkx-web
```

Open `http://localhost:8080`. From another device, use the IP address of the computer running Docker and port 8080, provided the network and firewall allow access.

Set the printer address using the `PRINTER_IP` environment variable or enter it in the interface; there is no built-in default address. An address previously saved in the browser takes precedence over the environment variable. If Moonraker requires an API key, pass it to the container as `MOONRAKER_API_KEY`. The default time zone is `Europe/Budapest`; change it using the `TZ` environment variable.

## Usage

Use the language selector in the header to switch between Hungarian and English. Your browser remembers the selection. Detailed messages from the printer controller remain in Hungarian even when the interface is in English.

1. Check the printer IP address under **Kapcsolat és lista** (Connection and list). Use **Kapcsolat tesztelése** (Test connection) to check whether the printer responds.
2. Click **G-code fájlok listája** (List G-code files), then select a file. **CFS rekeszek** (CFS slots) lists available materials in the log.
3. If needed, choose a CFS slot and other options. For a multicolor file, enter mappings such as `T1A=B, T1B=C`.
4. **Futtatás** (Run) performs a dry run by default: it checks the file, CFS and printer status without starting a print.
5. To print, select **Éles indítás** (Live start), then click **Futtatás**. The log shows the result.

For a live start, you can enter a local date and time in `YYYY-MM-DD HH:MM` format or a delay in minutes. If both are filled in, the date and time take precedence. Without a schedule, the print starts after the checks. The container must remain running until the scheduled start; stopping or restarting it loses waiting jobs. Closing the page alone does not stop a job.

The browser stores the IP address and print settings locally. They are not transferred to another browser or device. The live-start switch is off when the page is reopened.

OrcaSlicer CFS mode skips the separate CFS mapping confirmation; when using it, check the actual slots in the manufacturer's interface. The underlying program supports slots A–D of CFS unit 1.

## Updating and stopping

After changing files, rebuild the image and recreate the container:

```bash
docker stop sparkx-web
docker rm sparkx-web
docker build -t sparkx-web .
docker run --name sparkx-web -d -p 8080:8080 -e PRINTER_IP=192.168.0.225 sparkx-web
```

To stop the container, run `docker stop sparkx-web`. Logs and waiting jobs do not survive a container restart.

## Security

The web interface has no password and uses HTTP. Anyone who can reach it can start a print, so use it only on a trusted network and do not expose it directly to the internet. If the result of a start command is uncertain, check the printer before trying again.

## Files

- `sparkx.py` – printer control and checks
- `app.py` – web server
- `index.html` – user interface
- `Dockerfile` and `requirements.txt` – runtime environment and dependencies
