# LIORA SpeakerID – Felhasználói útmutató 

![LIORA SpeakerID – személyre szabott hangasszisztens, szemléltető példa](../assets/speakerid-header.webp)

## Rendszerfelépítés
A SpeakerID_HA a „ki beszélt?” kérdésre válaszol; az Assist STT a „mit mondott?” kérdésre.<br/> A kompatibilis műhold rövid PCM-ébresztési mintát küld párhuzamosan a normál Assist pipeline mellett. A HA App helyben menti és CAMPPlus modellel dolgozza fel a kapott mintát, majd MQTT-n adja át a felismerés eredményét, és az engedélyezetten publikálandó preferenciákat - nincs szükség külső LLM-re. A felismerés eredményét a satelit eszköz saját feilsmerő szenzorjában publikálja. A szenzor tartalmát nem menti el, a HA újraindítása törli az utolsó felismerés adatait.<br/>
Az ESPHOME gyári MWW komponensével létrehozott Assist Satellite önmagában nem küld ilyen mintát, mindenképpen szükséges a SpeakerID_HA-hoz fejlesztett saját MWW komponens használata. (lásd késöbb)
## Müködési modell
![A SpeakerID és az Assist STT párhuzamos működésének ábrája](../assets/speakerid-pipeline-hu.webp)

*A párhuzamos feldolgozás szemléltetése. A SpeakerID a rövid ébresztési hangmintát elemzi; az Assist STT a kérés hanganyagát írja át szöveggé, a parancs értelmezése a következő lépésben történik. A SpeakerID nem blokkolja az Assist működését, eredménye később is érkezhet, vagy UNKNOWN lehet.*
## Szükséges környezet
- HAOS vagy Supervisor által kezelt Apps környezet
- MQTT broker és HA MQTT integráció (pl. Mosquitto)
- a satelitekhez [kompatibilis firmware](../../esphome/COMPATIBILITY.md) szükséges.<br/>

A manifest ARM64 és AMD64 architektúrát jelöl.

