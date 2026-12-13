# Corpus sources

Commune procedures, Belgian law and money rules. No court cases. Downloaded 4 November 2026 with `scripts/fetch_corpus.py`, as published, with no translation. Most Belgian statutes exist only in French, Dutch and German, so the statutes are in `corpus-later/fr` and are not searched until they are uploaded.

## Indexed now (`corpus/`, English)

| File | What it is | Source | Kind |
|---|---|---|---|
| `be-brussels-identity-nationality.txt` | IDs, residence, marriage, birth, nationality | [be.brussels](https://be.brussels/en/identity-nationality) | Official explanatory |
| `be-commune-registration-guides.txt` † | Change of address, commune registration | [Wallonia](https://wallonie.be/en/demarches/report-change-address-your-municipality-walloon-region), [Brussels Commissioner](https://www.commissioner.brussels/?p=4412), [UCLouvain](https://www.uclouvain.be/en/welcome-desk/register-with-your-commune) | Official and university explanatory |
| `be-family-belgium-be.txt` | Marriage, cohabitation, family | [belgium.be](https://www.belgium.be/en/family) | Official explanatory |
| `be-immigration-office-third-country-nationals.txt` | Study, search year, work, family, long-term residence, visas | [Immigration Office](https://dofi.ibz.be/en/themes/third-country-nationals) | Official explanatory |
| `be-immigration-office-legislation.txt` | Where immigration law is published | [Immigration Office](https://dofi.ibz.be/en/documentation/legislation) | Official |
| `be-student-means-of-subsistence-2026.txt` | Money non-EU students must prove, 2026-2027 | [Immigration Office](https://dofi.ibz.be/en/themes/ressortissants-dun-pays-tiers/etudes/favoris/sufficient-means-subsistence), [EMN Belgium](https://emnbelgium.be/nl/node/5042) | Official |
| `be-search-year-universities.txt` † | Search year | [UHasselt](https://www.uhasselt.be/en/international/from-abroad/orientation-year-search-year) | University explanatory |
| `be-student-job-official.txt` | 650-hour student quota, Dimona | [Student@work](https://www.mysocialsecurity.be/student/en/index.html), [Social Security](https://www.socialsecurity.be/site_en/employer/applics/dimona/index.htm) | Official explanatory |
| `be-student-job-650-hours-firm-summaries.txt` † | The 650-hour change | [L&E Global](https://leglobal.law/2025/03/26/belgium-student-work-contingent-to-be-increased-to-650-hours-per-year/) | **Law firm summary** |
| `be-foreign-workers-fps-employment.txt` | Foreign workers | [FPS Employment](https://employment.belgium.be/en/themes/international/foreign-workers) | Official explanatory |
| `be-salary-thresholds-2026-firm-summaries.txt` † | Work-permit salary thresholds by region, 2026 | [KPMG](https://kpmg.com/xx/en/our-insights/gms-flash-alert/2026/flash-alert-2026-018.html), [EY](https://taxnews.ey.com/news/2026-0271-belgiums-walloon-region-increases-salary-thresholds-for-work-permits-and-single-permits-effective-1-january-2026) | **Firm summaries, not the regional decisions.** Thresholds change; the official regional pages could not be fetched. The KPMG table was flattened when copied, so it was rewritten row by row with each region named; amounts unchanged |
| `be-minimum-wage.txt` † | Minimum wage from 1 April 2026 | [Grenzinfo](https://grenzinfo.eu/en/increase-in-the-belgian-minimum-wage/) | **Cross-border information site, not FPS Employment** |

## Downloaded, not indexed (`corpus-later/fr`, French)

| File | What it is | Source | Version |
|---|---|---|---|
| `loi-15-decembre-1980-etrangers-justel.txt` | Foreigners law | [Justel](https://www.ejustice.just.fgov.be/eli/loi/1980/12/15/1980121550/justel) | Updated to 24 June 2026 |
| `code-nationalite-belge-justel.txt` | Nationality Code | [Justel](https://www.ejustice.just.fgov.be/eli/loi/1984/06/28/1984900065/justel) | Version on Justel, 4 Nov 2026 |
| `instructions-registres-population-2026-04-30.pdf` | Interior Ministry instructions to communes on the population registers (219 pages) | [UVCW copy](https://www.uvcw.be/no_index/files/16473-instructions-population-30042026.pdf) | Coordinated version of 30 April 2026 |
| `ar-registres-population-etrangers-1992.pdf` † | Royal Decree of 16 July 1992 on the registers | [jeminforme.be](https://www.jeminforme.be/wp-content/uploads/2023/01/ARB-RegistresPopulationEtrangers-16071992-Maj28042017.pdf) | **May be out of date** (file dated 2017) |
| `loi-cohabitation-legale.pdf` † | Legal cohabitation | [jeminforme.be](https://www.jeminforme.be/wp-content/uploads/2021/09/loi_cohabitation.pdf) | **May be out of date** (file from 2021) |
| `rn-ti031-nationalite-2026.pdf`, `rn-ti018-declaration-etranger.pdf` | National Register instructions | [IBZ](https://www.ibz.rrn.fgov.be) | 2026 and 2020 |
| `circulaire-*.pdf` (5) | Circulars 2004-2007: address change, removal from the register, marriage and cohabitation, registration of people who never lived in Belgium | [Registre national](https://www.rijksregister.fgov.be) | **Old**, may have been replaced |
| `be-brussels-identite-nationalite.txt`, `commune-demarches-bruxelles-wallonie.txt` | Commune procedures | [be.brussels](https://be.brussels/fr/identite-nationalite), [bruxelles.be](https://www.bruxelles.be/population-etat-civil), [wallonie.be](https://wallonie.be/fr/demarches/declarer-un-changement-dadresse-sa-commune-en-region-wallonne) | Current pages |

## Set aside (`corpus-later/en`)

To index next, English, kept out for now because indexing runs into the API rate limit:

| File | What it is | Source | Kind |
|---|---|---|---|
| `be-constitution-en.pdf` | Belgian Constitution | [Chamber of Representatives](https://www.dekamer.be/kvvcr/pdf_sections/publications/constitution/GrondwetUK.pdf) | English edition, may lag the latest revision; not an official language |
| `be-government-institutions-belgium-be.txt` | Federal state, regions, communities, communes | [belgium.be](https://www.belgium.be/en/about_belgium/government) | Official explanatory |
| `be-federal-structure-flanders.txt` | Belgium as a federal state | [vlaanderen.be](https://www.vlaanderen.be/en/finance-flanders/discover-flanders/flanders-part-of-a-federal-state/belgium-is-a-federal-state) | Official explanatory |
| `be-employment-contracts-fps-employment.txt` | Employment contracts | [FPS Employment](https://employment.belgium.be/en/themes/employment-and-labor-market/employment-contracts) | Official explanatory |
| `be-justice-system-e-justice.txt` | Belgian courts | [EU e-Justice Portal](https://e-justice.europa.eu/topics/taking-legal-action/legal-systems-eu-and-national/national-justice-systems/be_en) | Official explanatory |
| `eu-*` (4 files) | Students and researchers (2016/801), Blue Card (2021/1883), single permit (2024/1233), free movement (2004/38) | EU Publications Office, same text as EUR-Lex | Official, as adopted; directives bind Belgium through national law, and later amendments may be missing |

Also available, not indexed: GDPR, Data Protection Act, European Convention on Human Rights, well-being at work, belgium.be justice pages.

## Looked for, not found

Law of 19 July 1991 on the registers, Royal Decree of 8 October 1981, Act of 3 July 1978 on employment contracts: not fetched, Justel addresses unknown. Official regional work-permit pages and the FPS Employment minimum-wage page: addresses tried returned 404.

## What this repository contains

Belgian legislation and official acts are not protected by copyright (Code of Economic Law, art. XI.172 §2), and EU texts may be reused with the source named. Only texts from government and EU sources are in this repository.

Files marked † come from law firms, universities and other non-government sites. They are not redistributed here: they are listed in `.gitignore`, and `scripts/fetch_corpus.py` downloads the ones it covers from the links above. The evaluation in `docs/EVAL.md` was run with them in the index.
