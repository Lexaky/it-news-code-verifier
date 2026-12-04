# CodeFact News — Агрегатор IT-новостей с автоматической верификацией фактов через исполнение кода

End-to-end система сбора, обработки, фактчекинга и анализа больших данных: объединяет реальный агрегатор IT-новостей из Telegram-каналов с мультиагентной верификацией кодом на базе **DeepSeek API** и полноценный production-like **Big Data пайплайн** (Redis Streams, Vector, ClickHouse, PostgreSQL, VictoriaMetrics, Grafana).

## Архитектура системы

```mermaid
flowchart LR
    TG["Telegram-каналы<br/>(t.me/s/*)"] --> Worker
    Gen["Data Generator<br/>(normal / peak / anomaly)"] --> Redis

    subgraph Agents["LLM & Sandbox Pipeline (worker)"]
        Worker["TG Scraper + Dedup"] --> Web["Web Fact-Check<br/>(GNews / HN / Habr / Wiki)"]
        Web --> DS["DeepSeek Agents<br/>(Synthesize → CodeGen → Judge)"]
        DS <--> Sandbox["code-sandbox<br/>(Python 3.12, internal net, no internet)"]
    end

    DS --> PG[("PostgreSQL 16<br/>(OLTP: статьи, каналы, админка)")]
    DS --> Redis["Redis Streams<br/>(Consumer Groups, XACK, DLQ)"]

    Redis --> Collector["Stream Collector<br/>(Batch + Retry)"]
    Collector --> Vector["Vector<br/>(VRL обогащение + буфер)"]
    Vector --> CH[("ClickHouse<br/>(OLAP: pipeline & reader events)")]

    Backend["FastAPI + React SPA<br/>(:8088)"] <--> PG
    Backend <--> CH
    Backend <--> Redis
    Backend <--> Sandbox

    VM["VictoriaMetrics"] -->|scrape /metrics| Backend
    VM -->|scrape /metrics| Worker
    VM -->|scrape /metrics| Gen
    VM -->|scrape /metrics| Vector

    Grafana["Grafana (:3001)"] --> CH
    Grafana --> VM
    Grafana --> PG
```

## Соответствие требованиям курса «Технологии сбора и анализа больших данных»

| Слой | Реализация в проекте |
|---|---|
| **1. Генератор данных** | Гибридный поток: реальный парсер публичных Telegram-каналов (`t.me/s/*`) + сервис `data-generator` с суточными паттернами (синусоида), распределением Zipf по каналам и темам, логнормальными задержками, корреляциями (`тема → проверяемость кодом → латентность → CTR`) и управляемыми из админки сценариями (`normal`, `peak`, `anomaly`). Синтетика помечается `is_synthetic=1` и **не тратит баланс DeepSeek**. |
| **2. Сборщик данных** | **Redis Streams** (Consumer Groups, `XACK`, `XAUTOCLAIM` retry, `stream:dlq` Dead-Letter Queue) + **Vector** (HTTP-инжест, валидация, VRL-обогащение бакетами латентности, буферизация и retry-доставка в ClickHouse) + **VictoriaMetrics** (метрики `/metrics` всех сервисов). |
| **3. Хранилище данных** | **PostgreSQL 16** (OLTP: статьи, Telegram-каналы, запуски верификации, настройки, аудит админки) + **ClickHouse** (OLAP: `pipeline_events`, `reader_events`, `service_logs`, MergeTree + TTL, низкопамятный профиль). |
| **4. Анализ данных** | **Grafana** с автопровижинингом источников данных и 2 дашбордов (с фильтром `All / Real Telegram Only / Synthetic Load Only`): временные ряды, Top-N каналов и тем, распределения и гистограммы, воронка конверсии, когортный анализ читателей, Z-score детектор аномалий. |
| **Контейнеризация** | Полный стек из 10 сервисов в `docker-compose.yml` с healthcheck, лимитами RAM (`mem_limit`) и изолированной внутренней сетью `sandbox_net` (`internal: true`). |

## Как работает верификация новостей кодом

1. **Сбор и дедупликация**: воркер парсит активные Telegram-каналы из админки, отсеивает рекламу/дубли по SHA-256 и группирует пересекающиеся новости между разными каналами (Jaccard similarity).
2. **Фактчекинг в сети + сжатие (DeepSeek)**: агент запрашивает свежие источники (Google News RSS, Hacker News Algolia, Habr Search, Wikipedia), объединяет факты, отсеивает слухи, оценивает `factuality_score` и определяет, проверяется ли тезис кодом.
3. **Генерация и исполнение кода (`code-sandbox`)**: если тезис проверяемый, агент генерирует Python-скрипт и выполняет его в изолированном контейнере (`network: internal`, `read_only: true`, `cap_drop: ALL`, non-root, `RLIMIT_CPU/AS/FSIZE`, таймаут 8с). При синтаксической ошибке выполняется один цикл авто-исправления.
4. **Вердикт и авто-апрув**:
   - `VERIFIED` — код выполнился и подтвердил утверждение статьи → публикация с кодом и логом вывода.
   - `REFUTED` — код выполнился, но опроверг утверждение статьи → публикация как опровержение с доказательством.
   - `NEWS_ONLY` — статья не требует кода → публикация в ёмко переработанном виде.
   - Движок **Auto-Approve** автоматически публикует статью, если соблюдены критерии из админки (свежесть, минимальная фактологичность, не слух, успешное исполнение кода); иначе отправляет в `PENDING_REVIEW`.

## Быстрый старт (Docker Compose)

```bash
cp .env.example .env
# Заполните пароли и (при желании) DEEPSEEK_API_KEY в .env
# API-ключ DeepSeek также можно ввести прямо в Админ-панели после запуска
docker compose up -d --build
```

- **Веб-портал и Админ-панель**: `http://<host>:8088`
- **Grafana дашборды**: `http://<host>:3001`