## Telepítés
### Automatikus telepítés
[![Add the app repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FCsernobog%2FSpeakerID_HA)
### Kézi telepítés
Beállítások → Apps → Install app → Repositories, és add hozzá: URL: `https://github.com/Csernobog/SpeakerID_HA`<br/>Frissítsd az alkalmazásokat (jobb felső gomb), majd válaszd a LIORA SpeakerID alkalmazást, és telepítsd.<br/>  A Supervisor helyben készíti el a szükséges az image-et. <br/>

## Első indítás és az app beállításai
![LIORA SpeakerID – App](../assets/speakerid_App.webp)
Sikeres telepítés után az alkalmazás a gyárilag beállított konfigurációs értékekkel indul el. (MQTT nincs beállítva!) Ezek a késöbbíekben a Configuration menüben bármikor módosíthatóak:
- MQTT beállítások<br/> mqtt_host, mqtt_port, mqtt_user, mqtt_password, mqtt_prefix
- Modell beállítások:<br/> threshold: felismerési küszöb, margin: elválasztási küszöb

- auto_download_model: ON/OFF
- daily_summary: ON/OFF napi összefoglaló (gyüjtött/cimkézett minták - javaslatok)

- Tanítással kapcsolatos beállítások:<br/>
-- sample_goal: tanításhoz szükséges minimális minták javasolt száma<br/>
-- person_goal: személyenkénti minták javasolt száma tanításkor<br/>
-- max_quota_mb: app álltal elfoglalható lemezterület ( autómatikus takarításhoz - lásd késöbb)<br/>
-- free_reserved_mb: HA minimális szabad lemezterület megadása ( automatikus takarításhoz - lásd késöbb)<br/>
-- unlabeled_retention_days: cimkézetlen minták megörzése napokban<br/>
-- auto_cleanup: ON/OFF - automatikus takarítás kapcsoló - lásd késöbb<br/>

- Hálózati beállítások: a minták fogadásához szükséges API port beállítása (alapértelmezett: 1824).<br/>

A módosítások minden esetben újraindítják az app-ot, a mentés után.


## Kezelőfelület
A kezelőfelület a app Open Web UI gombjának megnyomásával érhető el.<br/>
### Fejléc
![LIORA SpeakerID – Header](../assets/speakerid_Header.webp)
A felső rész a fejléc, amely minden állapotban látható és a következő adatokat tartalmazza:<br/> Működési állapotot, App állapot, Modell, MQTT állapot<br/>
Alatta az utolsó felismert személy azonosítója pontszámmal - vagy UNKNOWN, az utosló mintát beküldő eszköz azonosítója, és a felismerés időtartama, valamint egy időbélyeg<br/> HU/EN nyelvváltás - előtte mentsd az űrlapot! <br/>
More info gomb a rendszer müködési paramétereiről ad bővebb tájékozatást:
![LIORA SpeakerID – More Info popup](../assets/speakerid_Moreinfo.webp)

#### Az App működési állapotai:<br/> 
| Állapot | Jelentés |
| --- | --- |
| SETUP_REQUIRED | nincs engedélyezett műhold, nincs mintagyűjtés |
| COLLECTING | mintagyüjtés müködik,nincsenek személyek megadva |
| MAPPING_AVAILABLE | minták cimkézése müködik, nincs tanított profil |
| FULL_CONTEXT | működő felismerés |
#### Az App egészségi állapotai:<br/>
| Állapot | Jelentés |
| --- | --- |
| NORMAL | Mintamentés és felismerés normál módon<br/>
| WARNING | Ugyanaz a működés, de HA figyelmeztetés. A WAV-kvóta 80%-ánál vagy a szabad tartalék kétszeresét elérve<br/>
| PROTECTED | Tartós mintagyűjtés leáll. Tanított motorral ideiglenes WAV-ból felismerhet; Az új mintákat automatikusan törli a felsimerés után  Új modellműveletek tiltottak (Letöltés, váltás, tanitás). Takarítás lehetséges<br/>
| CRITICAL | Új felvétel és felismerés is elutasítva (HTTP 507). Takarítás lehetséges |

### A Menü egyes elemei:
### Család

A család menüpont további két menüpontot tartalmaz:
#### Személy
Azon személyek létrehozása, akiket az Appnak meg kell majd ismernie hang alapján, az elhangzott ébresztőszó használatakor<br/>
![LIORA SpeakerID – Family](../assets/speakerid_Family1.webp)
| Mező | Jelentés |
| --- | --- |
|**Internal_ID**| belső azonosító - LISTA elem (üres választása esetén új elemet lehet létrehozni) |
|**New identifier**| új egyedi azonosító |
|**Display name**| képernyőn megjelenő név |
|**Forms of address**| megszólítás (több is lehet vesszővel elválasztva)|
|**Delete**| Személy törlése. A törlés nem szabadítja fel az egyedi azonosítót, csak nem használja tovább|
|**Save**|  Mentés |
#### Összerendelés
Személyes preferenciák megadása, amiket sikeres felismerés esetén a rendszer publikál a felismerő szenzorban. További leírást lásd a következő részben.
### Preferenciák
A rendszer sikeres felismerés esetén képes egyénileg engedélyezett preferenciák továbbítására is. Ilyen lehet például személyes HA entitás (naptár,lámpa stb), egy személyes HA helyiség, vagy közvetlenül a HA-ból nem kiolvasható érték, melyet string formában kezelünk max. 2048 karakterig (email cím, profilkép stb.) Ezek alapján a felhasználó teljesen szabad kezet kap, a sikeres felismerés utáni folyamatainak felépítésében. Lásd pl. Szakácskönyv - Naptár automatizmus<br\>
![LIORA SpeakerID – Family](../assets/speakerid_Preferences.webp)
| Mező | Jelentés |
| --- | --- |
| **Preference key**| belső azonosító - LISTA elem (üres választása esetén új elemet lehet létrehozni) |
| **Label** | új egyedi azonosító |
| **Target type** | HA entitás, HA hely, vagy string |
| **Description** | Preferencia rövid leírása |
| **Notes** | Megjegyzés |
| **Entity domain** | opcionális HA entitás domain. pl. light, switch stb. Személyes összerendeléskor felhozza az összes ide tartozó entitást |
| **Publish to automation** | Preferencia publikálása a HA sensor.speakerid_ha_family_descriptor szenzorba. |
| **Delete** | Preferencia törlése. A törlés nem szabadítja fel az egyedi azonosítót, csak nem használja tovább |
| **Save** |  Mentés |<br/>

A létrehozott  preferenciákat a már fentebb említett Család - Összerendelés menüpontban tudjuk személyekhez kapcsolni, és itt lehet az értéket is beállítani.
![LIORA SpeakerID – Family](../assets/speakerid_Preferences_mapping.webp)
| Mező | Jelentés |
| --- | --- |
| Person | LISTA - kiválaszott személy azonosítója |
| Preference key | LISTA - Preferencia azonosító |
| HA target or String Label | **Itt válaszd ki vagy add meg a preferencia értékét** |
| Personal Note | Személyes megjegyzés |
| Share with family | Preferencia megosztása a családdal  - késöbbi tervezett fejlesztés (name-based-resolution: person1 ask person2 calendar events) |
| Connect | Preferencia és Személy összekapcsolása (Save, Edit&Save) |
| Disconnect | Preferencia és Személy kapcsolatának bontása - a preferenciát az adott személy nem publikálja felismeréskor |
| Person details | Popup ablak a kiválasztott személy összes beállított preferenciájával |
### Eszközök
![LIORA SpeakerID – Family](../assets/speakerid_Devices.webp)
Az oldalon a HA alatt nyílvántartott Assist Satelitek listája, neve és állapota látható. ( A program nem csak az online sateliteket listázza, azok is megjelennek, amik regisztrálva vannak de pillanatnyilag nem elérhetőek)<br/>
A Firmware-X-Device-ID alapértelmezésben az eszköz neve, de bármi másra megváltoztatható -  a SpeakerID_HA api ez alapján azonosítja és menti el a kapott mintákat - [meg kell egyezzen az eszköz firmware-ban beállított értékkel](#firmware). <br/>
Az "Enabled" kapcsoló az adott eszköz mintáinak fogadását szabályozza, bekapcsolt állapotban az API elfogadja, menti és feldolgozza a mintát ( HTTP 200 válasz ) - kikapcsolt állapotban elutasítja azt (HTTP 403 válasz)<br/>
Save - a változtatások elmentése
### Modell
![LIORA SpeakerID – App](../assets/speakerid_Modell1.webp)
#### Labeling
Az elmentett minták visszahallgatására és személyhez rendelésére szolgál. Az Unknown és False Trigger minta nem pozitív tanító személyt jelöl. False Trigger lehet egy ébresztőszó szándékolt kimondása nélküli satelit indulás pl. TVben hallott szöveg miatt. Az egyes minták saját megjegyzéssel is elláthatóak, a három pontra kattintva egyesével letölthetőek.<br/>
A felső Filter segítségével szürhetünk a minták között, ellenőrizhetjük pl. egy adott személyhez tartozó minták számát, vagy a cimkézettlen minták számát.<br/>
A konfigurációban beállított minimum mintaszám feltételek elérésekor a rendszer üzenetet küld a cimkézés és tanítás megkezdésére. 
![LIORA SpeakerID – App](../assets/speakerid_Labeling_message.webp)
#### Train
![LIORA SpeakerID – App](../assets/speakerid_Model_Train.webp)
**Shared Comparsion Plan**<br/>

Egy összehasonlítási terv készíthető, amivel a későbbiekben ]jratanított modell, vagy másik modell használata esetén a tanítás eredménye lemérhető.<br/>
A Shared Comparison Plan létrehozása opcionális. Amennyiben a felhasználó nem kíván különböző modelleket objektíven összehasonlítani, a tanítás az összes címkézett személyminta felhasználásával is elvégezhető. Ebben az esetben nem áll rendelkezésre független tesztadatkészlet a felismerési pontosság méréséhez.<br/>

_A két tanítási mód összehasonlítása_<br/>
| Tulajdonság | Comparison Plan nélkül | Comparison Plannel |
| --- | --- | --- |
| Tanítás indítható | 🟢 Igen | 🟢 Igen |
| Felhasznált minták | Összes címkézett személyminta | Kijelölt tanítási minták |
| Független tesztminták | 🔴 Nincsenek | 🟢 Vannak |
| Candidate profil létrejön | 🟢 Igen | 🟢 Igen |
| Objektív modell-összehasonlítás | 🔴 Nem biztosított | 🟢 Azonos adatkészleten |
| Aktív felismerés változatlan marad | 🟢 Igen | 🟢 Igen |

Létrehozott összehasonlítási terv
![LIORA SpeakerID – App](../assets/speakerid_Shared_comparsion_plan.webp)

**Train**<br/>
A tanítás megkezdése a kiválasztott modellel. A tanítás állapotát az alsó részben láthatjuk. A tanítás nem aktiválja automatikusan a kész modellt, azt nekünk kell majd megtenni a Setup menüpont alatt.

#### Compare🚧 Fejlesztés alatt
![LIORA SpeakerID – App](../assets/speakerid_Compare1.webp)
A jelenlegi implementáció a támogatott felismerési modellek objektív összehasonlítására alkalmas. A különböző méretű tanítóadatkészletek összehasonlítása, a tanítás eredményességének időbeli követése és további modellek felvétele későbbi fejlesztési ciklusokban valósulhat meg.

#### Setup
![LIORA SpeakerID – App](../assets/speakerid_Model_setup.webp)

**Modelbeszerzés:**: Jelenleg a használt CAMPPlus model újabb verziójának letöltésére szolgál. A késöbbiekben tervben van más modellek használata is. <br/>
**Aktív / Előző model**: Visszaváltás egy régebbi tanított és müködő modelprofilra <br/>
**Profiljelölt aktiválása**: Betanított model-modelprofil aktiválása. Fontos az aktiválás, különben a felismerés nem fogja használni! Sikeres aktiválás esetén a model megjeleni az **Aktív model és profil** mezőben<br/>



#### Javasolt betanítási folyamat

1.	Model / Setup: ellenőrizd az elérhető és telepített modelleket. Szükség esetén töltsd le a katalógusból a megfelelő CAMPPlus változatot. A letöltés integritásellenőrzött; az aktív modell nem változik.<br/>
2.	Model / Train: válaszd ki a telepített modellt. Indíts kézi tanítást a címkézett mintákból; összehasonlításhoz előzetesen hozz létre közös felosztási tervet és mindkét tanításnál ugyanazt használd.<br/?
3.	A tanítás elkészíti az új profiljelöltet; az aktív felismerés nem cserélődik le. A folyamat követhető és megszakítható.<br/>
4.	Model / Compare: válaszd ki a két, azonos terv alapján tanított jelöltet és indíts kiértékelést. Az eredmény CSV-be exportálható.<br/>
5.	Model / Setup: a kiválasztott modell–profil párt kifejezett jóváhagyással aktiváld. Ha romlik a működés, használd az előző működő pár visszaállítását.<br/>

- A mintákat természetes használat közben gyűjtsd össze, lehetőleg a satelithez képest eltérő helyről kimondott ébresztő szóval. Ha türelmetlen vagy ülj le elé, és ébreszd fel 10x :)<br/>
- Több eszköz esetén ismételd meg a "mintaadást" mivel az egyes eszközök audio beállításai eltérhetnek egymástól.</br>
- Hallgasd vissza a mintákat és címkézd őket a Model / Labeling oldalon. Az UNKNOWN és FALSE_TRIGGER minta nem pozitív tanító személy fog jelölni.
- Gyűjtsd a mintákat az alapértelmezett cél eléréséig: 30 összes és 10 személyenkénti minta, technikai minimum 3 érvényes hangminta személyenként. A mennyiség nem igazolja a minőséget.
- Szükség esetén szerezz be újabb modelt Model / Setup menüpontban
- Tanítsd be a modelt és használd a betanított értékekkel. A használat során látni fogod, a modell mennyire képes felismerni az adott személyt, igy a kevésbé felismert beszélőt később célzott mintavétellel segítheted, akár eszköz specifikusan is.
- Tanítsd újra a modelt amikor úgy gondolod. Az újra-tanítás során a meglévő tanítási beállítások mentésre kerülnek és megörződnek. Hasonlítsd össze a két model eredményét, és jobb felismerés esetén aktiváld az új tanítást.

