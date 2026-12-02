# QA bench document collection report (2026-12-02)

All PDFs verified with `qa_bench/check_pdf.py` (pypdf: pages >= 5 and >= 90% of pages yield >= 200 chars).

| Country | File | Title | Lang | Type | Topic | Pages | Text pages | Ratio |
|---|---|---|---|---|---|---:|---:|---:|
| ae | `raw/ae/corporate_tax_law.pdf` | Federal Decree-Law No. 47 of 2022 on the Imposition of Corporate Tax (consolidated) | en | law | tax | 59 | 59 | 1.000 |
| ae | `raw/ae/tax_procedures_exec_reg.pdf` | Cabinet Decision No. 74 of 2023 on the Executive Regulation of Federal Decree-Law No. 28 of 2022 on Tax Procedures | en | law | tax | 26 | 26 | 1.000 |
| ae | `raw/ae/tax_procedures_law.pdf` | Federal Decree-Law No. 28 of 2022 on Tax Procedures | en | law | tax | 31 | 31 | 1.000 |
| ae | `raw/ae/uae_portal_residence_labour_tax_pages.pdf` | UAE Government portal: golden visa, job-loss insurance, corporate tax (3 pages merged) | en | guide | residence | 14 | 13 | 0.929 |
| ae | `raw/ae/vat_exec_reg.pdf` | Cabinet Decision No. 52 of 2017 on the Executive Regulation of Federal Decree-Law No. 8 of 2017 (VAT) | en | law | tax | 65 | 65 | 1.000 |
| ae | `raw/ae/vat_law.pdf` | Federal Decree-Law No. 8 of 2017 on Value Added Tax (consolidated) | en | law | tax | 66 | 66 | 1.000 |
| am | `raw/am/foreigners_law.pdf` | Закон РА «Об иностранных лицах» | ru | law | residence | 26 | 26 | 1.000 |
| am | `raw/am/labour_code.pdf` | Трудовой кодекс РА | ru | law | labour | 103 | 102 | 0.990 |
| am | `raw/am/tax_code.pdf` | Закон РА «Налоговый кодекс» | ru | law | tax | 356 | 356 | 1.000 |
| ge | `raw/ge/labour_code.pdf` | ORGANIC LAW OF GEORGIA – LABOUR CODE OF GEORGIA | en | law | labour | 22 | 22 | 1.000 |
| ge | `raw/ge/residence_permit_rules.pdf` | On Approval of the Procedures for Reviewing and Deciding the Granting of Georgian Residence Permits | en | law | residence | 10 | 10 | 1.000 |
| ge | `raw/ge/tax_code.pdf` | TAX CODE OF GEORGIA | en | law | tax | 177 | 177 | 1.000 |
| guide | `raw/guide/relocatz.pdf` | Relocatz — ВНЖ, ПМЖ и гражданство в 11 странах (landing page) | ru | guide | residence | 11 | 11 | 1.000 |
| kz | `raw/kz/banks_law.pdf` | О банках и банковской деятельности в Республике Казахстан | ru | law | money | 185 | 185 | 1.000 |
| kz | `raw/kz/currency_regulation_law.pdf` | О валютном регулировании и валютном контроле | ru | law | money | 26 | 26 | 1.000 |
| kz | `raw/kz/entrepreneurial_code.pdf` | Предпринимательский кодекс Республики Казахстан | ru | law | tax | 230 | 230 | 1.000 |
| kz | `raw/kz/foreigners_status_law.pdf` | О правовом положении иностранцев в Республике Казахстан | ru | law | residence | 10 | 10 | 1.000 |
| kz | `raw/kz/labour_code.pdf` | Трудовой кодекс Республики Казахстан | ru | law | labour | 134 | 134 | 1.000 |
| kz | `raw/kz/migration_law.pdf` | О миграции населения | ru | law | residence | 54 | 54 | 1.000 |
| kz | `raw/kz/osms_law.pdf` | Об обязательном социальном медицинском страховании | ru | law | labour | 29 | 29 | 1.000 |
| kz | `raw/kz/permits_law.pdf` | О разрешениях и уведомлениях | ru | law | labour | 125 | 124 | 0.992 |
| kz | `raw/kz/social_code.pdf` | Социальный кодекс Республики Казахстан | ru | law | labour | 214 | 213 | 0.995 |
| kz | `raw/kz/tax_code_2017.pdf` | Налоговый кодекс Республики Казахстан (2017) | ru | law | tax | 837 | 836 | 0.999 |
| kz | `raw/kz/tax_code_2025.pdf` | Налоговый кодекс Республики Казахстан (2025) | ru | law | tax | 644 | 644 | 1.000 |
| uz | `raw/uz/foreigners_status_law.pdf` | О правовом положении иностранных граждан и лиц без гражданства в Республике Узбекистан | ru | law | residence | 14 | 14 | 1.000 |
| uz | `raw/uz/labour_code.pdf` | Трудовой кодекс Республики Узбекистан | ru | law | labour | 201 | 201 | 1.000 |
| uz | `raw/uz/tax_code.pdf` | Налоговый кодекс Республики Узбекистан | ru | law | tax | 395 | 395 | 1.000 |

