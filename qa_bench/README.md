# qa_bench — бенчмарк QA по базе знаний (проект NLP №3)

Ассистент, отвечающий на вопросы по правилам стран для удалённой работы (визы и ВНЖ, налоги
для ИП и B2B, банки и валюта, разрешения на работу), живёт в самом продукте: домен
`core/domains/relocation/`, раздел «База знаний» (`/qa`), инструмент агента
`search_country_facts`. Здесь — только то, что нужно один раз: собрать корпус, нарезать
фрагменты, собрать индекс, сгенерировать датасеты и прогнать все версии ассистентов по ним.

Эта папка вне ruff, pyright и import-linter (они проверяют `core/`, `api/`, `bot_app/`) и вне
образа (`.dockerignore`). Скрипты берут код продукта из корня репозитория, поэтому бенч меряет
те же пайплайны, что работают на стенде.

## Корпус

`data/raw/<country>/*.pdf` — официальные тексты законов (ru/en) и `data/sources.csv` — манифест
(27 PDF, 4 064 страницы: Казахстан 2 488, Узбекистан 610, Армения 485, ОАЭ 261, Грузия 209,
гайд 11). В базу идут 26 документов на 3 227 страницы — устаревший Налоговый кодекс РК 2017 года
(837 страниц) пропускается (`SKIP` в `build_chunks.py`). Откуда качать и какие сайты что отдают —
`COLLECT_REPORT.md`. PDF не коммитятся, манифест — коммитится.

## Порядок работы

| Шаг | Команда | Результат |
|---|---|---|
| Проверить корпус | `uv run python qa_bench/build_chunks.py --check` | страницы и доля текста у каждого PDF |
| Нарезать фрагменты | `uv run python qa_bench/build_chunks.py` | `core/domains/relocation/data/chunks.jsonl` (статья закона = фрагмент, ~7 300 шт.) |
| Собрать индекс | `OPENROUTER_API_KEY=… uv run python qa_bench/build_index.py` | `embeddings.f16` + `embeddings.json` (`baai/bge-m3`, 1024 измерения) |
| Ручная проверка поиска | `source qa_bench/qa_env.sh && uv run python qa_bench/probe_search.py` | топ-3 BM25 / dense / hybrid+rerank на 10 вопросах |
| Датасеты | `source qa_bench/qa_env.sh && uv run python qa_bench/make_datasets.py --per-stratum 16` | `datasets/ds1…ds5*.jsonl`, `datasets/examples_*.md` |
| Ответы ассистентов | `source qa_bench/qa_env.sh && uv run python qa_bench/bench.py answer --assistants b0,a1,a2,a3,a4,a5 --datasets ds1,ds3,ds4,ds5 --split dev` | `results/answers/<ассистент>__<датасет>__<split>.jsonl` |
| B1 (Gemini, без базы) | `source qa_bench/judge_env.sh && uv run python qa_bench/bench.py answer --assistants b1 --datasets ds1,ds3,ds4,ds5 --split dev` | то же |
| Метрики поиска | `source qa_bench/qa_env.sh && uv run python qa_bench/bench.py retrieval --split dev` | `results/retrieval/*.jsonl` |
| Судья | `source qa_bench/judge_env.sh && uv run python qa_bench/bench.py judge --datasets ds1,ds3,ds4,ds5 --split dev` | `results/judge/*.jsonl` |
| Сводная таблица | `uv run python qa_bench/bench.py report --split test` | `results/summary_test.md` + `.csv` |
| Тюнинг на dev | `bench.py answer … --min-relevance 0 --tag thr0` и `… --top-k 3 --tag k3`, затем судья; `uv run python qa_bench/tuning_report.py` | `results/tuning.md` |
| Согласие судьи с разметкой | `uv run python qa_bench/human_agreement.py sample`, заполнить `label`, `… score` | `results/human_agreement.md` |
| Дека | `uv run python qa_bench/deck/build_deck.py --out …` → `render_deck.py` (инструменты деки «Курса») | HTML → PDF |

Прогоны кэшируются построчно: повторный запуск доканчивает только недостающие строки; строки,
упавшие с `failure`, при повторном запуске перепрогоняются. У GLM на инференс-ВМ 4 слота —
`--concurrency` не выше 3–4 суммарно на все запущенные прогоны. В прогонах бенча кэш результатов
LLM выключен (`_bypass_result_cache`): иначе ассистент с тем же промптом, что уже бежал (A4 отвечает
по тем же фрагментам, что A3), получает ответ из кэша за 0 токенов и секунд.

`qa_env.sh` — GLM через SSH-туннель на стенд (порт 18080) плюс OpenRouter-ключ из
`Kurs/secrets`; `judge_env.sh` — только OpenRouter (судья `openai/gpt-4.1-mini`, `QA_JUDGE_MODEL`
чтобы сменить). Туннель:

```
ssh -i secrets/deploy_actions_ed25519 -o IdentitiesOnly=yes -N -L 18080:127.0.0.1:18080 deploy@176.53.245.185
```

Для проверки раздела до деплоя: `docker compose -f deploy/compose.yaml stop api &&
/bin/bash qa_bench/run_local_api.sh` (API из исходников на :8000), затем `npx vite --port 5174`.

## Датасеты

| Id | Что внутри | Как получаем | Метрики |
|---|---|---|---|
| DS1 `ds1_facts` | вопрос с коротким ответом + id статьи | GLM по фрагменту → повторная проверка модели без эталона → дедуп по косинусу 0.79 | эталон в ответе, судья J1, опорочность J3, цитаты кодом, ложный отказ |
| DS2 `ds2_retrieval` | запрос + id нужного фрагмента (вопрос, ключевые слова, перефраз, другой язык) | из DS1 | Recall@k, MRR@10, nDCG@10 |
| DS3 `ds3_unanswerable` | вопросы без ответа в базе (другая страна, не тема закона, ложная посылка) | GLM → фильтр «поиск + модель: ответа в базе нет» | abstain, галлюцинации (J2) |
| DS4 `ds4_mcq` | тест с вариантами | из DS1 + 4 неверных варианта + «Я не знаю» | accuracy (судья выбирает вариант) |
| DS5 `ds5_compare` | сравнение двух стран | пары статей одной темы из разных стран | судья J1 |

## Версии ассистентов (`core/domains/relocation/qa.py`)

| Id | Подход |
|---|---|
| b0 / b1 | LLM без базы (GLM / Gemini) |
| a1 | BM25 |
| a2 | эмбеддинги (Naive RAG) |
| a3 | гибрид BM25+dense (RRF) + реранк (Advanced RAG) |
| a4 | a3 + оценщик релевантности, переписывание запроса, проверка цитат (CRAG / Self-RAG) |
| a5 | HyDE: гипотетический ответ → a3 |
| агент | граф plan/step/judge с инструментом `search_country_facts` (Agentic RAG, экран «Агент») |

Ключи — только в окружении (`Kurs/secrets/`), в репозиторий и результаты не попадают. Сырые
ответы прогонов (`results/**/*.jsonl`) не коммитируются, итоговые таблицы — коммитируются.
