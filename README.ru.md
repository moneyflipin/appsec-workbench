![AppSec Workbench — два инструмента для проверки кода на C](docs/overview.svg)

[![Тесты](https://github.com/moneyflipin/appsec-workbench/actions/workflows/tests.yml/badge.svg)](https://github.com/moneyflipin/appsec-workbench/actions/workflows/tests.yml)
[![Лицензия MIT](https://img.shields.io/badge/license-MIT-65f2cd?style=flat-square)](LICENSE)
  [English](README.md) · **Русский**

**Какие предупреждения появились после правки кода? Как изменился результат теста с другим набором входных данных?** Два инструмента для C помогают ответить на эти вопросы. Каждый работает отдельно, отчёты остаются на компьютере.

| Задача | Инструмент | Результат |
| --- | --- | --- |
| Сравнить две версии кода | [SAST Sentinel](sast/) · Python | SARIF и HTML-отчёт с поиском и фильтрами |
| Сравнить наборы данных на одной сборке | [DAST Workbench](dast/) · Go | Терминальный интерфейс, сводка и журналы запусков |

## Первый отчёт за минуту

Нужны только Git и Python 3.11+. Для примера уже подготовлены демонстрационные данные.

```sh
git clone https://github.com/moneyflipin/appsec-workbench.git
cd appsec-workbench/sast
python3 -m sast_project report examples/saved --html preview.html
```

Открой **preview.html** в браузере. Выбери **suppressed**, чтобы увидеть исключённое предупреждение из каталога vendor. Нажми **Reset filters** и введи `parser.c` в поиске.

> [!NOTE]
> В примере специально показан статус **Gate failed**. В сохранённом отчёте одна ошибка при допустимом количестве ноль. Сам экспорт завершается успешно.

## История проверок на компьютере

[Локальный API](backend/) сохраняет сводки SAST и DAST в SQLite. Можно выбрать проект, тип проверки и результат. В терминале из корня репозитория запусти сервер.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Открой [Swagger UI](http://127.0.0.1:8000/docs) или [загрузи два демонстрационных отчёта](backend/README.md#try-both-formats). Сервер рассчитан на одного пользователя и работает без авторизации. Не открывай порт для внешних подключений.

## Что попробовать дальше

- [Сравнить две версии на C](sast/README.md#compare-two-revisions) или посмотреть [исходные данные отчёта](sast/examples/saved/).
- [Открыть панель DAST](dast/README.md#open-the-dashboard). Клавиши **1–4** выбирают режим, **O** меняет путь к конфигурации, **L** показывает журнал, **Q** закрывает панель в режиме ожидания.
- [Посмотреть команды проверок](.github/workflows/tests.yml), которые выполняются при обновлении кода.

Перед запуском проверь конфигурацию и сценарии сборки. Команды выполняются с твоими правами. Тестируй только свои проекты или те, на проверку которых есть разрешение.

[Участие в разработке](CONTRIBUTING.md) · [Безопасность](SECURITY.md) · [Лицензия MIT](LICENSE)
