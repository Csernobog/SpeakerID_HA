# LIORA SpeakerID – Felhasználói útmutató

![LIORA SpeakerID – személyre szabott hangasszisztens, szemléltető példa](../assets/speakerid-header.webp)

## Rendszerfelépítés

A SpeakerID_HA a „Ki beszélt?” kérdésre válaszol; az Assist STT a „Mit mondott?” kérdésre.<br/>A kompatibilis műhold rövid PCM-ébresztési mintát küld párhuzamosan a normál Assist pipeline mellett. A HA App helyben menti és CAMPPlus modellel dolgozza fel a kapott mintát, majd MQTT-n adja át a felismerés eredményét és az engedélyezetten közzétehető preferenciákat – nincs szükség külső LLM-re. A felismerés eredményét a műhold saját felismerőszenzorában teszi közzé. A szenzor tartalmát nem menti el, a HA újraindítása törli az utolsó felismerés adatait.

Az ESPHome gyári MWW-komponensével létrehozott Assist Satellite önmagában nem küld ilyen mintát, mindenképpen szükséges a SpeakerID_HA-hoz fejlesztett saját MWW-komponens használata (lásd később).

## Működési modell

![A SpeakerID és az Assist STT párhuzamos működésének ábrája](../assets/speakerid-pipeline-en.webp)

*A párhuzamos feldolgozás szemléltetése. A SpeakerID a rövid ébresztési hangmintát elemzi; az Assist STT a kérés hanganyagát írja át szöveggé, a parancs értelmezése a következő lépésben történik. A SpeakerID nem blokkolja az Assist működését, eredménye később is érkezhet, vagy `UNKNOWN` lehet.*

## Szükséges környezet

- HAOS vagy Supervisor által kezelt alkalmazáskörnyezet.
- MQTT-broker és HA MQTT-integráció (pl. Mosquitto).
- A műholdakhoz [kompatibilis firmware](../../esphome/COMPATIBILITY.md) szükséges.

A manifest ARM64 és AMD64 architektúrát jelöl.

## Telepítés

### Automatikus telepítés