### Szolgáltatások
![LIORA SpeakerID – App](../assets/speakerid_Services.webp)
Standalone HA access kapcsoló - Family Descriptor publikálásának engedélyezése vagy tiltása a HA felé<br/>
A következő blokk az APP állapotát mutatja a már fentebb részletezett állapotciklus alapján.<br/>
Cleanup preview - az automatikus takarítás állapotát mutatja, a tárban szereplő minták állapota szerint:
| Minta állapota | Jelentés |
| --- | --- |
| Protected | Olyan hangminták, amelyeket a mintatár takarítási funkciója nem törölhet, függetlenül a koruktól.<br/>Ide tartoznak:<br/>- A címkével rendelkező hangminták, beleértve az UNKNOWN és FALSE_TRIGGER címkéket is.<br/>- A korábbi modell-tanításokban felhasznált minták.<br/>- A modell-összehasonlításhoz és validációhoz kijelölt minták.<br/>- Az éppen felismerési feldolgozás alatt álló minták (átmenetileg).<br/>- A nem szabványos nevű vagy nem értelmezhető rögzítési dátumú minták (elővigyázatosságból).<br/>A címke eltávolítása önmagában nem szünteti meg a védettséget, ha a mintára korábbi tanítás vagy összehasonlítás továbbra is hivatkozik.|
| Retained unlabeled |Olyan nem védett, címkézetlen hangminták, amelyek még nem érték el a beállított megőrzési idő határát.<br/>Ezek továbbra is rendelkezésre állnak meghallgatásra, címkézésre és későbbi tanításra.<br/>Az alapértelmezett megőrzési idő 30 nap. |
| Eligible unlabeled | Olyan címkézetlen hangminták, amelyek megőrzési ideje lejárt, és amelyekre semmilyen védelmi feltétel nem vonatkozik.<br/>Ezek kézi vagy automatikus mintatár-takarítással törölhetők. |
<br/>

