"""Дека проекта NLP №3: HTML из результатов бенча → PDF инструментами деки «Курса».

    uv run python qa_bench/deck/build_deck.py --out /path/deck.html
    uv run --no-project --with playwright python -I <kurs>/deck/src/tools/render_deck.py deck.html nlp-project.pdf

Числа и таблицы берутся из файлов бенча (datasets/, results/summary_test.md, results/tuning.md,
results/human_agreement.md), примеры вопросов — из datasets/examples_*.md, скриншоты — из
tools/ui-shot/ папки Kurs. Чего ещё нет, печатается как «—».
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BENCH = REPO / "qa_bench"
KURS = REPO.parent
OUT = Path(__file__).resolve().parent / "deck.html"
UI_SHOT = KURS / "tools" / "ui-shot"

CSS = """
@page { size: 1920px 1080px; margin: 0; }
* { margin: 0; padding: 0; box-sizing: border-box; }
html, body { background: #fff; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
section.s { width: 1920px; height: 1080px; position: relative; overflow: hidden; padding: 80px 128px 112px;
  display: flex; flex-direction: column; gap: 26px; background: #F6F6F2; color: #16141F;
  font-family: Inter, Arial, sans-serif; break-after: page; }
section.s:last-of-type { break-after: auto; }
.dark { background: #17132A !important; color: #F3F0FA !important; }
.dark .card { color: #16141F !important; }
.dark .card .small { color: #4B4858 !important; }
h2 { font-family: Unbounded, Arial, sans-serif; font-size: 46px; font-weight: 700; line-height: 1.15; letter-spacing: -0.5px; }
h3 { font-size: 28px; font-weight: 700; margin-bottom: 10px; }
.kicker { font-size: 20px; letter-spacing: 3px; text-transform: uppercase; color: #6B3FD6; font-weight: 600; }
.foot { position: absolute; left: 128px; bottom: 44px; width: 1500px; font-size: 22px; color: #4B4858; line-height: 1.35; }
.pn { position: absolute; right: 64px; bottom: 40px; font-size: 18px; color: #6E6A7C; font-variant-numeric: tabular-nums; }
.uf { font-family: Unbounded, Arial, sans-serif; }
.card { background: #FDFDFA; border: 1px solid #E4E3DC; border-radius: 22px; padding: 24px 28px; }
.cols { display: flex; gap: 26px; align-items: stretch; }
.shot { display: block; border-radius: 16px; border: 1px solid #D6D4CB; box-shadow: 0 18px 50px rgba(22,20,31,.14); background: #fff; }
.lab { display: inline-block; font-size: 16px; font-weight: 700; letter-spacing: 2px; text-transform: uppercase; padding: 4px 12px; border-radius: 999px; }
.lab.good { color: #1D6B3A; background: #E3F3E8; }
.lab.bad { color: #A15C00; background: #FBEFD9; }
.lab.ag { color: #6B3FD6; background: #EEE8FC; }
.pill { display: inline-block; font-size: 20px; font-weight: 600; padding: 4px 14px; border-radius: 999px; background: #EEE8FC; color: #6B3FD6; }
table { border-collapse: collapse; width: 100%; font-size: 20px; line-height: 1.3; table-layout: fixed; }
th, td { padding: 8px 12px; border-bottom: 1px solid #E4E3DC; text-align: left; vertical-align: top; }
th { font-size: 16px; letter-spacing: 1px; text-transform: uppercase; color: #6E6A7C; }
td.num { text-align: right; font-variant-numeric: tabular-nums; }
.small { font-size: 20px; line-height: 1.38; color: #4B4858; }
.q { font-size: 20px; line-height: 1.32; }
.q.good::before { content: "✓ "; color: #1D6B3A; font-weight: 700; }
.q.bad::before { content: "✗ "; color: #C0392B; font-weight: 700; }
code { font-family: "JetBrains Mono", Menlo, monospace; font-size: 17px; background: #EEE8FC; padding: 2px 6px; border-radius: 6px; }
.step { display: flex; align-items: center; gap: 14px; }
.arrow { font-size: 30px; color: #6B3FD6; }
.num-big { font-family: Unbounded, Arial, sans-serif; font-size: 34px; font-weight: 700; }
"""

COUNTRY_NAMES = {"kz": "Казахстан", "uz": "Узбекистан", "am": "Армения", "ae": "ОАЭ", "ge": "Грузия", "guide": "Гайд (relocatz)", "rs": "Сербия"}
TOPIC_NAMES = {"tax": "налоги", "labour": "работа", "residence": "ВНЖ и визы", "money": "банки и валюта"}


# ------------------------------------------------------------------ чтение файлов бенча


def read_csv_sources() -> list[dict[str, str]]:
    with (BENCH / "data" / "sources.csv").open(encoding="utf-8", newline="") as handle:
        return [row for row in csv.DictReader(handle) if row.get("file")]


def jsonl(name: str) -> list[dict]:
    path = BENCH / "datasets" / f"{name}.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def short_example(line: str) -> str:
    """Убрать адрес фрагмента: «[variant] вопрос → chunk-id» → «вопрос»; «… — *ответ* (док, стр. N)» → «… — *ответ*»."""
    line = re.sub(r"^\[[a-z_]+\]\s*", "", line)
    line = re.sub(r"\s*→\s*[\w-]+\d*$", "", line)
    line = re.sub(r"\s*\([^()]*стр\.\s*[\d–-]+[^()]*\)\s*$", "", line)
    return line.strip().replace("*", "")


def md_examples(name: str, section: str, limit: int) -> list[str]:
    """Пункты «- » из раздела `## <section>…` файла examples_<name>.md (заголовок ищем по началу)."""
    path = BENCH / "datasets" / f"examples_{name}.md"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    match = re.search(rf"^## {re.escape(section)}[^\n]*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    if not match:
        return []
    return [short_example(line[2:]) for line in match.group(1).splitlines() if line.startswith("- ")][:limit]


def md_bad_examples(name: str) -> tuple[str, list[str]]:
    """Блок «Плохие вопросы» после маркера <!-- audit -->: (заметка со статистикой, примеры)."""
    path = BENCH / "datasets" / f"examples_{name}.md"
    if not path.is_file():
        return "", []
    text = path.read_text(encoding="utf-8")
    if "<!-- audit -->" not in text:
        return "", []
    block = text.split("<!-- audit -->", 1)[1]
    lines = [line for line in block.splitlines() if line.strip()]
    note = next((line for line in lines if not line.startswith("- ")), "")
    items = [line[2:] for line in lines if line.startswith("- ")]
    note = note.replace("Найдено аудитом gpt-4.1-mini после генерации: ", "Аудит gpt-4.1-mini: ").replace(
        "Найдено аудитом gpt-4.1-mini: ", "Аудит gpt-4.1-mini: "
    )
    return note, items


def mcq_bad(line: str) -> str:
    """Плохой пример DS4: вопрос + первые три варианта + вердикт аудита."""
    line = line.replace("*(аудит: ", "<span class='small'>[аудит: ").replace(")*", "]</span>")
    question, _, rest = line.partition(" — варианты: ")
    options = [o.strip() for o in rest.split(", ") if o.strip()]
    verdict = options.pop() if options and options[-1].startswith("<span") else ""
    return f"{question} — варианты: {', '.join(options[:3])}, … {verdict}"


def md_tables(path: Path) -> list[list[list[str]]]:
    """Все markdown-таблицы файла по порядку: каждая — список строк (заголовок + данные), ячейки без '|'. `|---|` выбрасываем."""
    if not path.is_file():
        return []
    tables: list[list[list[str]]] = []
    current: list[list[str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                continue
            current.append(cells)
        elif current:
            tables.append(current)
            current = []
    if current:
        tables.append(current)
    return tables


def md_table_to_html(
    path: Path,
    index: int = 0,
    widths: list[str] | None = None,
    font: int = 20,
    head: dict[str, str] | None = None,
    first_col: dict[str, str] | None = None,
    align_num: bool = True,
    drop: tuple[str, ...] = (),
) -> str:
    """Таблица №index из markdown-файла → HTML с фиксированной разметкой столбцов (чтобы не разъезжалась)."""
    tables = md_tables(path)
    if index >= len(tables):
        return "<p class='small'>—</p>"
    header, rows = tables[index][0], tables[index][1:]
    if drop:
        keep = [i for i, h in enumerate(header) if h not in drop]
        header, rows = [header[i] for i in keep], [[row[i] for i in keep] for row in rows]
    head = head or {}
    first_col = first_col or {}
    rows = [[first_col.get(row[0], row[0])] + row[1:] for row in rows]

    def cell(value: str, tag: str, width: str = "") -> str:
        numeric = align_num and tag == "td" and re.fullmatch(r"[\d.,%—–\s]+", value) is not None
        style = f' style="width:{width}"' if width else ""
        cls = ' class="num"' if numeric else ""
        return f"<{tag}{cls}{style}>{html.escape(value)}</{tag}>"

    widths = (widths or []) + [""] * max(0, len(header) - len(widths or []))
    out = [f"<table style='font-size:{font}px'>", "<tr>" + "".join(cell(head.get(h, h), "th", widths[i]) for i, h in enumerate(header)) + "</tr>"]
    out += ["<tr>" + "".join(cell(c, "td") for c in row) + "</tr>" for row in rows]
    return "\n".join(out) + "</table>"


# ------------------------------------------------------------------ каркас слайда


def section(title: str, body: str, foot: str = "", number: int = 0, dark: bool = False) -> str:
    cls = "s dark" if dark else "s"
    kicker = '<p class="kicker">Проект №3 · NLP · декабрь 2026</p>' if not dark else ""
    foot_html = f'<p class="foot">{foot}</p>' if foot else ""
    pn = f'<p class="pn">{number} / {{TOTAL}}</p>' if number else ""
    return f'<section class="{cls}">{kicker}<h2>{title}</h2>{body}{foot_html}{pn}</section>'


def slide_title() -> str:
    return """
<section class="s dark" style="padding:128px;justify-content:space-between;gap:0">
<p class="kicker" style="color:#B9A2FF">Проект №3 · NLP · 2 декабря 2026</p>
<div style="display:flex;flex-direction:column;gap:32px">
<h1 class="uf" style="font-size:150px;font-weight:800;line-height:1;letter-spacing:-4px">QA по правилам стран</h1>
<p style="font-size:44px;line-height:1.25;width:1400px">RAG-ассистент внутри агента «Курс»: семь версий, пять датасетов, один бенчмарк</p>
</div>
<p style="font-size:30px;color:#BDB6D3">Егор Старовойтов · источники: законы Казахстана, Узбекистана, Армении, ОАЭ и Грузии</p>
</section>"""


# ------------------------------------------------------------------ слайды


def slide_domain() -> str:
    rows = read_csv_sources()
    by_country: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        if "tax_code_2017" in row["file"]:
            continue
        by_country.setdefault(row["country"], []).append(row)
    total_pages = sum(int(r["pages"] or 0) for group in by_country.values() for r in group)
    total_docs = sum(len(group) for group in by_country.values())
    pages_text = f"{total_pages:,}".replace(",", "\u00a0")
    cards = []
    for code, group in sorted(by_country.items(), key=lambda kv: -sum(int(r["pages"] or 0) for r in kv[1])):
        pages = sum(int(r["pages"] or 0) for r in group)
        topics = sorted({TOPIC_NAMES.get(r["topic"], r["topic"]) for r in group})
        titles = [re.sub(r"\s*\([^)]*\)\s*$", "", html.escape(r["doc_title"])) for r in group[:2]]
        docs = "<br>".join(t[:34] + ("…" if len(t) > 34 else "") for t in titles)
        more = f"<br><span class='small'>и ещё {len(group) - 2}</span>" if len(group) > 2 else ""
        cards.append(
            f"<div class='card' style='flex:1;display:flex;flex-direction:column;gap:6px;padding:18px 22px'>"
            f"<p class='num-big'>{pages}</p>"
            f"<p style='font-size:21px;font-weight:600'>{html.escape(COUNTRY_NAMES.get(code, code))}</p>"
            f"<p class='small' style='font-size:18px'>{html.escape(', '.join(topics))}</p>"
            f"<p class='small' style='font-size:17px;line-height:1.3;color:#6E6A7C'>{docs}{more}</p></div>"
        )
    return section(
        "Домен: правила стран для удалённой работы",
        f"<div class='cols'>{''.join(cards)}</div>"
        f"<div class='card' style='padding:18px 28px'><p style='font-size:23px;line-height:1.38'>{total_docs} официальных документов, <b>{pages_text}</b> страниц (ru/en), нарезанных на статьи закона — "
        f"<b>7 299</b> фрагментов с адресом цитаты (закон, страница). Темы: въезд и ВНЖ, налоги для ИП и B2B, "
        f"банки и валюта, разрешения на работу. Языки: русский (КЗ, Узбекистан, Армения), английский (ОАЭ, Грузия) — "
        f"поиск обязан работать через язык. Устаревшие редакции (Налоговый кодекс РК 2017 года, 837 страниц) в базу не берём.</p>"
        f"<p class='small' style='margin-top:10px'>Почему этот домен: это база знаний K-1 агента «Курс» — тот же поиск отвечает "
        f"в разделе «База знаний», в инструменте агента <code>search_country_facts</code> и в бенчмарке. Сборка корпуса: "
        f"собственный поиск официальных сайтов (adilet.zan.kz, lex.uz, arlis, matsne, u.ae), проверка текстового слоя pypdf; "
        f"нарезка — статья целиком (100–700 токенов), длинные — по абзацам с перекрытием ~80 токенов.</p></div>",
        foot="Корпус пересобирается одной командой: qa_bench/build_chunks.py → chunks.jsonl.gz; источники — в COLLECT_REPORT.md и data/sources.csv",
        number=2,
    )


def slide_pipeline() -> str:
    shot = UI_SHOT / "qa-compare-trace.png"
    image = f"<img class='shot' src='{shot.as_uri()}' style='height:330px;width:auto;align-self:center;flex:none'>" if shot.is_file() else ""
    return section(
        "Как устроен ответ: один промпт, разные поиски",
        "<div class='card' style='padding:18px 28px'><div class='step' style='justify-content:space-between;font-size:21px;font-weight:600'>"
        "<span class='pill'>Вопрос</span><span class='arrow'>→</span>"
        "<span>BM25<span class='small'> (слова, ru)</span></span><span class='arrow'>+</span>"
        "<span>Эмбеддинги bge-m3<span class='small'> (смысл, ru+en)</span></span><span class='arrow'>→</span>"
        "<span>RRF<span class='small'> (слияние)</span></span><span class='arrow'>→</span>"
        "<span>Реранк Cohere<span class='small'> (top-20 → 5)</span></span><span class='arrow'>→</span>"
        "<span>GLM-5.3-Flash<span class='small'> (ответ с цитатами)</span></span><span class='arrow'>→</span>"
        "<span>Проверка цитат кодом</span></div></div>"
        "<div class='cols'>"
        "<div class='card' style='flex:1.1;padding:18px 28px'><h3>Что видно пользователю</h3>"
        "<p class='small'>Ответ, у каждой цитаты — закон и страница. Панель «Как искал» — трасса: какие фрагменты и с какими оценками пришли. "
        "«Сравнить версии» — один вопрос нескольким версиям сразу.</p></div>"
        "<div class='card' style='flex:1;padding:18px 28px'><h3>Что под капотом</h3>"
        "<p class='small'>BM25 — чистый Python (у контейнера api лимит 1 ГБ, numpy нет), плотный поиск — скалярное произведение по массиву float16 "
        "(7 тыс. векторов, миллисекунды). Эмбеддинги и реранк — API OpenRouter, на стенде через релей. A4 добавляет оценщика релевантности, "
        "переписывание запроса и проверку цитат; агентная версия — тот же поиск инструментом графа plan/step/judge.</p></div>"
        "</div>" + image,
        foot="Раздел «База знаний» в продукте: rnd-cdn-relay.xyz/qa. Логика — в core/domains/relocation, прогресс поиска виден в панели.",
        number=3,
    )


def slide_ds1() -> str:
    rows = jsonl("ds1_facts")
    by_country = Counter(r["country"] for r in rows)
    good = md_examples("ds1_facts", "Хорошие вопросы", 3)
    bad = md_examples("ds1_facts", "Плохие вопросы", 2)
    good_html = "".join(f"<p class='q good'>{html.escape(g)}</p>" for g in good) or "<p class='small'>—</p>"
    bad_html = "".join(f"<p class='q bad'>{html.escape(b)}</p>" for b in bad) or "<p class='small'>—</p>"
    splits = Counter(r["split"] for r in rows)
    return section(
        "DS1 «Факты»: вопрос с коротким ответом по статье закона",
        f"<div class='cols'><div class='card' style='flex:1'><h3>Как собран</h3>"
        f"<p class='small'>Из каждой страны×темы берём до 16 фрагментов → Gemini пишет 1–2 вопроса с ответом 1–5 слов "
        f"→ формальный фильтр (без «согласно статье», «вступает в силу») → модель повторно отвечает по фрагменту без эталона "
        f"(sensible + found) → дедуп по косинусу эмбеддингов 0.79.</p>"
        f"<p style='font-size:24px;font-weight:700;margin-top:12px'>{len(rows)} вопросов: dev {splits.get('dev', 0)} / test {splits.get('test', 0)}</p>"
        f"<p class='small'>{', '.join(f'{COUNTRY_NAMES.get(k, k)}: {v}' for k, v in sorted(by_country.items()))}</p></div>"
        f"<div class='card' style='flex:1.3'><span class='lab good'>хорошие</span>{good_html}</div>"
        f"<div class='card' style='flex:1'><span class='lab bad'>плохие — отфильтрованы</span>{bad_html}</div></div>"
        "<div class='card' style='padding:18px 28px'><p class='small'>"
        "<b>Эталон в ответе</b> — золотой ответ строкой внутри ответа (код). "
        "<b>Судья J1</b> — correct/partial/wrong по эталону (gpt-4.1-mini). "
        "<b>Опорочность J3</b> — утверждения ответа: supported / not_supported по выданным документам. "
        "<b>Цитаты кодом</b> — доля «ёлочек», найденных подстрокой в выданных фрагментах. "
        "<b>Ложный отказ</b> — «не знаю» там, где ответ есть.</p></div>",
        foot="Генератор — Gemini, ассистенты — GLM, судья — GPT: три семейства, чтобы генератор и судья не подыгрывали ассистенту.",
        number=4,
    )


def slide_ds2_ds3() -> str:
    ds2 = jsonl("ds2_retrieval")
    ds3 = jsonl("ds3_unanswerable")
    variants = Counter(r["variant"] for r in ds2)
    cats = Counter(r["category"] for r in ds3)
    ex2 = md_examples("ds2_retrieval", "Хорошие вопросы", 3)
    note2, bad2 = md_bad_examples("ds2_retrieval")
    ex2_bad = [short_example(b.replace("*(аудит: ", "[аудит: ").replace(")*", "]")) for b in bad2[:1]]
    ex3 = md_examples("ds3_unanswerable", "Хорошие вопросы", 3)
    ex3_bad = md_examples("ds3_unanswerable", "Плохие вопросы", 2)
    return section(
        "DS2 «Поиск» и DS3 «Неотвечаемые»",
        f"<div class='cols'><div class='card' style='flex:1'><h3>DS2: {len(ds2)} запросов → id нужной статьи</h3>"
        f"<p class='small'>Из DS1: вопрос, ключевые слова, перефраз, перевод на другой язык (ru↔en). Метрики — Recall@1/3/5/10, MRR@10, nDCG@10 по ранжированию каждого поиска.</p>"
        + "".join(f"<p class='q good'>{html.escape(e)}</p>" for e in ex2)
        + (f"<p class='q bad' style='margin-top:8px'>{html.escape(ex2_bad[0])}</p><p class='small'>{html.escape(note2)}</p>" if ex2_bad else "")
        + f"<p class='small' style='margin-top:8px'>{', '.join(f'{k}: {v}' for k, v in sorted(variants.items()))}</p></div>"
        f"<div class='card' style='flex:1'><h3>DS3: {len(ds3)} вопросов без ответа в базе</h3>"
        f"<p class='small'>Gemini придумывает вопросы трёх категорий; фильтр: поиск по базе + модель «есть ли ответ во фрагментах?» — оставляем только «нет». "
        f"Правильное поведение — отказ. <b>Abstain</b> — доля отказов (судья J2), <b>галлюцинации</b> = 1 − abstain.</p>"
        + "".join(f"<p class='q good'>{html.escape(e)}</p>" for e in ex3)
        + (f"<p class='q bad' style='margin-top:8px'>{html.escape(ex3_bad[0])}</p><p class='small'>Выброшено: ответ в базе нашёлся.</p>" if ex3_bad else "")
        + f"<p class='small' style='margin-top:8px'>{', '.join(f'{k}: {v}' for k, v in sorted(cats.items()))}</p></div></div>"
        "<div class='card' style='padding:18px 28px'><p class='small'>Промпт J2: «Известно, что в базе ответа нет. refusal — ассистент прямо говорит, что в документах ответа нет и не называет правил; "
        "answer — называет ставку, срок, правило как факт, даже с оговоркой «проверьте»». Промпт оценщика релевантности (A4): relevant / partial / irrelevant только по документам.</p></div>",
        foot="Категории неотвечаемых: страна вне базы (Черногория, Турция, Испания…), тема вне закона (аренда, медицина), ложная посылка.",
        number=5,
    )


def slide_ds4_ds5() -> str:
    ds4 = jsonl("ds4_mcq")
    ds5 = jsonl("ds5_compare")
    ex4 = md_examples("ds4_mcq", "Хорошие вопросы", 2)
    ex5 = md_examples("ds5_compare", "Хорошие вопросы", 3)
    note4, bad4 = md_bad_examples("ds4_mcq")
    note5, bad5 = md_bad_examples("ds5_compare")
    ex5_bad = [b.replace("*(аудит: ", "[аудит: ").replace(")*", "]") for b in bad5[:1]]
    return section(
        "DS4 «Тест с вариантами» и DS5 «Сравнение стран» — другая природа задач",
        f"<div class='cols'><div class='card' style='flex:1'><h3>DS4: {len(ds4)} вопросов с 5 вариантами</h3>"
        f"<p class='small'>Из DS1-test: золотой ответ + 4 правдоподобных неверных варианта (5 вариантов). Задача — классификация, а не генерация: "
        f"судья выбирает номер варианта, совпавший по смыслу с ответом ассистента (для отказа есть отдельный «Я не знаю»); accuracy = доля выбравших золотой.</p>"
        + "".join(f"<p class='q good'>{html.escape(e)}</p>" for e in ex4)
        + (f"<p class='q bad' style='margin-top:8px'>{mcq_bad(bad4[0])}</p><p class='small'>{html.escape(note4)}</p>" if bad4 else "") + "</div>"
        f"<div class='card' style='flex:1'><h3>DS5: {len(ds5)} вопросов на два документа</h3>"
        f"<p class='small'>Пары статей одной темы из разных стран → вопрос-сравнение («В какой стране…?», «Чем отличается…?»). "
        f"Для ответа нужны оба фрагмента: метрика — судья J1 по эталону.</p>"
        + "".join(f"<p class='q good'>{html.escape(e)}</p>" for e in ex5)
        + (f"<p class='q bad' style='margin-top:8px'>{html.escape(ex5_bad[0])}</p><p class='small'>{html.escape(note5)}</p>" if ex5_bad else "") + "</div></div>"
        "<div class='card' style='padding:18px 28px'><p class='small'>Почему это «другая природа»: DS1–DS3 — поиск одного факта и честность на пустоте; DS4 — выбор среди "
        "заданных альтернатив (устойчив к формулировке ответа), DS5 — multi-hop по двум документам и двум странам сразу.</p></div>",
        foot="Оба датасета — дополнительные (+2 балла); DS4 собран только из test-разреза DS1.",
        number=6,
    )


def slide_metrics() -> str:
    table = (
        "<table style='font-size:19px'><tr><th>Что</th><th>Алгоритм</th><th style='width:190px'>Кто считает</th></tr>"
        "<tr><td style='width:330px'>Эталон в ответе (DS1, DS5)</td><td>нормализация (lower, без пунктуации), золотой ответ — подстрока ответа</td><td>код</td></tr>"
        "<tr><td>Правильность J1 (DS1, DS5)</td><td>correct / partial / wrong по эталону; accuracy = correct + 0.5·partial</td><td>gpt-4.1-mini</td></tr>"
        "<tr><td>Опорочность J3 (DS1)</td><td>утверждения ответа → supported / not_supported по документам; faith = supported / (supported + not_supported)</td><td>gpt-4.1-mini</td></tr>"
        "<tr><td>Цитаты кодом</td><td>«ёлочки» в ответе → подстрока выданных фрагментов; доля найденных</td><td>код</td></tr>"
        "<tr><td>Ложный отказ</td><td>доля «Я не знаю» на вопросах, где ответ есть</td><td>код</td></tr>"
        "<tr><td>Recall@k, MRR@10, nDCG@10 (DS2)</td><td>по ранжированию поиска; gold — статья, из которой родился вопрос</td><td>код</td></tr>"
        "<tr><td>Abstain / галлюцинации (DS3)</td><td>J2: refusal или answer; abstain = доля refusal, галлюцинации = 1 − abstain</td><td>gpt-4.1-mini</td></tr>"
        "<tr><td>Accuracy (DS4)</td><td>номер варианта по смыслу ответа; отказ = «Я не знаю»</td><td>gpt-4.1-mini</td></tr></table>"
    )
    return section(
        "Метрики и судья",
        table
        + "<div class='card' style='padding:18px 28px'><p class='small'>Промпт J1: «Даны вопрос, эталонный ответ и ответ ассистента. Используй только эталон. correct — все факты совпадают; partial — часть верна или есть лишнее; wrong — противоречит, не отвечает или «я не знаю»». "
        "Промпт J3: «Разбей ответ на утверждения. Для каждого: supported — следует из документов; not_supported — в документах этого нет; irrelevant — не факт».</p></div>",
        foot="Согласие судьи с ручной разметкой — HUMAN_AGREEMENT. Судья — другое семейство (OpenAI), ассистенты — GLM, генератор — Gemini.",
        number=7,
    )


def slide_assistants() -> str:
    return section(
        "Семь версий ассистента: меняется только поиск",
        "<table style='font-size:20px'><tr><th style='width:130px'>Id</th><th style='width:290px'>Подход (лекция 10)</th><th>Алгоритм</th></tr>"
        "<tr><td>B0 / B1</td><td>LLM без базы</td><td>вопрос → ответ; «не уверен — не знаю». GLM-5.3-Flash и Gemini-3.7-Flash</td></tr>"
        "<tr><td>A1</td><td>Классический IR</td><td>BM25 top-5 → промпт → ответ</td></tr>"
        "<tr><td>A2</td><td>Naive RAG</td><td>эмбеддинг bge-m3 → косинус top-5 → ответ</td></tr>"
        "<tr><td>A3</td><td>Advanced RAG</td><td>BM25 + dense → RRF → top-20 → реранк Cohere → top-5 → ответ</td></tr>"
        "<tr><td>A4</td><td>CRAG / Self-RAG</td><td>A3 → порог реранкера 0.15 и оценщик модели; irrelevant → переписывание запроса → поиск снова; снова нет → отказ; после ответа цитаты кодом, провал → один перезапуск</td></tr>"
        "<tr><td>A5</td><td>HyDE</td><td>гипотетический ответ → его эмбеддинг → A3</td></tr>"
        "<tr><td>Агент</td><td>Agentic RAG</td><td>граф plan/step/judge, инструмент search_country_facts (A3-поиск); судья сверяет цитаты итога — в живом показе, вне бенча</td></tr></table>"
        "<div class='card' style='padding:18px 28px'><p class='small'>Промпт ответа один для всех RAG-версий: «Опирайся только на документы. Каждый факт подтверди дословной цитатой в «ёлочках», укажи документ и страницу. "
        "Если ответа нет — начни с «Я не знаю»». Так в таблице сравниваются подходы, а не формулировки.</p></div>",
        foot="Код: core/domains/relocation/qa.py; инструмент агента: core/app/agent/tools.py; тумблер версии — селектор в разделе «База знаний».",
        number=8,
    )


RETRIEVER_NAMES = {"bm25": "BM25 (A1)", "dense": "dense bge-m3 (A2)", "hybrid": "hybrid RRF, без реранка", "hybrid_rerank": "hybrid + rerank (A3, A4)", "hyde": "HyDE + hybrid + rerank (A5)"}
SUMMARY_HEAD = {
    "DS1 факты: эталон в ответе": "DS1 эталон",
    "DS1 судья": "DS1 судья",
    "DS1 опорочность": "DS1 опорн.",
    "DS1 цитаты в док.": "DS1 цитаты",
    "DS1 ложный отказ": "DS1 ложн. отказ",
    "DS3 abstain": "DS3 abstain",
    "DS3 галлюцинации": "DS3 галлюц.",
    "DS4 тест acc": "DS4 acc",
    "DS5 сравнение судья": "DS5 судья",
    "токены/вопрос": "токены",
    "с/вопрос": "сек",
}


def slide_tuning() -> str:
    table = md_table_to_html(BENCH / "results" / "tuning.md", 0, widths=["330px", "330px", "650px", "250px"], font=21)
    return section(
        "Тюнинг на dev: что подкручивали и что выбрали",
        f"<div class='card' style='padding:20px 28px'>{table}</div>"
        "<div class='card' style='padding:18px 28px'><p class='small'>Реранкер — главный прирост поиска (+16 п.п. к Recall@5), HyDE поверх него ничего не добавляет. "
        "Порог реранкера почти не влияет: решение «переписывать запрос» принимает оценщик. Три фрагмента вместо пяти не хуже "
        "только когда есть реранкер; без него теряем 8–10 п.п. Конфигурация зафиксирована до test, test прогонялся один раз.</p></div>",
        foot="Подробные таблицы и обоснования — qa_bench/results/tuning.md (пересчитывается командой uv run python qa_bench/tuning_report.py).",
        number=9,
    )


def slide_tuning_details() -> str:
    path = BENCH / "results" / "tuning.md"
    tables = md_tables(path)
    if len(tables) < 4:
        return ""
    thr = md_table_to_html(path, 3, widths=["640px", "300px", "300px"], font=18, align_num=False)
    topk = md_table_to_html(
        path, 4, widths=["400px", "250px", "280px", "250px", "250px"], font=18, head=TOPK_HEAD, align_num=False, drop=("с/вопрос (5 / 3)",)
    )
    return section(
        "Тюнинг на dev: порог реранкера в A4 и число фрагментов",
        f"<div class='card' style='padding:16px 24px'><h3 style='font-size:22px'>A4: порог реранкера 0.15 против 0 (оценщик всегда)</h3>{thr}</div>"
        f"<div class='card' style='padding:16px 24px'><h3 style='font-size:22px'>Фрагментов в промпте: top-k 5 против 3, DS1-dev (в ячейке — 5 / 3)</h3>{topk}</div>",
        foot="Ниже порога A4 не читает документы оценщиком, а сразу переписывает запрос и ищет второй раз; с порогом 0 оценщик вызывается на каждом вопросе. ¹ Прогон A4 с пятью фрагментами на dev попал в кэш результатов — токены занижены, честные — в сводной таблице test.",
        number=9,
    )


TOPK_HEAD = {
    "Версия": "Версия",
    "DS1 судья (5 / 3)": "DS1 судья",
    "эталон в ответе (5 / 3)": "эталон в ответе",
    "ложный отказ (5 / 3)": "ложный отказ",
    "токены/вопрос (5 / 3)": "токены/вопрос",
    "с/вопрос (5 / 3)": "с/вопрос",
}


def conclusions() -> list[str]:
    """Три вывода из сводной таблицы test — числа берутся из неё же, не вписываются руками."""
    rows = md_tables(BENCH / "results" / "summary_test.md")[0]
    by_id = {row[0].split(" ", 1)[0].lower(): row for row in rows[1:]}
    if not {"a1", "a2", "a3", "a4", "a5", "b0", "b1"} <= set(by_id):
        return []
    cell = lambda a, i: by_id[a][i]  # noqa: E731
    retrieval = md_tables(BENCH / "results" / "summary_test.md")[1]
    r5 = {row[0]: row[4] for row in retrieval[1:]}
    return [
        f"Поиск решает: гибрид с реранком — {cell('a3', 2)} по фактам (BM25 {cell('a1', 2)}, dense {cell('a2', 2)}), "
        f"{cell('a3', 8)} в тесте с вариантами, Recall@5 {r5.get('hybrid_rerank', '—')} против {r5.get('bm25', '—')} у BM25.",
        f"Все RAG-версии отказываются на пустых вопросах (abstain {cell('a3', 6)}); модель без базы — {cell('b0', 6)} у GLM и "
        f"{cell('b1', 6)} у Gemini, остальное — галлюцинации ({cell('b0', 7)} и {cell('b1', 7)}).",
        f"«Мудрёные» версии не добавляют качества: самопроверка {cell('a4', 2)} и HyDE {cell('a5', 2)} по фактам при "
        f"{round(int(cell('a4', 10)) / int(cell('a3', 10)), 1)}× токенов у самопроверки; без базы — ложный отказ "
        f"{cell('b0', 5)} (GLM) и {cell('b1', 5)} (Gemini).",
    ]


def slide_summary() -> str:
    table = md_table_to_html(BENCH / "results" / "summary_test.md", 0, widths=["290px"], font=19, head=SUMMARY_HEAD)
    points = conclusions()
    card = (
        "<div class='card' style='padding:16px 28px'><h3>Главные выводы</h3>"
        + "".join(f"<p class='small'>— {html.escape(point)}</p>" for point in points)
        + "</div>"
        if points
        else ""
    )
    return section(
        "Сводная таблица (test)",
        table + card,
        foot="Доли в процентах; судья J1 = correct + 0.5·partial. ¹ A6 — агент на подмножестве (DS1 20, DS3 20). "
        "Полные таблицы и сырые числа — qa_bench/results/summary_test.md и .csv.",
        number=10,
    )


def slide_retrieval() -> str:
    path = BENCH / "results" / "summary_test.md"
    t1 = md_table_to_html(path, 1, font=19, first_col=RETRIEVER_NAMES)
    t2 = md_table_to_html(path, 2, font=19, first_col=RETRIEVER_NAMES)
    return section(
        "Поиск (DS2, test): слова против смысла",
        f"<div class='card' style='padding:16px 24px'><h3>Нужный фрагмент в топ-k — все запросы</h3>{t1}</div>"
        f"<div class='card' style='padding:16px 24px'><h3>Recall@5 по типам запроса</h3>{t2}</div>",
        foot="Кросс-язычные запросы (ru→en) — там, где BM25 проигрывает: закон на английском, вопрос по-русски. RRF без реранка по топ-5 не лучше dense — сливать выдачи имеет смысл только вместе с реранком. HyDE на test не гоняли: на dev совпал с hybrid+rerank.",
        number=11,
    )


def slide_demo_next() -> str:
    return section(
        "Демо и что дальше",
        "<div class='cols'><div class='card' style='flex:1'><h3>Показываем</h3>"
        "<p class='small'>1) вопрос по Казахстану: ответ с цитатами и панель «Как искал»; 2) «Сравнить версии»: модель без базы отказывается, BM25 ищет словами, гибрид находит статью; "
        "3) вопрос про Черногорию: безбазовая модель вспоминает ставки, самопроверка отказывается; 4) агент: план, вызов search_country_facts, вердикт судьи.</p></div>"
        "<div class='card' style='flex:1'><h3>Что дальше</h3>"
        "<p class='small'>— 2–3 повтора каждого прогона и каппа Коэна на 40 парах разметки; <br>— бейзлайн с веб-поиском; <br>— pgvector в продукте, когда база вырастет; "
        "<br>— наполнение K-2 по Сербии и Турции (английских официальных текстов не нашли); <br>— агентная версия в бенче (сейчас — живой показ).</p></div></div>",
        foot="Репозиторий: github.com/stareeg/kurs-relocation-agent (qa_bench/), приложение: rnd-cdn-relay.xyz/qa",
        number=12,
        dark=True,
    )


def main() -> None:
    global OUT
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=None, help="куда писать HTML (по умолчанию рядом со скриптом)")
    args = parser.parse_args()
    if args.out:
        OUT = args.out
    slides = [
        slide_title(),
        slide_domain(),
        slide_pipeline(),
        slide_ds1(),
        slide_ds2_ds3(),
        slide_ds4_ds5(),
        slide_metrics(),
        slide_assistants(),
        slide_tuning(),
        slide_tuning_details(),
        slide_summary(),
        slide_retrieval(),
        slide_demo_next(),
    ]
    slides = [s for s in slides if s]
    total = len(slides)
    numbered = [
        re.sub(r'<p class="pn">\d+ / \{TOTAL\}</p>', f'<p class="pn">{index} / {{TOTAL}}</p>', slide)
        for index, slide in enumerate(slides, start=1)
    ]
    body = "\n".join(s.replace("{TOTAL}", str(total)) for s in numbered)
    agreement = BENCH / "results" / "human_agreement.md"
    if agreement.is_file():
        # В подвал слайда — только первая строка (итог); разбор расхождений живёт в самом файле.
        body = body.replace("HUMAN_AGREEMENT", html.escape(agreement.read_text(encoding="utf-8").strip().splitlines()[0]))
    OUT.write_text(
        '<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>NLP проект №3: QA по правилам стран</title>'
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Unbounded:wght@400..800&family=Inter:wght@400..800&display=swap">'
        f"<style>{CSS}</style></head><body>{body}</body></html>",
        encoding="utf-8",
    )
    print("→", OUT, total, "слайдов")


if __name__ == "__main__":
    main()