[![Alkalmazástároló hozzáadása a Home Assistanthoz](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FCsernobog%2FSpeakerID_HA)

A gomb megnyitja a Home Assistant által ismert alkalmazástárolók listáját. Keresd meg a **LIORA SpeakerID for Home Assistant** (SpeakerID_HA) tárolót, azon belül válaszd ki a **LIORA SpeakerID** alkalmazást, és telepítsd.

### Kézi telepítés

Beállítások → Alkalmazások (Apps) → Alkalmazás telepítése (Install app) → Tárolók (Repositories), és add hozzá a következő URL-t: `https://github.com/Csernobog/SpeakerID_HA`<br/>Frissítsd az alkalmazásokat (jobb felső gomb), majd válaszd a LIORA SpeakerID alkalmazást, és telepítsd.<br/>A Supervisor helyben készíti el a szükséges konténerképet.

## Első indítás és az alkalmazás beállításai

![LIORA SpeakerID – Alkalmazás](../assets/speakerid_App.webp)

Sikeres telepítés után az alkalmazás gyári konfigurációs értékei a Konfiguráció fülön érhetők el. Az MQTT-kapcsolat hitelesítési adatait még be kell állítani. Ezeket az első indítás előtt, illetve a későbbiekben bármikor módosíthatod:

- MQTT-beállítások: `mqtt_host`, `mqtt_port`, `mqtt_user`, `mqtt_password`, `mqtt_prefix`
- Modellbeállítások: `threshold`: felismerési küszöb, `margin`: elválasztási küszöb

- `auto_download_model`: BE/KI
- `daily_summary`: BE/KI – napi összefoglaló (gyűjtött/címkézett minták, javaslatok)

- Tanítással kapcsolatos beállítások:
  - `sample_goal`: tanításhoz szükséges minták javasolt minimális száma
  - `person_goal`: személyenkénti minták javasolt száma tanításkor
  - `wav_quota_mb`: az alkalmazás által elfoglalható lemezterület (automatikus takarításhoz – lásd később)
  - `free_reserve_mb`: a HA minimális szabad lemezterületének megadása (automatikus takarításhoz – lásd később)
  - `unlabeled_retention_days`: címkézetlen minták megőrzése napokban
  - `auto_cleanup`: BE/KI – automatikus takarítás kapcsolója (lásd később)

- Hálózati beállítások: a minták fogadásához szükséges API-port beállítása (alapértelmezett: 1824).

Mentsd a konfigurációt, majd az alkalmazás adatlapján kattints az **Indítás (Start)** gombra. A már futó alkalmazás konfigurációjának mentése újraindítja az alkalmazást.

- **Megjelenítés az oldalsávon (Show in sidebar):** ajánlott bekapcsolni a kezelőfelület gyors eléréséhez.
- **Watchdog:** az első sikeres indítás után ajánlott bekapcsolni. A Supervisor ellenőrzi a mintafogadó API elérhetőségét, és szükség esetén újraindítja az alkalmazást. Ez nem ellenőrzi a beszélőfelismerés pontosságát vagy az MQTT-kapcsolat állapotát.

## Kezelőfelület

A kezelőfelület az alkalmazás Webes felület megnyitása (Open Web UI) gombjának megnyomásával érhető el.

### Fejléc

![LIORA SpeakerID – Fejléc](../assets/speakerid_Header.webp)

A felső rész a fejléc, amely minden állapotban látható, és a következő adatokat tartalmazza:<br/>Működési állapot, APP állapot, Modell, MQTT-állapot.

Alatta az utolsó felismert személy azonosítója pontszámmal (vagy UNKNOWN), az utolsó mintát beküldő eszköz azonosítója, a felismerés időtartama, valamint egy időbélyeg látható.<br/>HU/EN nyelvváltás – előtte mentsd az űrlapot!

A További információk gomb a rendszer működési paramétereiről ad bővebb tájékoztatást:

![LIORA SpeakerID – További információk](../assets/speakerid_Moreinfo.webp)

#### Az alkalmazás működési állapotai

| Állapot | Jelentés |
| --- | --- |
| BEÁLLÍTÁS SZÜKSÉGES (`SETUP_REQUIRED`) | Nincs engedélyezett műhold, nincs mintagyűjtés. |
| MINTAGYŰJTÉS (`COLLECTING`) | A mintagyűjtés működik, nincsenek megadva személyek. |
| ÖSSZERENDELÉS ELÉRHETŐ (`MAPPING_AVAILABLE`) | A minták címkézése működik, nincs tanított profil. |
| TELJES KONTEXTUS (`FULL_CONTEXT`) | Működő felismerés. |

#### Az alkalmazás egészségi állapotai

| Állapot | Jelentés |
| --- | --- |
| NORMÁL (`NORMAL`) | Mintamentés és felismerés normál módon. |
| FIGYELMEZTETÉS (`WARNING`) | Ugyanaz a működés, de HA-figyelmeztetés jelenik meg a WAV-kvóta 80%-ánál vagy a szabad tartalék kétszeresét elérve. |
| VÉDETT (`PROTECTED`) | A tartós mintagyűjtés leáll. Tanított motorral ideiglenes WAV-ból felismerhet; az új mintákat automatikusan törli a felismerés után. Új modellműveletek tiltottak (letöltés, váltás, tanítás). Takarítás lehetséges. |
| KRITIKUS (`CRITICAL`) | Az új felvétel és a felismerés is elutasítva (HTTP 507). Takarítás lehetséges. |

### A menü egyes elemei

### Család

A Család menüpont további két menüpontot tartalmaz:

#### Személy

Azon személyek létrehozására szolgál, akiket az alkalmazásnak majd fel kell ismernie hang alapján, az ébresztőszó használatakor.

![LIORA SpeakerID – Család](../assets/speakerid_Family1.webp)

| Mező | Jelentés |
| --- | --- |
| **Belső azonosító** | Belső azonosító – listaelem (üres elem választása esetén új elemet lehet létrehozni). |
| **Új azonosító** | Új egyedi azonosító. |
| **Megjelenítési név** | Képernyőn megjelenő név. |
| **Megszólítások (vesszővel elválasztva)** | Megszólítás (több is lehet, vesszővel elválasztva). |
| **Törlés** | Személy törlése. A törlés nem szabadítja fel az egyedi azonosítót, csak nem használja tovább. |
| **Mentés** | Mentés. |

#### Összerendelés

Személyes preferenciák megadása, amelyeket sikeres felismerés esetén a rendszer közzétesz a felismerő szenzorban. További leírást lásd a következő részben.

### Preferenciák

A rendszer sikeres felismerés esetén képes egyénileg engedélyezett preferenciák továbbítására is. Ilyen lehet például személyes HA-entitás (naptár, lámpa stb.), egy személyes HA-helyiség, vagy közvetlenül a HA-ból nem kiolvasható érték, melyet szabad szövegként kezelünk, max. 2048 karakterig (e-mail-cím, profilkép stb.). Ezek alapján a felhasználó teljesen szabad kezet kap a sikeres felismerés utáni folyamatainak felépítésében. Lásd pl. Szakácskönyv – naptárautomatizmus.

![LIORA SpeakerID – Preferenciák](../assets/speakerid_Preferences.webp)

| Mező | Jelentés |
| --- | --- |
| **Preferencia azonosító** | Belső azonosító – listaelem (üres elem választása esetén új elemet lehet létrehozni). |
| **Megnevezés** | Új egyedi azonosító. |
| **Cél típusa** | HA entitás, HA terület vagy Szabad szöveg. |
| **Leírás** | Preferencia rövid leírása. |
| **Megjegyzés** | Megjegyzés. |
| **Entitás domain (opcionális)** | Opcionális HA-entitásdomain, pl. `light`, `switch` stb. Személyes összerendeléskor felhozza az összes ide tartozó entitást. |
| **Közzététel automatizáláshoz / engedélyezett önálló HA-hozzáféréshez** | Preferencia közzététele a `sensor.speakerid_ha_family_descriptor` HA-szenzorban. |
| **Törlés** | Preferencia törlése. A törlés nem szabadítja fel az egyedi azonosítót, csak nem használja tovább. |
| **Mentés** | Mentés. |

A létrehozott preferenciákat a már fentebb említett Család → Összerendelés menüpontban tudjuk személyekhez kapcsolni, és itt lehet az értéket is beállítani.

![LIORA SpeakerID – Összerendelés](../assets/speakerid_Preferences_mapping.webp)

| Mező | Jelentés |
| --- | --- |
| Személy | Lista – a kiválasztott személy azonosítója. |
| Preferencia azonosító | Lista – preferenciaazonosító. |
| HA cél vagy Érték | **Itt válaszd ki vagy add meg a preferencia értékét.** |
| Személyes megjegyzés | Személyes megjegyzés. |
| Családi megosztás (név szerinti feloldáshoz; a HA közzétételt nem módosítja) | Preferencia megosztása a családdal – későbbi tervezett fejlesztés (név szerinti feloldás: az egyik személy a másik naptári eseményeiről kérdez). |
| Összekapcsolás | Preferencia és személy összekapcsolása (mentés, szerkesztés és mentés). |
| Leválasztás | Preferencia és személy kapcsolatának bontása – a preferenciát az adott személy nem teszi közzé felismeréskor. |
| Személy adatai | Felugró ablak a kiválasztott személy összes beállított preferenciájával. |

### Eszközök

![LIORA SpeakerID – Eszközök](../assets/speakerid_Devices.webp)

Az oldalon a HA alatt nyilvántartott Assist Satellite műholdak listája, neve és állapota látható. (A program nemcsak az online műholdakat listázza, azok is megjelennek, amelyek regisztrálva vannak, de pillanatnyilag nem elérhetők.)

A Firmware X-Device-ID alapértelmezésben az eszköz neve, de bármi másra megváltoztatható – a SpeakerID_HA API-ja ez alapján azonosítja és menti el a kapott mintákat – [meg kell egyeznie az eszköz firmware-ében beállított értékkel](#firmware).

Az Engedélyezve kapcsoló az adott eszköz mintáinak fogadását szabályozza: bekapcsolt állapotban az API elfogadja, menti és feldolgozza a mintát (HTTP 200 válasz), kikapcsolt állapotban elutasítja azt (HTTP 403 válasz).

Mentés – a változtatások elmentése.

### Modell

![LIORA SpeakerID – Modell](../assets/speakerid_Modell1.webp)

#### Címkézés

Az elmentett minták visszahallgatására és személyhez rendelésére szolgál. Az Ismeretlen (`UNKNOWN`) és a Téves ébresztés (`FALSE_TRIGGER`) címke nem jelöl pozitív tanításhoz használható személymintát. Téves ébresztés lehet egy műhold elindulása az ébresztőszó szándékos kimondása nélkül, pl. a tévében hallott szöveg miatt. Az egyes minták saját megjegyzéssel is elláthatók, a három pontra kattintva egyesével letölthetők.

A felső Szűrés segítségével szűrhetünk a minták között, ellenőrizhetjük pl. az adott személyhez tartozó vagy a címkézetlen minták számát.

A konfigurációban beállított minimális mintaszámra vonatkozó feltételek teljesülésekor a rendszer üzenetet küld a címkézés és a tanítás megkezdésére.

![LIORA SpeakerID – Címkézési értesítés](../assets/speakerid_Labeling_message.webp)

#### Tanítás

![LIORA SpeakerID – Tanítás](../assets/speakerid_Model_Train.webp)

**Közös összehasonlítási terv**

Egy összehasonlítási terv készíthető, amellyel a későbbiekben újratanított modell vagy másik modell használata esetén a tanítás eredménye lemérhető.

A közös összehasonlítási terv létrehozása opcionális. Amennyiben a felhasználó nem kíván különböző modelleket objektíven összehasonlítani, a tanítás az összes címkézett személyminta felhasználásával is elvégezhető. Ebben az esetben nem áll rendelkezésre független tesztadatkészlet a felismerési pontosság méréséhez.

_A két tanítási mód összehasonlítása_

| Tulajdonság | Összehasonlítási terv nélkül | Összehasonlítási tervvel |
| --- | --- | --- |
| Tanítás indítható | 🟢 Igen | 🟢 Igen |
| Felhasznált minták | Összes címkézett személyminta | Kijelölt tanítási minták |
| Független tesztminták | 🔴 Nincsenek | 🟢 Vannak |
| Profiljelölt létrejön | 🟢 Igen | 🟢 Igen |
| Objektív modell-összehasonlítás | 🔴 Nem biztosított | 🟢 Azonos adatkészleten |
| Aktív felismerés változatlan marad | 🟢 Igen | 🟢 Igen |

Létrehozott összehasonlítási terv

![LIORA SpeakerID – Közös összehasonlítási terv](../assets/speakerid_Shared_comparsion_plan.webp)

**Tanítás**

A tanítás megkezdése a kiválasztott modellel. A tanítás állapotát az alsó részben láthatjuk. A tanítás nem aktiválja automatikusan a kész modellt, azt nekünk kell majd megtenni a Beállítás menüpont alatt.

#### Összevetés – 🚧 Fejlesztés alatt

![LIORA SpeakerID – Összevetés](../assets/speakerid_Compare1.webp)

A jelenlegi implementáció a támogatott felismerési modellek objektív összehasonlítására alkalmas. A különböző méretű tanítóadatkészletek összehasonlítása, a tanítás eredményességének időbeli követése és további modellek felvétele későbbi fejlesztési ciklusokban valósulhat meg.

#### Beállítás

![LIORA SpeakerID – Beállítás](../assets/speakerid_Model_setup.webp)

**Modellbeszerzés:** Jelenleg a használt CAMPPlus modell újabb verziójának letöltésére szolgál. A későbbiekben tervben van más modellek használata is.

**Előző működő modell és profil:** Visszaváltás egy régebbi, tanított és működő modellprofilra.

**Profiljelölt aktiválása:** Betanított modell–profil aktiválása. Fontos az aktiválás, különben a felismerés nem fogja használni! Sikeres aktiválás esetén a modell megjelenik az **Aktív modell és profil** mezőben.

#### Javasolt betanítási folyamat

1. Modell → Beállítás: ellenőrizd az elérhető és telepített modelleket. Szükség esetén töltsd le a katalógusból a megfelelő CAMPPlus-változatot. A letöltés integritásellenőrzött; az aktív modell nem változik.
2. Modell → Tanítás: válaszd ki a telepített modellt. Indíts kézi tanítást a címkézett mintákból; összehasonlításhoz előzetesen hozz létre közös felosztási tervet, és mindkét tanításnál ugyanazt használd.
3. A tanítás elkészíti az új profiljelöltet; az aktív felismerés nem cserélődik le. A folyamat követhető és megszakítható.
4. (Opcionális) Modell → Összevetés: válaszd ki a két, azonos terv alapján tanított jelöltet, és indíts kiértékelést. Az eredmény CSV-be exportálható.
5. Modell → Beállítás: a kiválasztott modell–profil párt kifejezett jóváhagyással aktiváld. Ha romlik a működés, használd az előző működő pár visszaállítását.

- A mintákat természetes használat közben gyűjtsd össze, lehetőleg a műholdhoz képest eltérő helyről kimondott ébresztőszóval. Ha türelmetlen vagy, ülj le elé, és ébreszd fel 10-szer! :)
- Több eszköz esetén ismételd meg a „mintaadást”, mivel az egyes eszközök audiobeállításai eltérhetnek egymástól.
- Hallgasd vissza a mintákat, és címkézd őket a Modell → Címkézés oldalon. Az `UNKNOWN` és `FALSE_TRIGGER` címke nem jelöl pozitív tanításhoz használható személymintát.
- Gyűjtsd a mintákat az alapértelmezett cél eléréséig: összesen 30 és személyenként 10 minta; a technikai minimum 3 érvényes hangminta személyenként. A mennyiség nem igazolja a minőséget.
- Szükség esetén szerezz be újabb modellt a Modell → Beállítás menüpontban.
- Tanítsd be a modellt, és használd a betanított értékekkel. A használat során látni fogod, hogy a modell mennyire képes felismerni az adott személyt, így a kevésbé felismert beszélőt később célzott mintavétellel segítheted, akár eszközspecifikusan is.
- Tanítsd újra a modellt, amikor úgy gondolod. Az újratanítás során a meglévő tanítási beállítások mentésre kerülnek és megőrződnek. Hasonlítsd össze a két modell eredményét, és jobb felismerés esetén aktiváld az új tanítást.

### Szolgáltatások

![LIORA SpeakerID – Szolgáltatások](../assets/speakerid_Services.webp)

Önálló HA-hozzáférés – Családleíró közzététele hangfelismerés nélkül kapcsoló: a Családleíró közzétételének engedélyezése vagy tiltása a HA felé.

A következő blokk az alkalmazás állapotát mutatja a már fentebb részletezett állapotciklus alapján.

Takarítási előnézet – az automatikus takarítás állapotát mutatja a tárban szereplő minták állapota szerint:

| Minta állapota | Jelentés |
| --- | --- |
| Védett | Olyan hangminták, amelyeket a mintatár takarítási funkciója nem törölhet, függetlenül a koruktól.<br/>Ide tartoznak:<br/>- A címkével rendelkező hangminták, beleértve az UNKNOWN és FALSE_TRIGGER címkéket is.<br/>- A korábbi modelltanításokban felhasznált minták.<br/>- A modell-összehasonlításhoz és validációhoz kijelölt minták.<br/>- Az éppen felismerési feldolgozás alatt álló minták (átmenetileg).<br/>- A nem szabványos nevű vagy nem értelmezhető rögzítési dátumú minták (elővigyázatosságból).<br/>A címke eltávolítása önmagában nem szünteti meg a védettséget, ha a mintára korábbi tanítás vagy összehasonlítás továbbra is hivatkozik. |
| Megőrzött címkézetlen | Olyan nem védett, címkézetlen hangminták, amelyek még nem érték el a beállított megőrzési idő határát.<br/>Ezek továbbra is rendelkezésre állnak meghallgatásra, címkézésre és későbbi tanításra.<br/>Az alapértelmezett megőrzési idő 30 nap. |
| Takarítható címkézetlen | Olyan címkézetlen hangminták, amelyek megőrzési ideje lejárt, és amelyekre semmilyen védelmi feltétel nem vonatkozik.<br/>Ezek kézi vagy automatikus mintatár-takarítással törölhetők. |

_Példa 30 napos megőrzési idő esetén:_

| Hangminta | Kor | Besorolás |
| --- | --- | --- |
| APA címkével | 90 nap | 🟢 Védett |
| FALSE_TRIGGER címkével | 60 nap | 🟢 Védett |
| Címkézetlen, korábbi tanításban szerepelt | 60 nap | 🟢 Védett |
| Címkézetlen | 12 nap | 🔵 Megőrzött |
| Címkézetlen | 45 nap | 🟠 Takarítható |

Mintatár export – a teljes tartós hangmintatárat exportálja, annak pillanatnyi állapotában.

_Mi kerül az exportba:_

| Adat | Exportálásra kerül? |
| --- | --- |
| Címkézett hangminták | 🟢 Igen |
| Címkézetlen hangminták | 🟢 Igen |
| Korábbi tanításokban felhasznált minták | 🟢 Igen |
| UNKNOWN és FALSE_TRIGGER minták | 🟢 Igen |
| Takarítható, de még nem törölt minták | 🟢 Igen |
| Címkeadatbázis | 🟢 Igen |
| Ideiglenes hangminták | 🔴 Nem |
| Felismerési modellek (ONNX) | 🔴 Nem |
| Betanított személyprofilok | 🔴 Nem |
| Családleíró és preferenciák | 🔴 Nem |
| Alkalmazásbeállítások | 🔴 Nem |

## A mintagyűjtő API

A firmware végpontja `http://<HA-IP>:1824/api/speaker/sample` (konténer: 8124).

POST: `application/octet-stream`, 16 kHz, 16 bit, mono PCM, max. 160 000 bájt/5 s; `X-Device-ID` kötelező, `X-Wake-Word` opcionális.

Az alkalmazás naplóállományában látható üzenetek:

- HTTP 200 = sikeres, csak fogadási státusz
- HTTP 403 = tiltott eszköz
- HTTP 422 = nem feldolgozható minta
- HTTP 507 = kritikus tárhely

A minta elvárt értékei:

| Paraméter | Elvárt érték |
| --- | --- |
| Mintavételi frekvencia | 16 000 Hz |
| Csatornák száma | 1 (mono) |
| Felbontás | 16 bit PCM |
| Minimális időtartam | 1 másodperc |
| Minimális RMS jelszint | 0,001 |
| Mintaértékek | Véges számok |

Az Ingress kezelőfelület külön 8099-es portot használ.

**A fogadóportot ne tedd internetre: az eszközlista megadása nem egyenlő kriptográfiai hitelesítéssel.**

## Szakácskönyv

### Saját MWW_SpeakerID bekötése ESPHome alatt

<a name="firmware"></a>

A gyári ESPHome `micro_wake_word` (MWW) komponense az ébresztőszó felismerését végzi, de nem továbbítja annak hangmintáját a SpeakerID_HA számára. Ezért szükséges a saját `micro_wake_word_speaker_ID` komponens használata. A komponens az ébresztéshez tartozó rövid PCM-hangmintát a normál Assist pipeline működésével párhuzamosan küldi el a SpeakerID_HA mintagyűjtő API-jára. A hangasszisztens működése nem függ a SpeakerID_HA elérhetőségétől vagy a felismerés eredményétől.

A fejlesztői tesztek alapján az ESPHome 2026.10.2, 2026.11.3 és 2026.12.1 verzióihoz tesztelt, verziózott komponensváltozatok érhetők el. Ez nem jelenti azt, hogy az adott verziócsalád minden kiadása kompatibilis. A közzétett komponensek és az ellenőrzött verziók aktuális állapotát a [kompatibilitási táblázat](../../esphome/COMPATIBILITY.md) tartalmazza.

**Verziókövetés:** jegyezd fel a firmware fordításához használt pontos ESPHome-verziót, és az ahhoz illeszkedő komponens Git-hivatkozását (`ref`). Célszerű konkrét commitot vagy kiadási taget rögzíteni, a `refresh: never` beállítással. ESPHome-frissítés előtt ellenőrizd a kompatibilitást, és őrizd meg a működő firmware konfigurációját; új verzióra csak sikeres fordítás és működési teszt után válts. A HA-alkalmazás és az ESPHome-komponens verziókezelése egymástól független.

Az alábbi példa egy meglévő, működő, ESPHome 2026.11.3 verziójú, PSRAM-mal rendelkező ESP32 Assist műholdhoz készült. A saját eszközödön a HA IP-címét, az eszközazonosítót és az MWW azonosítóját a firmware-edhez igazítsd.

```yaml
# Fragment for an existing ESPHome 2026.11.3 Assist satellite (ESP32 with PSRAM).
# Merge into existing sections; replace host, capture ID and MWW ID as required.
substitutions:
  speaker_id_url: "http://HA_IP:1824/api/speaker/sample"
  speaker_id_device: "studysat"

external_components:
  - source:
      type: git
      url: https://github.com/Csernobog/SpeakerID_HA
      ref: e9bd8acf6a19f46704efa5b8349c2a365c21fa2e
      path: esphome/components/micro_wake_word_speaker_ID/2026.11
    components: [micro_wake_word]
    refresh: never

esphome:
  on_boot:
    priority: -100
    then:
      - lambda: |-
          id(mww).enable_sample_capture(
            "${speaker_id_url}",
            "${speaker_id_device}"
          );
```

### HA automatizmusok

A SpeakerID_HA műholdanként egy MQTT Discovery szenzort tesz elérhetővé. Az entitás neve HA-tól függhet, például `sensor.studysat_speakerid_ha_speaker_id`. A szenzor állapota a `speaker_id`; az attribútumok a felismerési eseményből származnak.

```yaml
icon: mdi:account-voice
friendly_name: studysat SpeakerID HA Speaker ID
speaker_id: PERSON_1
best_candidate: PERSON_1
score: 0.6724
margin: 0.3332
scores:
  PERSON_1: 0.6724
  PERSON_2: 0.3392
  PERSON_3: 0.2851
threshold: 0.65
min_margin: 0.05
calibrated: false
processing_ms: 518.2
device: studysat
sample_id: 304895770ffebc12c677
last_speak: '2026-12-27T10:18:39.650865+00:00'
sample_retained: true
model_id: campplus_pooling_fix
bundle_id: campplus_pooling_fix-run-20261219T151001Z-4c3ee6edad9c-c09e9a6c357885bf3bc4768adfa33164c357b17d7a0e2f1e4f0b9eebab4409ef
display_name: Person_1
preferences:
  calendar_entity: calendar.person_1
  prefered_room: work_room
  email: person1@email.com
  avatar: /www/SpeakerID_HA/default.jpg
assist_satellite_entity_id: assist_satellite.studysat_respeaker_studysat_assist_segedallomas
```

| Attribútum | Jelentés |
| --- | --- |
| `speaker_id` / `best_candidate` | Elfogadott személyazonosító vagy UNKNOWN; a legjobb jelölt még nem elfogadott személy. |
| `score` / `margin` / `calibrated` | Hasonlóság, jelöltek közötti különbség, kalibráltság. |
| `last_speak` / `sample_id` | Legutóbbi megfigyelés időpontja és mintaazonosítója. |
| `processing_ms` / `sample_retained` | Helyi feldolgozási idő ezredmásodpercben; a minta tartósan mentésre került-e. |
| `assist_satellite_entity_id` | A konfigurált, pontos forrásműhold entitásazonosítója, ahonnan az ébresztőszó érkezett. |
| `display_name` / `preferences` | Elfogadott aktuális személy megjelenítési neve és közzétett preferenciái. |

Az Assist és a SpeakerID_HA futása párhuzamos, és a felismerés – méréseim szerint – lényegesen gyorsabban lezajlik, mint az automatizmus indulása, de ez nem garantált. Ekkor az automatizmus indulásakor még az előző eredmény lehet a szenzorban, szükség esetén feltételes, időkorlátos várakozás kell az új eredményre.

### Példák

#### 1. példa: személyre szabott megszólítás

Ez a példa bármilyen beszélgetési parancshoz és HA-művelethez felhasználható. A felismerés eredménye kizárólag a válasz megszólítását módosítja, a művelet végrehajtását nem befolyásolja.

A `trigger.satellite_id` alapján automatikusan megkeresi a parancsot fogadó műhold SpeakerID-szenzorát, pontosan egy egyező szenzor esetén egyszer olvassa ki annak attribútumait, majd ellenőrzi a forrást, a felismerés eredményét és a 15 másodperces frissességi ablakot. Sikeres felismerésnél a Család → Személy menüpontban beállított megjelenítési nevet használja; egyébként megszólítás nélkül válaszol. A frissességi ablak közelítő ellenőrzés, nem hitelesítés, és nem garantálja az adott ébresztéshez tartozó felismerést.

A YAML-példában cseréld ki az `Any command` beszélgetési parancsot és az `Any action` jelölésű, nulla másodperces várakozást a saját parancsodra és műveleteidre. Az `OK` válaszszöveget is tetszőlegesen módosíthatod (pl. „Rendben”). Így például a válasz „Rendben Apa!” vagy, ha nincs érvényes felismerés, egyszerűen „Rendben!” lesz.

[Személyre szabott megszólítás – YAML-példa](../../speakerid_ha/examples/automation_personalized_response.yaml)

#### 2. példa: „Mi van a naptáramban?”

Hozd létre a `calendar_entity` típusú definíciót `calendar` domainnel, kapcsold be a közzétételt, és rendelj a személyekhez naptárat. A melléklet Gitben rögzített YAML-példája a `trigger.satellite_id` alapján pontosan egy egyező szenzort keres, egyszer olvassa ki annak attribútumait, ellenőrzi a forrást, a 15 másodperces frissességi ablakot és a naptár meglétét, majd lekéri az aktuális napi eseményeket, és szöveges formában hallhatóan felsorolja azokat.

[Naptáras példa](../../speakerid_ha/examples/automation_calendar.yaml)

#### 3. példa: Preferenciák lekérdezése a SpeakerID_HA-tól független, más automatizmusokban

Az önálló lekérdezéshez a Szolgáltatások → Önálló HA-hozzáférés bekapcsolása (alapból ki van kapcsolva), a definíció Közzététel automatizáláshoz / engedélyezett önálló HA-hozzáféréshez kapcsolója és hozzárendelés szükséges.

A telepített alkalmazás létrehoz egy `sensor.speakerid_ha_family_descriptor` szenzort, melynek állapotai: `ready`, `disabled`, `error`. Az Önálló HA-hozzáférés kikapcsolása nem törli a HA-előzményeket és nem állítja le a műholdankénti felismerést, csak a szenzor nem frissíti magát. A nem retained (nem tartósított) adatok időszakosan frissülnek, és 60 s után lejárnak.

Példa: „person” (személy megnevezése) – „favorite_radio” (preferencia megnevezése) olvasása a `family_descriptor`-ból Jinjával:

```jinja
{% set entity = 'sensor.speakerid_ha_family_descriptor' %}
{% set persons = (state_attr(entity, 'persons') or {}) if is_state(entity, 'ready') else {} %}
{{ persons.get('PERSON_1', {}).get('favorite_radio', '') }}
```

## Hibakezelés

| Tünet | Ellenőrizd |
| --- | --- |
| Nincs minta | A műhold firmware-ének támogatása, helyes IP-cím/port, pontos X-Device-ID és engedély, APP állapot és napló: HTTP 403: nincs engedély; HTTP 422: nem feldolgozható minta; HTTP 507: tárhelyvédelem. |
| UNKNOWN túl gyakran | Hallgasd vissza a mintákat; ellenőrizd a címkéket, a zajt, a mikrofont, a személyenkénti mennyiséget és az aktív profilt. Ne csökkentsd automatikusan a küszöböt. |
| Nincs MQTT-szenzor | Broker címe/portja/hitelesítése, MQTT-integráció, kapcsolati állapot, Discovery; ébreszd újra a műholdat. |
| Hiányzó preferencia | A személy, a hozzárendelés, a definíció Közzététel automatizáláshoz / engedélyezett önálló HA-hozzáféréshez kapcsolója, aktuális felismerés és a célentitás/terület létezése. |
| Modellhiba / hash-eltérés | Csak ellenőrzött modell és hozzá illeszkedő profil használható. Ne írd felül az ellenőrzést; szükség esetén állítsd vissza az előző párt. |
| Betelt a mintatár | Szolgáltatások: mintatár korlátja, fizikai szabad hely, védett minták. Exportálás és jóváhagyott takarítás; ne töröld kézzel a hivatkozott fájlokat. |

## Adatvédelem és biztonság

- A hangminták, profilok, embeddingek és személyes preferenciák bizalmasak lehetnek. A háztartás tagjait tájékoztasd a mintagyűjtésről; vendégeknél is számolj adatkezeléssel.
- Ne publikálj hangfájlt, címkefájlt, biometrikus profilt, tokeneket vagy jelszavakat. A mentéseket és exportokat kezeld privátként!
- Felvételről visszajátszott hang, téves felismerés vagy későn érkező MQTT-adat félrevezetheti a rendszert. **Ajtónyitást, vásárlást, riasztó kikapcsolását és bizalmas adatokhoz hozzáférést ne engedélyezz pusztán SpeakerID alapján.**

## Hibajelentés

A fejlesztés során igyekeztem minden lehetséges tesztelést elvégezni, de lehetnek hibák. A hiba bejelentéséhez mindenképpen add meg az alábbi adatokat: alkalmazásverzió, architektúra, HA/ESPHome-verzió, reprodukciós lépések, várt és tényleges eredmény, anonimizált naplórészlet. Ne csatolj privát hangmintát vagy hitelesítő adatot. A hiba bejelentése korlátozódjon a SpeakerID_HA hibáira, saját automatizmusok „miért nem működik” jellegű hibáit kérlek, ne posztold.