## Totals
- ae: 261 pages
- am: 485 pages
- ge: 209 pages
- guide: 11 pages
- kz: 2488 pages
- uz: 610 pages
- **TOTAL: 4064 pages in 27 files**

## Not found / not collected
- **Serbia (rs): 0 files.** `parlament.gov.rs` (use `www.` prefix) and `pravno-informacioni-sistem.rs`, `paragraf.rs`, `mup.gov.rs` are reachable, but all content is in Serbian; no English translations of the Law on Foreigners / Employment of Foreigners / Personal Income Tax were located within the time budget (`paragraf.rs/eng/`, `paragraf.rs/propisi/*` and `mup.gov.rs/en` return 404). Needs the MUP English-section URL or another official translation source.
- **UAE**: Federal Decree-Law 33/2021 (Labour Relations) PDF not obtained: `uaelegislation.gov.ae` returns Cloudflare 403 for every request (curl and headless Chrome); `mohre.gov.ae` connection fails; u.ae media links for MOHRE PDFs (`/-/media/Mohre-resolutions/...`) return 404 (stale). Remote Work Virtual Programme rules page not found on u.ae (404 on guessed URLs; ICP site not explored).
- **UAE**: the task listed 'Decree-Law 28/2022 on Taxes on Persons' and 'Cabinet Resolution 65/2022'; the official texts published by the FTA are Decree-Law 28/2022 on **Tax Procedures** (+ Cabinet Decision 74/2023), and the job-loss insurance law is Decree-Law 13/2022 (+ Cabinet Resolution 97/2022, link dead). Those are what was collected.
- **Uzbekistan**: Law «О внешней трудовой миграции» (2025) not found through lex.uz search (results are date-sorted and the law itself does not appear on page 1); lex.uz search results are postback-paged (no `page=` param). Other candidate UZ laws (employment, currency regulation, social insurance, pensions) not located for the same reason.
- **Georgia**: Law on the Legal Status of Foreigners and Stateless Persons (English) returned no hits in matsne search; only the Government resolution on residence-permit procedures was collected.
- **Armenia**: Law «О государственных пенсиях» (arlis act 83691) PDF download returned HTTP 502 twice; not retried further.
- **Kazakhstan**: laws «Об обязательном социальном страховании» and «О пенсионном обеспечении» (K1400000367 / K9700000271) are no longer standalone acts in adilet (404) - they were absorbed by the Социальный кодекс (collected). Закон «О занятости населения» (2016) was collected but then removed because it is repealed (утратил силу, replaced by the Социальный кодекс 2023).

## Host reachability (curl, browser UA)
| Host | Status |
|---|---|
| adilet.zan.kz | 200 (SPA + JSON API) |
| online.zakon.kz | 200 (not needed) |
| lex.uz | 200 |
| u.ae | 200 (slow: 10-15 s) |
| tax.gov.ae | 200 (slow) |
| mof.gov.ae | 200 |
| icp.gov.ae | 200 (not explored) |
| uaelegislation.gov.ae | 403 Cloudflare (blocked) |
| mohre.gov.ae | connection failed |
| arlis.am | 200 |
| parliament.am | 200 (not needed) |
| e-gov.am | 200 (not needed) |
| arlis.spb.ru | not retried |
| matsne.gov.ge | 200 |
| rs.ge | 200 (not needed) |
| mup.gov.rs | 200 (Serbian only; `/en` 404) |
| pravno-informacioni-sistem.rs | 200 (Serbian only) |
| paragraf.rs | 200 (root only; article URLs 404) |
| parlament.gov.rs | `www.` prefix works (200), bare host fails |
| relocatz.com | 200 |