_Példa 30 napos megőrzési idő esetén:_
| Hangminta | Kor | Besorolás |
| --- | --- | --- |
| APA címkével | 90 nap | 🟢 Védett |
| FALSE_TRIGGER címkével | 60 nap | 🟢 Védett |
| Címkézetlen, korábbi tanításban szerepelt | 60 nap | 🟢 Védett |
| Címkézetlen | 12 nap | 🔵 Megőrzött |
| Címkézetlen | 45 nap | 🟠 Takarítható |

Dataset export: - a teljes tartós hangmintatárat exportálja, annak pillanatnyi állapotában<br/>

_Mi kerül az exportba:_<br/>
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
| Family Descriptor és Preferences | 🔴 Nem |
| Alkalmazásbeállítások | 🔴 Nem |

## A mintagyüjtő API 
A firmware végpontja `http://<HA-IP>:1824/api/speaker/sample` (konténer: 8124).<br/>
POST: application/octet-stream, 16 kHz, 16 bit, mono PCM, max. 160000 bájt/5 s; X-Device-ID kötelező, X-Wake-Word opcionális. <br/>
Az App log állományában látható üzenetek:<br/>
  - HTTP 200 = sikeres, csak fogadási status<br/>
  - HTTP 403 = tiltott eszköz<br/>
  - HTTP 422 = nem feldolgozható minta<br/>
  - HTTP 507 = kritikus tárhely<br/>
