from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from shared.db import DEFAULT_AUTO_APPROVE_POLICY, get_setting, set_setting
from shared.models import Article, TelegramChannel

DEFAULT_CHANNELS = [
    {"username": "tproger", "title": "Типичный программист (Tproger)", "category": "programming", "language": "ru", "trust_weight": 0.85},
    {"username": "habr_com", "title": "Хабр (Habr)", "category": "engineering", "language": "ru", "trust_weight": 0.90},
    {"username": "python2day", "title": "Python Today", "category": "python", "language": "ru", "trust_weight": 0.85},
    {"username": "ai_newz", "title": "AI News", "category": "ai-ml", "language": "ru", "trust_weight": 0.82},
    {"username": "exploitex", "title": "Exploit (Security & Tech)", "category": "security", "language": "ru", "trust_weight": 0.78},
    {"username": "codecamp", "title": "CodeCamp IT", "category": "programming", "language": "ru", "trust_weight": 0.80},
    {"username": "proghub", "title": "ProgHub", "category": "programming", "language": "ru", "trust_weight": 0.80},
]


def seed_initial_data(session: Session) -> None:
    if get_setting(session, "auto_approve_policy") is None:
        set_setting(session, "auto_approve_policy", DEFAULT_AUTO_APPROVE_POLICY)

    existing_channels = session.scalar(select(func.count(TelegramChannel.id))) or 0
    if existing_channels == 0:
        for ch in DEFAULT_CHANNELS:
            session.add(TelegramChannel(**ch))
        session.flush()

    existing_articles = session.scalar(select(func.count(Article.id))) or 0
    if existing_articles == 0:
        now = datetime.now(timezone.utc)
        showcase = [
            Article(
                slug="python-312-fstring-nested-quotes-verified",
                title="Python 3.12+ официально снял ограничения на вложенные кавычки и бэкслеши внутри f-строк (PEP 701)",
                summary="Агент верификации написал и запустил тестовый скрипт в изолированной песочнице Python 3.12: вложенные f-строки с одинаковыми кавычками, многострочными выражениями и комментариями выполняются без синтаксических ошибок.",
                body_markdown=(
                    "### Суть новости\n"
                    "В релизах Python 3.12+ реализован **PEP 701**, который полностью переписал парсер f-строк на основе PEG-грамматики. "
                    "Теперь внутри выражений `{...}` можно использовать те же самые кавычки, что и вокруг всей f-строки, "
                    "вставлять `\\n` (бэкслеши) и писать многострочные выражения с комментариями.\n\n"
                    "### Автоматическая проверка кодом\n"
                    "Поскольку новость содержит проверяемое техническое утверждение о поведении интерпретатора Python, "
                    "агент сгенерировал скрипт и выполнил его в изолированном контейнере `code-sandbox`. "
                    "Вывод совпал с заявлением статьи — новость автоматически верифицирована."
                ),
                topic="python",
                tags=["python", "pep-701", "f-strings", "code-verified"],
                language="ru",
                source_channel="python2day",
                source_urls=["https://t.me/python2day", "https://peps.python.org/pep-0701/"],
                verdict="VERIFIED",
                status="PUBLISHED",
                auto_approved=True,
                auto_approve_reasons=["freshness_ok", "factuality_ok", "not_a_rumor", "code_executed_and_verified"],
                is_code_verifiable=True,
                claim_to_verify="В Python 3.12+ внутри f-строк работают одинаковые вложенные кавычки, бэкслеши и многострочные выражения.",
                generated_code=(
                    'items = ["Python", "ClickHouse", "DeepSeek"]\n'
                    'nested = f"Stack: {\' | \'.join(items)}"\n'
                    'multiline = f"Count: {\n'
                    '    len(items)  # inline comment inside f-string\n'
                    '}"\n'
                    'with_newline = f"Lines: {chr(10).join(items)}"\n'
                    'assert nested == "Stack: Python | ClickHouse | DeepSeek"\n'
                    'assert multiline == "Count: 3"\n'
                    'print("NESTED:", nested)\n'
                    'print("MULTILINE:", multiline)\n'
                    'print("PEP 701 CHECK PASSED")\n'
                ),
                code_language="python",
                code_exit_code=0,
                code_stdout="NESTED: Stack: Python | ClickHouse | DeepSeek\nMULTILINE: Count: 3\nPEP 701 CHECK PASSED\n",
                code_stderr="",
                code_exec_ms=34,
                verdict_explanation="Скрипт успешно выполнился (exit code 0), все assert-проверки PEP 701 прошли. Заявленная функциональность подтверждена.",
                fact_check_summary="Подтверждено официальной спецификацией PEP 701 и практическим исполнением в Python 3.12.",
                fact_check_sources=[
                    {"title": "PEP 701 – Syntactic formalization of f-strings", "url": "https://peps.python.org/pep-0701/"}
                ],
                factuality_score=0.96,
                is_rumor=False,
                freshness_hours=1.5,
                is_synthetic=True,
                source_published_at=now - timedelta(hours=1, minutes=30),
                published_at=now - timedelta(hours=1),
            ),
            Article(
                slug="python-round-always-up-myth-refuted",
                title="Опровержение мифа из IT-каналов: функция round() в Python 3 НЕ округляет половинные значения (.5) вверх",
                summary="В ряде обучающих постов утверждалось, что round(2.5) в Python всегда даёт 3. Автоматический тест в песочнице опроверг это: Python 3 использует банковское округление к ближайшему чётному (round(2.5) == 2).",
                body_markdown=(
                    "### Суть проверяемого утверждения\n"
                    "В популярной шпаргалке по Python утверждалось, что стандартная функция `round(x)` реализует школьное округление вверх при `.5` (`round(2.5) -> 3`, `round(4.5) -> 5`).\n\n"
                    "### Почему статья помечена как REFUTED (Опровергнута)\n"
                    "Агент написал проверочный код для граничных значений `0.5, 1.5, 2.5, 3.5, 4.5`. "
                    "Код выполнился без ошибок, но фактический результат `round(2.5) == 2` и `round(4.5) == 4` прямо противоречит утверждению из исходного поста. "
                    "В Python 3 действует стандарт IEEE 754 **round half to even** (банковское округление)."
                ),
                topic="python",
                tags=["python", "ieee-754", "myth-busting", "refuted"],
                language="ru",
                source_channel="tproger",
                source_urls=["https://t.me/tproger", "https://docs.python.org/3/library/functions.html#round"],
                verdict="REFUTED",
                status="PUBLISHED",
                auto_approved=True,
                auto_approve_reasons=["freshness_ok", "factuality_ok", "code_executed_and_refuted"],
                is_code_verifiable=True,
                claim_to_verify="round(2.5) == 3 и round(4.5) == 5 в Python 3 (школьное округление половинок вверх).",
                generated_code=(
                    "samples = [0.5, 1.5, 2.5, 3.5, 4.5]\n"
                    "results = {x: round(x) for x in samples}\n"
                    "print('Actual Python 3 round():', results)\n"
                    "claim_holds = (round(2.5) == 3 and round(4.5) == 5)\n"
                    "print('Claim holds (always round .5 up):', claim_holds)\n"
                ),
                code_language="python",
                code_exit_code=0,
                code_stdout="Actual Python 3 round(): {0.5: 0, 1.5: 2, 2.5: 2, 3.5: 4, 4.5: 4}\nClaim holds (always round .5 up): False\n",
                code_stderr="",
                code_exec_ms=28,
                verdict_explanation="Код успешно выполнился (exit code 0), однако вывод показал round(2.5)=2 и round(4.5)=4 (claim_holds=False). Утверждение опровергнуто экспериментально.",
                fact_check_summary="Документация Python 3 и запуск кода подтверждают использование банковского округления (round-half-to-even), а не округления вверх.",
                fact_check_sources=[
                    {"title": "Python Built-in Functions: round()", "url": "https://docs.python.org/3/library/functions.html#round"}
                ],
                factuality_score=0.92,
                is_rumor=False,
                freshness_hours=2.0,
                is_synthetic=True,
                source_published_at=now - timedelta(hours=2),
                published_at=now - timedelta(hours=1, minutes=45),
            ),
            Article(
                slug="open-source-ai-infrastructure-trends-news-only",
                title="Индустрия LLM-агентов переходит к гибридной наблюдаемости: OLTP + OLAP + песочницы",
                summary="Краткая сводка отраслевого тренда: продакшен-пайплайны на базе LLM-агентов всё чаще объединяют очереди сообщений, потоковую аналитику и изолированные контейнеры для верификации выводов моделей.",
                body_markdown=(
                    "### Ключевые тезисы\n"
                    "- Команды разработки всё реже доверяют «сырому» выводу языковых моделей без верификации внешними источниками или исполнением кода.\n"
                    "- Для контроля стоимости токенов и латентности используются связки очередей (Redis Streams / Kafka), сборщиков логов (Vector) и колоночных БД (ClickHouse).\n"
                    "- Изоляция исполнения кода без доступа к сети (`internal` Docker-сеть, `cap_drop: ALL`, `read_only`) становится базовым стандартом безопасности.\n\n"
                    "### Статус проверки\n"
                    "Новость носит аналитический и обзорный характер и не содержит конкретного алгоритмического тезиса для проверки кодом — опубликована в переработанном виде как `NEWS_ONLY`."
                ),
                topic="ai-ml",
                tags=["llm-agents", "observability", "clickhouse", "architecture"],
                language="ru",
                source_channel="habr_com",
                source_urls=["https://t.me/habr_com"],
                verdict="NEWS_ONLY",
                status="PUBLISHED",
                auto_approved=True,
                auto_approve_reasons=["freshness_ok", "factuality_ok", "not_a_rumor", "news_only_auto_publish"],
                is_code_verifiable=False,
                claim_to_verify=None,
                verdict_explanation="Обзорная индустриальная новость — написание и запуск проверочного кода не требуются.",
                fact_check_summary="Согласуется с открытыми публикациями по архитектуре наблюдаемости LLM-приложений.",
                fact_check_sources=[],
                factuality_score=0.88,
                is_rumor=False,
                freshness_hours=0.8,
                is_synthetic=True,
                source_published_at=now - timedelta(minutes=50),
                published_at=now - timedelta(minutes=30),
            ),
        ]
        session.add_all(showcase)
        session.flush()
