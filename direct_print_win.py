"""
direct_print_win.py
Zet een stuk HTML om in een PDF (met Edge, dat standaard op Windows staat, in de onzichtbare
"headless"-modus) en stuurt die PDF rechtstreeks naar een gekozen printer, zonder dialoogvenster.

LET OP: net als printers_win.py is dit bestand hier NIET te testen (geen Windows, geen Edge,
geen printer in deze omgeving). Dit is geschreven volgens de gedocumenteerde werking van Edge's
opdrachtregel en van de Windows "printto"-opdracht, maar moet op een echte Windows-computer met
een echte printer worden uitgeprobeerd voordat het bij kwekers wordt gebruikt.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time


class DirectPrintFout(Exception):
    pass


def vind_edge() -> str:
    """Zoekt msedge.exe op de gebruikelijke plekken. Geeft het pad terug, of gooit een duidelijke fout."""
    kandidaten = [
        os.path.expandvars(r'%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe'),
        os.path.expandvars(r'%ProgramFiles%\Microsoft\Edge\Application\msedge.exe'),
        os.path.expandvars(r'%LocalAppData%\Microsoft\Edge\Application\msedge.exe'),
    ]
    for pad in kandidaten:
        if os.path.isfile(pad):
            return pad
    gevonden = shutil.which('msedge')
    if gevonden:
        return gevonden
    raise DirectPrintFout('Microsoft Edge is niet gevonden op deze computer. Edge is nodig om een PDF te maken.')


def _bestands_url(pad: str) -> str:
    """Zet een Windows-pad correct om in een file:///-adres, ook met spaties of rare tekens erin."""
    import pathlib
    return pathlib.Path(pad).resolve().as_uri()


def _probeer_omzetten(edge: str, opdracht_vlaggen: list, html_pad: str, pdf_pad: str, timeout_seconden: int, profielmap: str, werkmap: str):
    """
    Eén poging om Edge aan te roepen. Geeft (gelukt, foutdetail) terug.

    --user-data-dir met een eigen, lege map is cruciaal: zonder dat stuurt Edge (als er al een
    Edge-venster open staat op deze computer) zijn opdracht stiekem door naar die al openstaande
    Edge, en sluit dan meteen af alsof het gelukt is (afsluitcode 0), zonder dat er een PDF wordt
    gemaakt. Met een eigen profielmap start Edge altijd een eigen, onafhankelijk proces.

    Het venster verbergen gebeurt met STARTUPINFO/SW_HIDE, niet met CREATE_NO_WINDOW: dat laatste
    is bedoeld voor consoleprogramma's en gedraagt zich onvoorspelbaar met een grafisch programma
    als Edge, zeker als het aanroepende programma (deze Print Helper) zelf ook al geen venster
    heeft. Om dezelfde reden gaan stdout/stderr naar echte tijdelijke bestanden in plaats van naar
    een pijplijn in het geheugen: die pijplijn bleek in de praktijk leeg te blijven, ook als Edge
    wel degelijk iets terugmeldde.
    """
    bestands_url = _bestands_url(html_pad)
    opdracht = [edge] + opdracht_vlaggen + [
        '--disable-gpu', '--no-sandbox', '--disable-extensions',
        '--user-data-dir=' + profielmap, '--no-first-run', '--no-default-browser-check',
        '--print-to-pdf=' + pdf_pad, '--print-to-pdf-no-header',
        bestands_url,
    ]

    startinfo = subprocess.STARTUPINFO()
    startinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startinfo.wShowWindow = subprocess.SW_HIDE

    # Eigen naam per poging (afgeleid van het pdf-bestand), zodat twee gelijktijdige afdrukopdrachten
    # elkaars logbestanden nooit overschrijven.
    basis = os.path.splitext(pdf_pad)[0]
    stdout_pad = basis + '.stdout.log'
    stderr_pad = basis + '.stderr.log'

    try:
        with open(stdout_pad, 'wb') as stdout_bestand, open(stderr_pad, 'wb') as stderr_bestand:
            resultaat = subprocess.run(
                opdracht, stdout=stdout_bestand, stderr=stderr_bestand, timeout=timeout_seconden,
                startupinfo=startinfo, cwd=werkmap,
            )
    except subprocess.TimeoutExpired:
        return False, 'duurde te lang (meer dan ' + str(timeout_seconden) + ' seconden)'
    except OSError as e:
        return False, f'kon niet gestart worden: {e}'

    # Het schrijven naar schijf kan een fractie van een seconde na het afsluiten van Edge gebeuren;
    # een paar keer kort wachten voorkomt dat we te vroeg "mislukt" concluderen.
    for _ in range(6):
        if os.path.isfile(pdf_pad) and os.path.getsize(pdf_pad) > 0:
            return True, ''
        time.sleep(0.5)

    def _lees(pad):
        try:
            with open(pad, 'rb') as f:
                return f.read().decode('utf-8', errors='replace').strip()
        except OSError:
            return ''

    stderr = _lees(stderr_pad)
    stdout = _lees(stdout_pad)
    detail = f'afsluitcode {resultaat.returncode}'
    if stderr:
        detail += f', stderr: {stderr[:300]}'
    if stdout:
        detail += f', stdout: {stdout[:300]}'
    return False, detail


