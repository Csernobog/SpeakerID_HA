# LIORA SpeakerID – Felhasználói útmutató 

![LIORA SpeakerID – személyre szabott hangasszisztens, szemléltető példa](../assets/speakerid-header.webp)

## Rendszerfelépítés
A SpeakerID a „ki beszélt?” kérdésre válaszol; az Assist STT a „mit mondott?” kérdésre.<br/> A kompatibilis műhold rövid PCM-ébresztési mintát küld párhuzamosan a normál Assist pipeline mellett. A HA App helyben menti és CAMPPlus modellel dolgozza fel a kapott mintát, majd MQTT-n adja át a felismerés eredményét, és az engedélyezetten publikálandó preferenciákat - nincs szükség külső LLM-re.<br/> Az ESPHOME gyári MWW komponensével létrehozott Assist Satellite önmagában nem küld ilyen mintát, mindenképpen szükséges a SpeakerID_HA-hoz fejlesztett saját MWW komponens használata. (lásd késöbb)
## Müködési modell
![A SpeakerID és az Assist STT párhuzamos működésének ábrája](../assets/speakerid-pipeline-hu.webp)

*A párhuzamos feldolgozás szemléltetése. A SpeakerID a rövid ébresztési hangmintát elemzi; az Assist STT a kérés hanganyagát írja át szöveggé, a parancs értelmezése a következő lépésben történik. A SpeakerID nem blokkolja az Assist működését, eredménye később is érkezhet, vagy UNKNOWN lehet.*
## Szükséges környezet
- HAOS vagy Supervisor által kezelt Apps környezet
- MQTT broker és HA MQTT integráció (pl. Mosquito)
- a sattelitekhez [kompatibilis firmware](../../esphome/COMPATIBILITY.md) szükséges.</BR> A manifest ARM64 és AMD64 architektúrát jelöl.

## Telepítés
### Automatikus telepítés
[HA App repository hozzáadása](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FCsernobog%2FSpeakerID_HA) </br>
### Kézi telepítés
Beállítások → Apps → Install app → Repositories, és add hozzá: URL: `https://github.com/Csernobog/SpeakerID_HA`</BR>Válaszd a LIORA SpeakerID alkalmazást, majd  telepítsd.</br>  A Supervisor helyben készíti el a szükséges az image-et. </br>
## Az app beállítása
állítsd be az MQTT brokert, indítsd, majd nyisd meg a webes felületet.
Devices: válaszd ki az Assist Satellite entitást, add meg a firmware pontos X-Device-ID értékét, és engedélyezd a mintafogadást. Új telepítés alapból minden műholdat tilt. Használj betűket/számokat vagy kötőjelet, pl. `study-sat`; ebben a verzióban az aláhúzásos capture ID a fájlnév feldolgozása miatt kerülendő. A firmware végpontja `http://<HA-IP>:1824/api/speaker/sample` (konténer: 8124). POST: application/octet-stream, 16 kHz, 16 bit, mono PCM, max. 160000 bájt/5 s; X-Device-ID kötelező, X-Wake-Word opcionális. HTTP 200 = fogadás, nem helyes felismerés. 403 = tiltott eszköz. 507 = kritikus tárhely. Az Ingress kezelőfelület külön 8099-es portot használ. A fogadó portot ne tedd internetre: az eszközlista nem kriptográfiai hitelesítés.

## Kezelőfelület és Family Descriptor
A fejléc fülváltáskor is mutatja a futási állapotot, App Health, MQTT, modellt és utolsó felismerést, pontszámmal. HU/EN nyelv és HA téma követése; nyelvváltás előtt mentsd az űrlapot.
- Family / Person: stabil belső ID (pl. PERSON_A), megjelenítési név, alias. UNKNOWN és FALSE_TRIGGER foglalt; hivatkozott személy törlése védett.
- Preferences: definíció stabil kulccsal. HA entity (opcionális domain), HA area, vagy nem üres általános egy soros string (max. 2048 karakter).
- Family / Mapping: személyhez érték rendelése; Disconnect csak a hozzárendelést bontja. Publish a HA/MQTT adatátadást szabályozza, Family sharing a későbbi kontextusfeloldás metaadata, nem jogosultság.
- Devices: felderítés, azonosító, engedélyezés.
- Model / Labeling, Train, Compare, Setup: címkézés, tanítás, összehasonlítás, modellbeszerzés, aktiválás és rollback.
- Services: önálló Family Descriptor, mintatár, export, takarítás.

Életciklus: SETUP_REQUIRED (nincs engedélyezett műhold), COLLECTING (nincs személy), MAPPING_AVAILABLE (nincs működő felismerési profil), FULL_CONTEXT (engedélyezett műhold, személyek, működő felismerés). MQTT állapota ettől független.

