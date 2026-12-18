"""Single source of truth for the diary form. Field ids are stable and never reused."""

import re
from dataclasses import dataclass

SCHEMA_VERSION = 4


@dataclass(frozen=True)
class Field:
    id: str
    widget: str  # scale5 | counter | choice | multi | text | textarea | time | number | rows
    label: str = ""
    options: tuple = ()  # ((value, label), ...)
    columns: tuple = ()  # rows only: tuple[Field]
    default_setting: str = ""  # name of a Django setting used as display default
    default: str = ""  # value assumed while nothing is saved
    clear_when: tuple = ()  # (field_id, value): reset to empty/0 while that field has that value
    css: str = ""


@dataclass(frozen=True)
class Item:
    id: str
    label: str
    numbers: str = ""
    fields: tuple = ()
    retired: bool = False  # not offered in the form anymore; old values still shown in exports


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    items: tuple
    hint: str = ""
    collapsed: bool = False

    @property
    def active(self):
        return any(not i.retired for i in self.items)


def _slug(label):
    s = label.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def _o(spec):
    return tuple((_slug(x), x) for x in spec.split("|"))


YN = (("nein", "nein"), ("ja", "ja"))
SCALE = (
    ("nicht_heute", "nicht heute"),
    ("selbst", "selbst"),
    ("meist_selbst", "meist selbst"),
    ("viel_hilfe", "viel Hilfe"),
    ("volle_hilfe", "volle Hilfe"),
)


def _f(id, widget, label="", options=(), **kw):
    return Field(id, widget, label, options, **kw)


def _yn(id, label=""):
    return _f(id, "choice", label, YN, default="nein")


def value_of(field, data):
    v = data.get(field.id)
    return v if v not in (None, "") else (field.default or v)


HOURS = tuple((str(h), f"{h:02d}") for h in range(24))


WHO = _o("Ich|Pflegedienst")


def _who(id):
    return _f(id, "multi", "Wer hat geholfen?", WHO)


def _scale(id, label, numbers, *extra, retired=False):
    return Item(
        id, label, numbers,
        (_f(id, "scale5", "", SCALE, default="nicht_heute"), _who(f"{id}_wer"), _f(f"{id}_note", "text", "Notiz"), *extra),
        retired=retired,
    )


def _count(id, label, numbers, *extra, retired=False):
    return Item(id, label, numbers, (_f(id, "counter"), *extra), retired=retired)


