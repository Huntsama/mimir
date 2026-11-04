"""Download the commune and Belgian-law sources into <folder>/en and <folder>/fr. Failures are reported, never skipped silently.

  python scripts/fetch_corpus.py /path/to/empty/folder
"""
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.request import Request, urlopen

UA = "Mozilla/5.0 (compatible; mimir-corpus/1.0)"
RRN = "https://www.rijksregister.fgov.be/sites/default/files/documents/fr/"
JEM = "https://www.jeminforme.be/wp-content/uploads/"
# Everything is grouped by language: en/ is indexed, fr/ waits in corpus-later/fr until it is uploaded.
PDFS = {
    "en/be-constitution-en.pdf": "https://www.dekamer.be/kvvcr/pdf_sections/publications/constitution/GrondwetUK.pdf",
    "fr/instructions-registres-population-2026-04-30.pdf": "https://www.uvcw.be/no_index/files/16473-instructions-population-30042026.pdf",
    "fr/ar-registres-population-etrangers-1992.pdf": JEM + "2023/01/ARB-RegistresPopulationEtrangers-16071992-Maj28042017.pdf",
    "fr/loi-cohabitation-legale.pdf": JEM + "2021/09/loi_cohabitation.pdf",
    "fr/rn-ti031-nationalite-2026.pdf": "https://www.ibz.rrn.fgov.be/sites/default/files/documents/fr/registre-national/instructions/liste-TI/TI_031_Nationalite_2026.pdf",
    "fr/rn-ti018-declaration-etranger.pdf": RRN + "registre-national/instructions/liste-TI/TI018_Declaration_etranger_20201201.pdf",
    "fr/circulaire-2004-declaration-changement-adresse.pdf": RRN + "population/circulaires/circulaire-20040526-declaration-changement-adresse.pdf",
    "fr/circulaire-2006-radiation-d-office.pdf": RRN + "population/circulaires/circulaire-20060420-radiation-d-office.pdf",
    "fr/circulaire-2006-mariage-cohabitation.pdf": RRN + "registre-national/circulaires/mariage-cohabitation-circ-20060420.pdf",
    "fr/circulaire-2007-instructions-tenue-registres.pdf": RRN + "population/circulaires/circulaire-20070710-instructions-generales-tenue-a-jour-des-registres.pdf",
    "fr/circulaire-2007-inscription-jamais-reside-belgique.pdf": RRN + "population/circulaires/circulaire-20071211-inscription-personnes-jamais-reside-belgique.pdf",
}
# EUR-Lex blocks scripts; the EU Publications Office serves the same official texts by CELEX number.
EU_LAW = {
    "en/eu-students-researchers-directive-2016-801.txt": "32016L0801",
    "en/eu-blue-card-directive-2021-1883.txt": "32021L1883",
    "en/eu-single-permit-directive-2024-1233.txt": "32024L1233",
    "en/eu-free-movement-directive-2004-38.txt": "32004L0038",
}
# file -> (start page, path prefix followed from it). One text file per site section.
SITES = {
    "en/be-brussels-identity-nationality.txt": ("https://be.brussels/en/identity-nationality", "/en/identity-nationality"),
    "en/be-government-institutions-belgium-be.txt": ("https://www.belgium.be/en/about_belgium/government", "/en/about_belgium/government"),
    "en/be-family-belgium-be.txt": ("https://www.belgium.be/en/family", "/en/family"),
    "en/be-immigration-office-third-country-nationals.txt": ("https://dofi.ibz.be/en/themes/third-country-nationals", "/en/themes/third-country-nationals"),
    "en/be-immigration-office-legislation.txt": ("https://dofi.ibz.be/en/documentation/legislation", "/en/documentation/legislation"),
    "en/be-employment-contracts-fps-employment.txt": ("https://employment.belgium.be/en/themes/employment-and-labor-market/employment-contracts", "/en/themes/employment-and-labor-market/employment-contracts"),
    "en/be-foreign-workers-fps-employment.txt": ("https://employment.belgium.be/en/themes/international/foreign-workers", "/en/themes/international/foreign-workers"),
    "fr/be-brussels-identite-nationalite.txt": ("https://be.brussels/fr/identite-nationalite", "/fr/identite-nationalite"),
}
EJUSTICE = "https://e-justice.europa.eu/topics/taking-legal-action/legal-systems-eu-and-national/"
PAGES = {
    "en/be-commune-registration-guides.txt": [
        "https://wallonie.be/en/demarches/report-change-address-your-municipality-walloon-region",
        "https://www.commissioner.brussels/?p=4412",
        "https://www.uclouvain.be/en/welcome-desk/register-with-your-commune",
    ],
    "en/be-student-job-official.txt": ["https://www.mysocialsecurity.be/student/en/index.html", "https://www.socialsecurity.be/site_en/employer/applics/dimona/index.htm"],
    "en/be-minimum-wage.txt": ["https://grenzinfo.eu/en/increase-in-the-belgian-minimum-wage/"],
    "en/be-student-means-of-subsistence-2026.txt": ["https://dofi.ibz.be/en/themes/ressortissants-dun-pays-tiers/etudes/favoris/sufficient-means-subsistence", "https://emnbelgium.be/nl/node/5042"],
    "en/be-search-year-universities.txt": ["https://www.uhasselt.be/en/international/from-abroad/orientation-year-search-year"],
    "en/be-salary-thresholds-2026-firm-summaries.txt": [
        "https://kpmg.com/xx/en/our-insights/gms-flash-alert/2026/flash-alert-2026-018.html",
        "https://taxnews.ey.com/news/2026-0271-belgiums-walloon-region-increases-salary-thresholds-for-work-permits-and-single-permits-effective-1-january-2026",
    ],
    "en/be-student-job-650-hours-firm-summaries.txt": ["https://leglobal.law/2025/03/26/belgium-student-work-contingent-to-be-increased-to-650-hours-per-year/"],
    "en/be-justice-system-e-justice.txt": [EJUSTICE + p + "/be_en" for p in ("national-justice-systems", "national-ordinary-courts", "national-specialised-courts")],
    "en/be-federal-structure-flanders.txt": ["https://www.vlaanderen.be/en/finance-flanders/discover-flanders/flanders-part-of-a-federal-state/belgium-is-a-federal-state"],
    "fr/commune-demarches-bruxelles-wallonie.txt": [
        "https://www.bruxelles.be/population-etat-civil",
        "https://wallonie.be/fr/demarches/declarer-un-changement-dadresse-sa-commune-en-region-wallonne",
        "https://www.police.be/5344/fr/questions/changement-dadresse/je-veux-signaler-un-changement-dadresse",
    ],
    "fr/loi-15-decembre-1980-etrangers-justel.txt": ["https://www.ejustice.just.fgov.be/eli/loi/1980/12/15/1980121550/justel"],
    "fr/code-nationalite-belge-justel.txt": ["https://www.ejustice.just.fgov.be/eli/loi/1984/06/28/1984900065/justel"],
}
SKIP_TAGS = {"script", "style", "nav", "header", "footer", "aside", "form", "svg", "noscript", "button"}
BLOCK_TAGS = {"p", "div", "section", "article", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol"}
VOID_TAGS = {"br", "img", "hr", "meta", "link", "input", "area", "base", "col", "embed", "source", "track", "wbr"}


class Page(HTMLParser):
    """Visible text plus links; prefers <main> when the page has one."""

    def __init__(self):
        super().__init__()
        self.body, self.main, self.links = [], [], []
        self.skip = self.in_main = 0

    def handle_starttag(self, tag, attrs):
        if tag == "a" and (href := dict(attrs).get("href")):
            self.links.append(href)
        if tag in VOID_TAGS:
            if tag == "br":
                self.handle_data("\n")
            return
        if tag in SKIP_TAGS:
            self.skip += 1
        if tag == "main":
            self.in_main += 1
        if tag in BLOCK_TAGS:
            self.handle_data("\n")

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return
        if tag in SKIP_TAGS and self.skip:
            self.skip -= 1
        if tag == "main" and self.in_main:
            self.in_main -= 1
        if tag in BLOCK_TAGS:
            self.handle_data("\n")

    def handle_data(self, data):
        if not self.skip:
            (self.main if self.in_main else self.body).append(data)

    def text(self):
        raw = "".join(self.main) or "".join(self.body)
        lines = (re.sub(r"[ \t\xa0]+", " ", ln).strip() for ln in raw.splitlines())
        return re.sub(r"\n{3,}", "\n\n", "\n".join(ln if ln else "" for ln in lines)).strip()


def html_text(html: str) -> tuple[str, list[str]]:
    p = Page()
    p.feed(html)
    return p.text(), p.links


def get(url: str, **headers) -> bytes:
    with urlopen(Request(url, headers={"User-Agent": UA, **headers}), timeout=90) as r:
        return r.read()


def decode(data: bytes) -> str:
    """Justel serves Latin-1, the other sites UTF-8."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def crawl(start: str, prefix: str, limit: int = 60) -> list[tuple[str, str]]:
    # ponytail: fixed page limit per section, raise it if a section is reported as truncated.
    host, seen, todo, out = urlparse(start).netloc, set(), [start], []
    while todo and len(out) < limit:
        url = todo.pop(0)
        if url in seen:
            continue
        seen.add(url)
        try:
            text, links = html_text(decode(get(url)))
        except (URLError, TimeoutError) as e:
            print(f"  page failed {url}: {e}", flush=True)
            continue
        out.append((url, text))
        for link in links:
            u = urldefrag(urljoin(url, link))[0].split("?")[0].rstrip("/").replace("http://", "https://", 1)
            if urlparse(u).netloc == host and urlparse(u).path.startswith(prefix) and u not in seen:
                todo.append(u)
        time.sleep(0.4)
    if set(todo) - seen:
        print(f"  TRUNCATED at {limit} pages: {start}", flush=True)
    return out


def write_pages(path: Path, pages: list[tuple[str, str]]):
    # ponytail: an empty page set still writes an empty file; main reports it as failed first.
    path.write_text("\n\n".join(f"Source: {u}\n\n{t}" for u, t in pages if t) + "\n")
    print(f"{path.name}: {len(pages)} page(s), {path.stat().st_size // 1024} KB", flush=True)


def main(out: Path):
    (out / "en").mkdir(parents=True, exist_ok=True)
    (out / "fr").mkdir(exist_ok=True)
    failed = []
    for name, url in PDFS.items():
        try:
            data = get(url)
            if not data.startswith(b"%PDF"):
                raise ValueError("not a PDF")
            (out / name).write_bytes(data)
            print(f"{name}: {len(data) // 1024} KB", flush=True)
        except (URLError, TimeoutError, ValueError) as e:
            failed.append(f"{name}: {e}")
    for name, celex in EU_LAW.items():
        url = f"https://publications.europa.eu/resource/celex/{celex}"
        try:
            text, _ = html_text(decode(get(url, Accept="application/xhtml+xml", **{"Accept-Language": "eng"})))
            write_pages(out / name, [(f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}", text)])
        except (URLError, TimeoutError) as e:
            failed.append(f"{name}: {e}")
    for name, (start, prefix) in SITES.items():
        pages = crawl(start, prefix)
        write_pages(out / name, pages) if pages else failed.append(f"{name}: no pages")
    for name, urls in PAGES.items():
        pages = []
        for url in urls:
            try:
                pages.append((url, html_text(decode(get(url)))[0]))
            except (URLError, TimeoutError) as e:
                failed.append(f"{name} {url}: {e}")
        write_pages(out / name, pages) if pages else None
    print("FAILED:\n  " + "\n  ".join(failed) if failed else "All sources downloaded.")


if __name__ == "__main__":
    assert decode("é".encode()) == decode("é".encode("latin-1")) == "é"
    main(Path(sys.argv[1]))