## Hangminták és tanítás
A mintákat természetes használat közben gyűjtsd, hallgasd vissza és címkézd a Model / Labeling oldalon. UNKNOWN és FALSE_TRIGGER nem pozitív tanító személy. Alapértelmezett cél 30 összes és 10 személyenként, technikai minimum 3 érvényes hangminta személyenként. A mennyiség nem igazolja a minőséget.
Model / Setup: szükség esetén hash-ellenőrzött CAMPPlus modell beszerzése. Train: jelölt profil tanítása, aktív felismerés cseréje nélkül. Compare: azonos felosztási tervből tanított két jelölt ismert személyű, tanításból kizárt mintákon; CSV exportálható. Címkejavítás után új terv kell. Setup: ellenőrzött modell-profil pár kifejezett aktiválása, szükség esetén visszaállítása. Score hasonlósági érték, margin a két legjobb jelölt különbsége (alapérték 0.65/0.05). Nem valószínűség vagy hitelesítés.

## Szakácskönyv – HA automatizmusok
A műholdhoz tartozó MQTT szenzor állapota a speaker_id; attribútumai között best_candidate, score, margin, calibrated, last_speak, sample_id, device, processing_ms, sample_retained, assist_satellite_entity_id, display_name és preferences szerepelhet. Az entitásnév a HA-tól függ.
Az Assist és SpeakerID párhuzamos: az automatizmus indulásakor még az előző eredmény lehet a szenzorban. Szükség esetén feltételes, időkorlátos várakozás kell az új eredményre. Ellenőrizd a forrásműholdat és a frissességet; a frissesség önmagában nem bizonyítja az aktuális megszólaláshoz tartozást. UNKNOWN, több találat vagy timeout esetén semleges válasz legyen.
[Naptáras példa](../../speakerid_ha/examples/automation_calendar.yaml): calendar_entity definíció, calendar domain, Publish, személyenként nem érzékeny tesztnaptár. Hangfelismerés alapján ne engedélyezz érzékeny adatot.

Önálló lekérdezéshez Services / Standalone HA access bekapcsolása (alapból ki), a definíció Publish kapcsolója és hozzárendelés szükséges. A Family Descriptor szenzor persons attribútumából olvasható:
```jinja
{% set entity = 'sensor.speakerid_ha_family_descriptor' %}
{% set persons = (state_attr(entity, 'persons') or {}) if is_state(entity, 'ready') else {} %}
{{ persons.get('PERSON_A', {}).get('favorite_radio', '') }}
```
Állapotok ready, disabled, error. A nem retained adat időszakosan frissül, 60 s után lejár. A kikapcsolás nem törli a HA előzményeket és nem állítja le a műholdankénti kontextust. Ne publikálj titkokat.

## Tárhely és mentés
NORMAL: normál gyűjtés. WARNING: közel a kvóta/tartalék. PROTECTED: tartós mentés leáll, ha van működő motor, ideiglenes mintából felismerhet. CRITICAL: új felvétel elutasítva (507). Alapértékek: WAV-kvóta 1024 MiB, tartalék 1024 MiB, címkézetlen megőrzés 30 nap, automatikus takarítás ki. Takarítás előtt előnézet és jóváhagyás, csak jogosult lejárt címkézetlen, tanításban nem hivatkozott minták törölhetők. A ZIP mintatár-export, nem teljes App-mentés.
Mentésnél a HA App konfigurációja, /data, modellek, profilok és metaadatok szükségesek. Lokális telepítés és repositoryból telepített App más azonosító; ne töröld a korábbit, ne futtasd egyszerre ütköző porttal vagy MQTT kliensazonosítóval.

## Hibakezelés és adatvédelem
Nincs minta: firmware, végpont, pontos ID, engedély, App Health, log. UNKNOWN: minta minősége, helyes címke, aktív modell/profil, küszöb. Nincs MQTT-szenzor: broker, hitelesítés, HA MQTT integráció és felismerés. Hiányzó preferencia: hozzárendelés, Publish, friss felismerés.
A hangminták, embeddingek és személyes profilok érzékeny adatok. Mintagyűjtés tájékoztatással és hozzájárulással. Ne csatolj privát mintát, címkéket, profilokat, tokeneket vagy jelszót GitHub hibajelentéshez. Reprodukálható hibához verzió, architektúra, HA/ESPHome verzió, lépések, várt/tényleges eredmény és anonimizált napló szükséges.
**A SpeakerID nem hitelesítés.** Ajtónyitás, vásárlás, riasztó kikapcsolás és bizalmas adatok elérése nem alapozható kizárólag hangazonosításra.

[Kiadási tesztek](../RELEASE-TEST.md) · [EN](../en/README.md)