SECTIONS = (
    Section("kopf", "Allgemein", (
        Item("tagesform", "Tagesform", "", (_f("tagesform", "choice", "", _o("guter Tag|normaler Tag|schlechter Tag")),)),
        Item("heute_ausserdem", "Heute außerdem", "", (
            _f("heute_ausserdem", "multi", "", _o("krank / Infekt|starker Schwindel|Arzttermin|Besuch|anderes")),
            _f("heute_ausserdem_text", "text", "anderes:"),
        )),
        Item("ausgefuellt_von", "Ausgefüllt von", "", (
            _f("ausgefuellt_von", "text", "", default_setting="CAREGIVER_NAME"),
        )),
    )),
    Section("nacht", "Letzte Nacht", (
        Item("nacht_zeiten", "Zu Bett / aufgewacht", "", (
            _f("nacht_bett", "time", "Zu Bett um"), _f("nacht_auf", "time", "Morgens aufgewacht um"),
        ), retired=True),
        Item("nacht_gerufen", "Nachts gerufen / geweckt", "", (
            _yn("nacht_gerufen"), _f("nacht_gerufen_x", "counter", "wie oft", clear_when=("nacht_gerufen", "nein")),
        )),
        Item("nacht_wach", "Dadurch wach ca.", "", (
            _f("nacht_wach_min", "number", "Minuten", clear_when=("nacht_gerufen", "nein")), _f("nacht_wach_zeiten", "text", "Uhrzeiten"),
        )),
        Item("nacht_grund", "Grund", "", (
            _f("nacht_grund", "multi", "", _o(
                "Toilette|Windel nass|verwirrt / Wahnidee|schlecht / Schmerz|Angst / Unruhe|anderes")),
            _f("nacht_grund_text", "text", "anderes:"),
        )),
        Item("nacht_umher", "Nachts selbst umhergelaufen", "", (_yn("nacht_umher"),), retired=True),
    )),
    Section("a", "A. Wer hat heute wie viel geholfen?", (
        _scale("a_waschen_ober", "Waschen Oberkörper / Bauch", "4.1"),
        _scale("a_intim", "Intimbereich waschen", "4.3"),
        _scale("a_kaemmen", "Kämmen, Gesicht, Zähne / Prothese", "4.2"),
        _scale("a_haare_duschen", "Haare waschen / Duschen", "4.4", retired=True),
        _scale("a_anziehen_ober", "Anziehen Oberkörper", "4.5"),
        _scale("a_anziehen_unter", "Anziehen Unterkörper, Strümpfe, Schuhe", "4.6"),
        _scale("a_toilette", "Toilette (Hinsetzen, Putzen, Anziehen)", "4.10",
               _f("a_toilette_x", "counter", "x auf Toilette")),
        _scale("a_windel", "Windel / Inkontinenz", "4.11, 4.12",
               _f("a_windel_gewechselt", "counter", "x gewechselt"),
               _f("a_windel_nass", "counter", "x ganz nass")),
        _scale("a_essen_zubereiten", "Essen zubereiten, Brot streichen", "4.7"),
        _scale("a_getraenke", "Getränke eingießen / ans Trinken erinnern", "4.7, 4.9"),
        _scale("a_selbst_essen", "Selbst essen und trinken (Besteck, Glas)", "4.8, 4.9"),
        _scale("a_bett_drehen", "Im Bett drehen / aufrichten / hinlegen", "1.1"),
        _scale("a_umsetzen", "Umsetzen: Stuhl, Sofa, Toilette, Auto", "1.3",
               _f("a_umsetzen_hilfe", "counter", "x Hilfe nötig")),
        _scale("a_treppe", "Treppe", "1.5", retired=True),
    ), hint="selbst = macht es allein · meist selbst = sie macht das meiste selbst, es wird wenig geholfen · "
            "viel Hilfe = sie macht nur einen kleinen Teil · volle Hilfe = sie trägt (fast) nichts bei. "
            "Erinnern, Anleiten und Beaufsichtigen zählen als Hilfe."),
    Section("b", "B. Medizinisches & Organisatorisches", (
        Item("b_medikamente", "Medikamente", "5.1", (
            _f("b_medikamente", "multi", "genommen", _o("früh|mittag|abend|nacht")),
            _f("b_medikamente_wer", "multi", "Wer", _o("selbst|erinnert|ich gebe")),
            _who("b_medikamente_pd"),
        )),
        Item("b_verband", "Verbandswechsel Unterbauch / Leiste", "5.8", (
            _yn("b_verband"), _f("b_verband_zeit", "time", "Uhrzeit morgens"),
            _f("b_verband_zeit_abend", "time", "Uhrzeit abends"),
            _f("b_verband_haut", "multi", "Haut", _o("ok|gerötet|nässt / offen")),
            _who("b_verband_wer"),
        )),
        Item("b_eincremen", "Eincremen / Salbe / Einreiben", "5.5", (
            _yn("b_eincremen"), _f("b_eincremen_text", "text", "was"),
        )),
        Item("b_behandlung", "Sonstige Behandlung / Messung", "5.6, 5.11", (
            _yn("b_behandlung"), _f("b_behandlung_text", "text", "was"),
        ), retired=True),
        Item("b_hilfsmittel", "Hilfsmittel benutzt", "5.7", (
            _f("b_hilfsmittel", "multi", "", _o("Dekubitus-Matratze|Kran|Toilettensitz|Rollator|anderes")),
            _f("b_kran_x", "counter", "Kran x"), _f("b_hilfsmittel_text", "text", "anderes:"),
        )),
        Item("b_termin", "Termin außer Haus (Arzt, Therapie)", "5.13", (
            _yn("b_termin"), _f("b_termin_wohin", "text", "wohin"),
            _f("b_termin_std", "number", "Dauer (Std.)", clear_when=("b_termin", "nein")),
            _f("b_termin_begleitung", "multi", "", (("ja", "Begleitung nötig"),)),
        ), retired=True),
        Item("b_allein", "Allein gelassen / Aufsicht", "2.8, 1.4", (
            _f("b_allein", "choice", "", _o("nie allein|ja"), default="nie_allein"),
            _f("b_allein_std", "number", "ca. Std.", clear_when=("b_allein", "nie_allein")),
            _f("b_helfer", "text", "Weitere Helfer heute"),
        )),
    )),
    Section("c", "C. Nicht mehr hochgekommen / zwei Personen nötig", (
        Item("c_hang", "Vorfälle (nur wenn es vorkam)", "", (
            _f("c_hang", "rows", "", columns=(
                _f("zeit", "time", "Uhrzeit"), _f("wo", "text", "Wo"), _f("dauer", "number", "Dauer (min)"),
                _f("geloest", "multi", "Wie gelöst", _o("ich allein|zu zweit|Kran|Fremde")),
                _f("wer", "multi", "Wer", WHO),
            )),
        ), retired=True),
        Item("c_sitzen", "Sitzen am Stück max. (min)", "", (_f("c_sitzen_max", "number"),), retired=True),
        Item("c_dreh", "Drehschwindel", "", (_yn("c_drehschwindel"),), retired=True),
        Item("c_sturz", "Sturz (Details unter „Besonderes“)", "", (_yn("c_sturz"),), retired=True),
    ), hint="Nur wenn es vorkam.", collapsed=True),
    Section("d", "D. Verhalten & Alltag", (
        Item("d_gedaechtnis", "Gedächtnis & Verstehen – nur ankreuzen, was heute vorkam", "", ()),
        _count("d_verwechselt", "Tageszeit oder Wochentag verwechselt", "2.3"),
        _count("d_frage", "Gleiche Frage mehrfach gestellt", "2.4"),
        _count("d_einsilbig", "Keine / nur einsilbige Antwort, Gespräch nicht möglich", "2.4, 2.7, 2.11"),
        _count("d_aufforderung", "Aufforderung nicht verstanden oder ignoriert", "2.10"),
        _count("d_nicht_erkannt", "Bekannte Person oder Ort nicht erkannt / orientierungslos", "2.1, 2.2"),
        _count("d_nicht_gemeldet", "Durst / Toilette nicht gemeldet; Missgeschick nicht bemerkt", "2.9, 4.11"),
        _count("d_gefahr", "Gefahr oder eigene Kräfte falsch eingeschätzt", "2.8", retired=True),
        Item("d_mehrschritt", "Mehrschrittige Handlung allein geschafft?", "2.5", (
            _yn("d_mehrschritt"), _f("d_mehrschritt_text", "text", "welche"),
        ), retired=True),
        Item("d_verhalten", "Verhalten & Stimmung", "", ()),
        _count("d_verwirrt", "Verwirrte Aussagen / falsche Überzeugungen", "3.9"),
        _count("d_jammern", "Wiederholtes Jammern / Rufen, bis Wunsch erfüllt ist", "3.7"),
        _count("d_essen_einfordern", "Sehr oft Essen eingefordert", ""),
        _count("d_abgelehnt", "Hilfe abgelehnt oder Mithilfe verweigert", "3.8, 3.13"),
        _count("d_selbstschaedigend", "Selbstschädigendes Verhalten (unbeaufsichtigt)", "3.3", retired=True),
        _count("d_bestellungen", "Sinnlose Bestellungen / Käufe", "3.13", retired=True),
        _count("d_unpassend", "Sozial unpassendes Verhalten", "3.12", retired=True),
        Item("d_antrieb", "Antriebslos / niedergedrückt", "3.11", (
            _f("d_antrieb", "choice", "", _o("kaum|zeitweise|den ganzen Tag")),
        )),
        Item("d_alltag", "Alltag & Kontakte", "", ()),
        Item("nacht_schlaf", "Schlaf / Wachzustand über den Tag", "", (
            _f("nacht_schlaf_h", "multi", "Geschlafen (Stunde antippen = schlafen, nochmal = wach)", HOURS, css="hours"),
            _f("nacht_schlaf", "textarea", "Notiz (optional)"),
        )),
        Item("nacht_wach_alt", "Wach (Stunden)", "", (
            _f("nacht_wach_h", "multi", "Wach", HOURS, css="hours"),
        ), retired=True),
        Item("d_gestaltet", "Tag selbst gestaltet, eigene Idee oder Entscheidung?", "2.6, 6.1, 6.4", (
            _yn("d_gestaltet"), _f("d_gestaltet_text", "text", "was"),
        ), retired=True),
        Item("d_gespraech", "Gespräch heute", "6.5, 2.11", (
            _f("d_gespraech", "multi", "", _o("keins|einsilbig|normal")),
        )),
        Item("d_besuch", "Besuch / Anruf / WhatsApp", "6.5, 6.6", (
            _f("d_besuch", "choice", "", _o("keiner|ja"), default="keiner"), _f("d_besuch_wer", "text", "wer"),
            _f("d_besuch_selbst", "choice", "Von sich aus gemeldet?", _o("ja|nein")),
        )),
        Item("d_beschaeftigung", "Beschäftigung", "6.3", (
            _f("d_beschaeftigung", "multi", "", _o("keine|Handy / Scrollen|Fernsehen|anderes")),
            _f("d_beschaeftigung_text", "text", "was"),
        )),
        Item("d_spaziergang", "Spaziergang", "6.3, 1.4", (
            _yn("d_spaziergang"), _f("d_spaz_m", "number", "Meter", clear_when=("d_spaziergang", "nein")), _f("d_spaz_min", "number", "Minuten", clear_when=("d_spaziergang", "nein")),
            _f("d_spaz_pausen", "counter", "Pausen", clear_when=("d_spaziergang", "nein")), _f("d_spaz_rollator", "choice", "Rollator", _o("ja|nein"), clear_when=("d_spaziergang", "nein")),
        ), retired=True),
    ), hint="Zähler: 0 = kam nicht vor."),
    Section("e", "E. Freitext", (
        Item("e_besonderes", "Besonderes heute", "", (
            _f("e_besonderes", "rows", "", columns=(
                _f("zeit", "time", "Uhrzeit"),
                _f("text", "textarea", "Was passierte, wer half, wie lange, wie reagierte sie?"),
            )),
        )),
        Item("e_anderes", "Anderes / Neues", "", (
            _f("e_anderes", "textarea", "Was ist heute aufgefallen, das hier nicht gefragt wird? Auch Gutes."),
        )),
    )),
)


def _walk():
    for section in SECTIONS:
        for item in section.items:
            yield from item.fields


FIELDS = {}
for _fld in _walk():
    assert _fld.id not in FIELDS, f"duplicate field id {_fld.id}"
    FIELDS[_fld.id] = _fld