A minta elvárt értékei:<br/>
| Paraméter | Elvárt érték |
| --- | --- |
| Mintavételi frekvencia | 16 000 Hz |
| Csatornák száma| 1 (mono) |
| Felbontás| 16 bit PCM |
| Minimális időtartam| 1 másodperc |
| Minimális RMS jelszint | 0.001 |
| Mintaértékek| Véges számok |
Az Ingress kezelőfelület külön 8099-es portot használ. <br/>
**A fogadó portot ne tedd internetre: az eszközlista megadása nem egyenlő kriptográfiai hitelesítéssel.**

## Szakácskönyv 
### Saját MWW_SpeakerID bekötése ESPHOME alatt
<a name="firmware"></a>
```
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
A SpeakerID_HA műholdanként egy MQTT Discovery szenzort tesz elérhetővé. Az entitás neve HA-tól függhet, például sensor.studysat_speakerid_ha_speaker_id. A szenzor állapota a speaker_id; az attribútumok a felismerési eseményből származnak.
```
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
|speaker_id / best_candidate|	Elfogadott személy ID vagy UNKNOWN; a legjobb jelölt még nem elfogadott személy.|
|score / margin / calibrated|	Hasonlóság, jelöltek közötti különbség, kalibráltság.|
|last_speak / sample_id|	Legutóbbi megfigyelés időpontja és mintaazonosítója.|
|processing_ms / sample_retained|	Helyi feldolgozási idő ezredmásodpercben; a minta tartósan mentésre került-e.|
|assist_satellite_entity_id|	A konfigurált, pontos forrásműhold entitásazonosítója, ahonnan az ébresztőszó érkezett|
|display_name / preferences|	Elfogadott aktuális személy megjelenítési neve és publikált preferenciái.|

Az Assist és SpeakerID_HA futása párhuzamos és a felismerés - méréseim szerint - lényegesen gyorsabban lezajlik mint az automatizmus indulása, de nem garantált. Ekkor az automatizmus indulásakor még az előző eredmény lehet a szenzorban, szükség esetén feltételes, időkorlátos várakozás kell  az új eredményre. 
### Példák
#### Példa1: személyre szabott megszólítás