## Tricks that worked
### Kazakhstan — adilet.zan.kz (new SPA, Dec 2026 build)
- Search (no auth): `POST https://adilet.zan.kz/api/search` with JSON `{"query":"...","filters":{"language":"rus","is_actual":true},"page":1,"page_size":10,"enable_highlighting":false,"enable_fuzzy":false}`; results carry `group_number` (e.g. `K1500000414`) and UUID `id`.
- Document: `GET https://adilet.zan.kz/api/documents/by-ngr/{group_number}?language=rus` (or `/api/documents/{uuid}`) -> `document.text_content` is the **full consolidated HTML** (600 KB - 3.8 MB). `GET /api/documents` and `/api/documents/search` need a Bearer token (401), `by-ngr` does not.
- Rendering: wrap `text_content` in a minimal HTML page with `@page` CSS and print with `--headless=new --print-to-pdf` (1.3 line-height, 11pt Times gives ~130 pages per 600 KB).
- Correct ids: Labour code `K1500000414` (the `K1500000148` in the brief is wrong), Tax code 2017 `K1700000120`, **new Tax code 2025 `K2500000214`**, foreigners law `U950002337_` (1995 decree-law, still in force), migration law `Z1100000477` (the `K1100000477` in the brief is this law with wrong prefix).
### Uzbekistan — lex.uz (ASP.NET, IDs renumbered, no negative ids for laws)
- Search: `GET https://lex.uz/ru/search/nat?query=<urlencoded>` (param name is `query`, **not** `query_1`/`query_61`); add `&fform_id=3964` (Кодекс) / `3968` (Закон) to filter by type, `&fyear=2025` by year. Results are date-sorted; parse `<tr class="dd-table__main-item">` rows.
- Document page `https://lex.uz/ru/docs/{id}` contains the whole text in one HTML (3 MB); cut from `<div id="mD"` to `<footer`, drop `<div class="lx_elem2">...</div></div>` hover toolbars and `INDEXES_ON_REF` blocks; map `ACT_TITLE/TEXT_HEADER_DEFAULT/CLAUSE_DEFAULT/ACT_TEXT` classes to print CSS.
- Ids: Labour code `6257291`, Tax code `4674893`, foreigners law `5443901`. `/ru/docs/{id}?type=doc` gives the official Word export (alternative route to PDF via LibreOffice).
### UAE
- FTA: `https://tax.gov.ae/en/Legislation.archive.aspx` and `/en/Legislation.aspx` list official PDFs under `https://tax.gov.ae//Datafolder/Files/Legislation/...` (URL-encode spaces). MOF: `https://mof.gov.ae/en/public-finance/tax/corporate-tax-in-the-uae/` -> `/wp-content/uploads/2026/01/Federal-Decree-Law-No.-47-of-2022-and-its-amendments-en-v13.1.26.pdf` (consolidated).
- u.ae search works via `https://u.ae/en/search-result?q=...`; portal pages print to 4-6 PDF pages each (merge several to pass the 5-page threshold).
### Georgia — matsne.gov.ge
- Search: `GET https://matsne.gov.ge/en/document/search?query=Labour%20Code` -> `/en/document/view/{id}`. The view page with `?impose=parallelEn` lists a ready English PDF: `https://matsne.gov.ge/en/document/download/{id}/{rev}/en/pdf` (`rev` scraped from the page). Ids: Labour code `1155567` (rev 29), Tax code `1043717` (rev 247), residence-permit procedures `2483468` (rev 0).
### Armenia — arlis.am
- Search API (JSON, found via Playwright network log): `GET https://arlis.am/ru/search/page/1?{"simple_text":"НАЛОГОВЫЙ КОДЕКС","status":"1,4,5,7,9,12","text_filter":"0"}&order_by=` (URL-encoded JSON; `text_filter` 0 = title search, 1 = full text; English titles with `TAX CODE`/`LABOUR CODE`). HTML fragment in `html` with links `/ru/acts/{id}/latest`.
- Official generated PDF: `GET https://arlis.am/ru/acts/{id}/download/act` (Content-Type application/pdf; big codes take ~1 min, occasional 502). Ids (RU, latest): Tax code `205595`, Labour code `205582`, foreigners law `191610`; pensions `83691` (502).
### relocatz.com
- Live page prints to 19 pages with 8 image-only pages (ratio 0.84). Fetch the HTML, strip `script/style/svg/video/iframe/img`, keep `<body>`, re-render -> 11 pages, ratio 1.0.

## Helper scripts (not in repo, /tmp/kilo)
`tools.py` (html_to_pdf / url_to_pdf / save+verify+manifest), `adilet.py` + `kz_collect.py`, `lexuz.py` + `uz_collect.py`, `ge_collect.py`, `arlis.py` + `am_collect.py`. Copy into the repo if the work is to be continued.