def html_naar_pdf(html_pad: str, pdf_pad: str, werkmap: str, timeout_seconden: int = 30) -> None:
    """
    Laat Edge, onzichtbaar op de achtergrond, een lokaal HTML-bestand omzetten naar een PDF-bestand.
    Probeert eerst de nieuwere headless-modus, en bij een niet-werkende pdf de oudere (die het
    langst ondersteund wordt voor --print-to-pdf); zo werkt dit op meer Edge-versies.
    """
    edge = vind_edge()
    profielmap = os.path.join(werkmap, 'edge-profiel')
    os.makedirs(profielmap, exist_ok=True)
    pogingen = [['--headless=new'], ['--headless']]
    foutmeldingen = []
    for vlaggen in pogingen:
        if os.path.isfile(pdf_pad):
            os.remove(pdf_pad)
        gelukt, detail = _probeer_omzetten(edge, vlaggen, html_pad, pdf_pad, timeout_seconden, profielmap, werkmap)
        if gelukt:
            return
        foutmeldingen.append(vlaggen[0] + ': ' + detail)

    raise DirectPrintFout('Het omzetten naar PDF is mislukt. (' + ' | '.join(foutmeldingen) + ')')


def print_pdf(pdf_pad: str, printernaam: str) -> None:
    """
    Stuurt een PDF-bestand rechtstreeks naar een gekozen printer, zonder dialoogvenster, via de
    Windows "printto"-opdracht. Daarvoor moet er een programma geregistreerd staan dat PDF-bestanden
    kan afdrukken (standaard is dat op Windows 10/11 de ingebouwde PDF-viewer van Edge zelf).
    """
    import win32api  # alleen hier geimporteerd: bestaat alleen op Windows, met pywin32 geinstalleerd

    try:
        win32api.ShellExecute(0, 'printto', pdf_pad, f'"{printernaam}"', '.', 0)
    except Exception as e:
        raise DirectPrintFout(f'Afdrukken via Windows is mislukt: {e}') from e

    # ShellExecute geeft direct antwoord, terwijl het afdrukken zelf op de achtergrond gebeurt.
    # Een korte pauze zodat het afdrukprogramma de tijd heeft om te starten voordat wij het
    # tijdelijke bestand weer opruimen (zie aanroepende code).
    time.sleep(3)


def html_naar_printer(html: str, printernaam: str, werkmap: str) -> None:
    """Combineert bovenstaande: HTML -> PDF -> naar de printer. Ruimt de tijdelijke bestanden altijd op."""
    import uuid
    naam = uuid.uuid4().hex
    html_pad = os.path.join(werkmap, naam + '.html')
    pdf_pad = os.path.join(werkmap, naam + '.pdf')
    try:
        with open(html_pad, 'w', encoding='utf-8') as f:
            f.write(html)
        html_naar_pdf(html_pad, pdf_pad, werkmap)
        print_pdf(pdf_pad, printernaam)
    finally:
        basis = os.path.join(werkmap, naam)
        for pad in (html_pad, pdf_pad, basis + '.stdout.log', basis + '.stderr.log'):
            try:
                if os.path.isfile(pad):
                    os.remove(pad)
            except OSError:
                pass