#### Példa2: "Mi van a naptáramban?"
Hozd létre a calendar_entity típusú definíciót calendar domainnel, kapcsold be a publikálást, és rendelj a személyekhez naptárat. A melléklet Gitben rögzített YAML példája a trigger.satellite_id alapján pontosan egy egyező szenzort keres, egyszer olvassa ki annak attribútumait, ellenőrzi a forrást, a 15 másodperces frissességi ablakot és a naptár meglétét, majd lekéri az aktuális napi eseményeket és szöveges formában hallhatóan felsorolja azokat.
[Naptáras példa](../../speakerid_ha/examples/automation_calendar.yaml): 
#### Példa3: Preferences lekérdezése SpeakerID_HA-tól független más autómatizmusokban
Az önálló lekérdezéshez Services / Standalone HA access bekapcsolása (alapból ki),és a definíció Publish kapcsolója és hozzárendelés szükséges.
A telepített APP létrehoz egy sensor.speakerid_ha_family_descriptor -t, melynek állapotai:  ready, disabled, error. A Standalone HA access kikapcsolása nem törli a HA előzményeket és nem állítja le a műholdankénti felismerést, csak a sensor nem frissíti magát.  A nem retained adatok időszakosan frissülnek, és 60 s után lejárnak.
Példa: "person" (személy megnevezése) - "favorite_radio" (preferencia megnevezése)  olvasása family_descriptorból JINJA-val:
```jinja
{% set entity = 'sensor.speakerid_ha_family_descriptor' %}
{% set persons = (state_attr(entity, 'persons') or {}) if is_state(entity, 'ready') else {} %}
{{ persons.get('PERSON_1', {}).get('favorite_radio', '') }}
```


## Hibakezelés
| Tünet | Ellenőrizd |
| --- | --- |
| Nincs minta | Satelit-firmware támogatása, helyes IP/port, pontos X-Device-ID és engedély, App Health és napló: HTTP 403: nincs engedély; HTTP 422: nem feldolgozható minta; HTTP 507: tárhelyvédelem |
| UNKNOWN túl gyakran | Hallgasd vissza a mintákat; ellenőrizd a címkéket, zajt, mikrofont, személyenkénti mennyiséget és aktív profilt. Ne csökkents automatikusan küszöböt. |
| Nincs MQTT-szenzor | Broker cím/port/hitelesítés, MQTT integráció, kapcsolati állapot, Discovery; ébreszd újra a műholdat. |
| Hiányzó preferencia | A személy, a hozzárendelés, a definíció Publish kapcsolója, aktuális felismerés és cél entitás/terület létezése.|
| Modellhiba/ HASH eltérés | Csak ellenőrzött modell és hozzá illeszkedő profil használható. Ne írd felül az ellenőrzést; szükség esetén állítsd vissza az előző párt. |
| Betellt a mintatár | Services: quota, fizikai szabad hely, védett minták. Exportálás és jóváhagyott takarítás; ne töröld kézzel a hivatkozott fájlokat. |
## Adatvédelem és biztonság
- A hangminták, profilok, embeddingek és személyes preferenciák bizalmasak lehetnek. A háztartás tagjait tájékoztasd a mintagyűjtésről; vendégeknél is számolj adatkezeléssel
- Ne publikálj hangfájlt, címkefájlt, biometrikus profilt, tokeneket vagy jelszavakat. A mentéseket és exportokat kezeld privátként!
- Felvételről visszajátszott hang, téves felismerés vagy későn érkező MQTT-adat félrevezetheti a rendszert. **Ajtónyitást, vásárlást, riasztó kikapcsolását és bizalmas adatokhoz hozzáférést ne engedélyezz pusztán SpeakerID alapján.**
## Hibajelentés
A fejlesztés során igyekeztem minden lehetséges tesztelést elvégezni, de lehetnek hibák. A hiba bejelentéséhez mindenképpen add meg az alábbi adatokat: appverzió, architektúra, HA/ESPHome verzió, reprodukciós lépések, várt és tényleges eredmény, anonimizált naplórészlet. Ne csatolj privát hangmintát vagy hitelesítő adatot. A hiba jelenése korlátozódjon a SpeakerID_HA hibáira, saját automatizmusok “miért nem  müködik” jellegű hibáit kérlek ne posztold.



