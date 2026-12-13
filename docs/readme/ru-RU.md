<div align="center">
  <h1>Zed-i18n</h1>
  <p><strong>Переводите редактор Zed на свой язык без лишних усилий.</strong></p>

  [![Zed v1.32.0](https://img.shields.io/badge/Zed-v1.32.0-blue?logo=zedindustries&logoColor=white)](https://github.com/zed-industries/zed/releases/tag/v1.32.0)
  [![Python ≥3.12](https://img.shields.io/badge/Python-≥3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
  [![Source: MIT](https://img.shields.io/badge/Source-MIT-brightgreen)](../../LICENSE-MIT)
  [![Release: GPL-3.0](https://img.shields.io/badge/Release-GPL--3.0-orange)](../../LICENSE)
  <br>
  [![Release build](https://github.com/LI-NA/zed-i18n/actions/workflows/i18n-release.yml/badge.svg)](https://github.com/LI-NA/zed-i18n/actions/workflows/i18n-release.yml)
  [![Latest release](https://img.shields.io/github/v/release/LI-NA/zed-i18n?include_prereleases&label=latest)](https://github.com/LI-NA/zed-i18n/releases/latest)
  [![Downloads](https://img.shields.io/github/downloads/LI-NA/zed-i18n/total)](https://github.com/LI-NA/zed-i18n/releases)

  <p>
    <a href="cs-CZ.md">Čeština</a> ·
    <a href="de-DE.md">Deutsch</a> ·
    <a href="../../README.md">English</a> ·
    <a href="es-ES.md">Español</a> ·
    <a href="fr-FR.md">Français</a> ·
    <a href="id-ID.md">Bahasa Indonesia</a> ·
    <a href="it-IT.md">Italiano</a> ·
    <a href="ja-JP.md">日本語</a> ·
    <a href="ko-KR.md">한국어</a> ·
    <a href="pl-PL.md">Polski</a> ·
    <a href="pt-BR.md">Português</a> ·
    Русский ·
    <a href="tr-TR.md">Türkçe</a> ·
    <a href="zh-CN.md">简体中文</a> ·
    <a href="zh-TW.md">繁體中文</a>
  </p>
</div>

## Введение

Zed-i18n — это инструмент, который извлекает строки пользовательского интерфейса из релизной версии редактора [Zed](https://zed.dev) и применяет переводы для создания многоязычных сборок.

> Zed-i18n — это проект сообщества, не связанный с Zed Industries; он не имеет официального спонсорства или одобрения.

## Поддерживаемые языки

В настоящее время в директории `translations/` представлены переводы для 14 языков. Все текущие переводы выполнены ИИ; вклад носителей языка приветствуется.

cs-CZ · de-DE · es-ES · fr-FR · id-ID · it-IT · ja-JP · ko-KR · pl-PL · pt-BR · ru-RU · tr-TR · zh-CN · zh-TW

## Загрузка

Последние сборки можно скачать из таблицы ниже или в разделе [Releases](https://github.com/LI-NA/zed-i18n/releases).

> [!IMPORTANT]
> Начиная с `v1.15.0-i18n.2` все языки объединены в одну сборку. В объединённой сборке интерфейс при первом запуске отображается на языке системы, а изменить его можно в параметре `Display Language` (`ui_locale` в `settings.json`). Существующие сборки для отдельных языков переходят на объединённую сборку через автообновление, поэтому при необходимости измените язык в параметрах. Кроме того, если вы установили приложение через Scoop, прежние манифесты для отдельных языков (например, `zed-i18n-ko-KR`) продолжают работать, но теперь устанавливают одну и ту же сборку для всех языков.

| Платформа | aarch64 (arm64) | x86_64 (x64) |
| --- | --- | --- |
| Linux | [tar.gz](https://github.com/LI-NA/zed-i18n/releases/latest/download/zed-i18n-linux-aarch64.tar.gz) / [deb](https://github.com/LI-NA/zed-i18n/releases/latest/download/zed-i18n-linux-aarch64.deb) | [tar.gz](https://github.com/LI-NA/zed-i18n/releases/latest/download/zed-i18n-linux-x86_64.tar.gz) / [deb](https://github.com/LI-NA/zed-i18n/releases/latest/download/zed-i18n-linux-x86_64.deb) |
| macOS | [dmg](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-macos-aarch64.dmg) | [dmg](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-macos-x86_64.dmg) |
| Windows | [exe](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-windows-aarch64.exe) / [zip](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-windows-aarch64.zip) | [exe](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-windows-x86_64.exe) / [zip](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-windows-x86_64.zip) |

Подробнее о процессе сборки см. в разделе [Релизные сборки](#релизные-сборки), а для самостоятельной сборки обратитесь к разделу [Ручная сборка](#ручная-сборка).

### Надёжность сборок

- Текущие файлы релиза не подписаны кодом. В Windows или macOS могут появляться предупреждения системы безопасности.
- Все релизы собираются через `.github/workflows/i18n-release.yml`; журналы сборки можно подробно изучить на вкладке [Actions](https://github.com/LI-NA/zed-i18n/actions).
- Исходники Zed зафиксированы по SHA `zed_commit` в `config/project.toml`, что позволяет проверить, на основе какого именно источника выполнена сборка.

Не используйте сборки из непроверенных источников; по возможности собирайте проект самостоятельно — это снизит риски, связанные с безопасностью.

### Открытие в macOS

Для файлов, которым вы доверяете, можно в Finder нажать правой кнопкой и выбрать `Открыть` либо удалить атрибут карантина командой `xattr -dr com.apple.quarantine /path/to/Zed\ i18n.app` в терминале.

## Установка через менеджер пакетов

В macOS и Linux приложение можно установить через Homebrew cask.

```bash
brew trust LI-NA/zed-i18n
brew tap LI-NA/zed-i18n
brew install --cask zed-i18n
```

В Linux сборки, установленные через Homebrew, не могут использовать встроенное автообновление Zed; их обновляют командой `brew upgrade --cask zed-i18n`. Пункты в меню приложений автоматически не создаются, поэтому запускайте приложение командой `zed-i18n`.

В Windows добавьте Scoop bucket, а затем установите приложение.

```powershell
scoop bucket add zed-i18n https://github.com/LI-NA/scoop-zed-i18n
scoop install zed-i18n/zed-i18n
```

Сборки, установленные через Scoop, не могут использовать встроенное автообновление Zed; их обновляют командой `scoop update`.

## Настройка среды разработки

Требуется Python 3.12 или новее и [`uv`](https://docs.astral.sh/uv/).

```powershell
uv sync
```

Все команды запускаются в формате `uv run zed-i18n <command>`.

## Использование

Целевая версия Zed задаётся в `config/project.toml`. Команда `fetch-zed` подготавливает как рабочую копию для применения переводов и сборки, так и чистую копию для извлечения и проверки строк. Если вы собираете Zed из форка, укажите адрес репозитория форка в `zed_repository` и имя ветки или тега форка в `zed_ref`, чтобы получить исходники форка. В этом случае также нужно изменить `zed_commit` на соответствующий коммит форка.

```powershell
uv run zed-i18n fetch-zed
uv run zed-i18n extract --zed-root .cache/zed/<version>-clean-extract
# Только при обновлении версии
uv run zed-i18n generate-version-diff
uv run zed-i18n audit-candidates --zed-root .cache/zed/<version>-clean-extract
uv run zed-i18n prepare-translation --language ko-KR --zed-root .cache/zed/<version>-clean-extract
uv run zed-i18n merge-translation --language ko-KR
uv run zed-i18n validate --language ko-KR
uv run zed-i18n apply --language ko-KR
```

`extract` сканирует Rust-исходники Zed в поисках кандидатов на строки пользовательского интерфейса и записывает результат в `catalog/en-US.json` и `manifest/ui-strings.json`. Результаты переводов хранятся в `translations/<language>.json`.

При обновлении версии `generate-version-diff` записывает изменения ключей относительно предыдущей версии в `key-changes.json` в каталоге `reports/version-diff/`, а `prepare-translation` автоматически читает его и добавляет в пакеты прежние переводы похожих ключей в качестве справочного материала. Пакеты перевода формируются в штатном режиме и без этого отчёта.

Вновь обнаруженные строки появляются в `manifest/ui-strings.json` со статусом `needs_review`. Меняйте на `accepted` и переводите только те строки, которые действительно отображаются в пользовательском интерфейсе.

## Перевод с помощью ИИ

Для выполнения переводов с использованием ИИ следуйте инструкции в `prompts/commands/translation-start.md`. Для сравнения и слияния результатов нескольких моделей используйте `prompts/commands/translation-review.md`.

Если нужно перевести только новые ключи, не затрагивая существующие переводы, обратитесь к файлам с суффиксом `new-keys`.

Чтобы включить в пакеты справочные материалы по переводам VS Code, перед запуском `prepare-translation` склонируйте репозитории ниже. Пакеты перевода формируются в штатном режиме и без них.

```powershell
git clone https://github.com/microsoft/vscode-loc .cache/vscode-loc
git clone https://github.com/microsoft/vscode .cache/vscode-upstream
```

При добавлении нового языка:

1. Напишите руководство по стилю перевода в `prompts/translation/<language>.md`, а курируемый глоссарий — в `prompts/translation/glossary/<lang>.md`.
2. Сгенерируйте пакеты с помощью `prepare-translation`.
3. Объедините результаты, полученные от ИИ, командой `merge-translation`.
4. Проверьте результат с помощью `validate`.

Руководства по конкретным языкам находятся в `prompts/translation/<language>.md`. Если файл отсутствует, по умолчанию используется `prompts/translation/TEMPLATE.md`.

## Ручная сборка

В Windows потребуются [Visual Studio Build Tools](https://visualstudio.microsoft.com/downloads/#build-tools-for-visual-studio-2022), Windows SDK, CMake и [Rust](https://rustup.rs/). Рекомендуется использовать `.cache/zed/target` как общий кэш сборки для разных версий. Пример сборки:

```powershell
$env:CARGO_TARGET_DIR = (Resolve-Path .cache\zed\target).Path
$env:CARGO_INCREMENTAL = "1"
cd .cache\zed\v1.32.0
cargo build --release --package zed --target x86_64-pc-windows-msvc -j 8
```

## Релизные сборки

Релизные сборки запускаются автоматически через GitHub Actions и описаны в `.github/workflows/i18n-release.yml`. Оригинальный Zed берётся из версии, зафиксированной тегом `zed_version` и SHA `zed_commit` в `config/project.toml`.

Рабочий процесс релиза применяет `config/distribution.toml`, чтобы изменить идентификатор zed-i18n, информацию About и автоматическое обновление. В результате проверка обновлений перенаправляется на `zed-i18n`.

> **Примечание:** сборки Zed-i18n изменяют адрес автоматического обновления с официального сервера Zed на файл `manifest.json` в релизах этого репозитория. Если автоматическое обновление нежелательно, отключите его в параметрах.

### Телеметрия

Zed-i18n не изменяет поведение телеметрии. При параметрах по умолчанию анонимные метрики использования и отчёты о сбоях могут отправляться на серверы Zed Industries. Чтобы отключить телеметрию, установите `telemetry.metrics` и `telemetry.diagnostics` в `false` в параметрах Zed.

## Известные ограничения

Большинство строк пользовательского интерфейса — меню, кнопки, всплывающие подсказки, параметры, описания действий — заменяются вспомогательными функциями, которые применяют локализацию. Однако некоторые имена действий, которые формируются динамически во время выполнения в Палитре команд или редакторе сочетаний клавиш, требуют отдельного патча и пока не охвачены.

Если вы знаете способ надёжно применять исправления для этих непереведённых частей между версиями Zed, будем рады вашему вкладу.

В Linux и Windows при самостоятельной настройке сочетаний клавиш для меню приложения (`app_menu::OpenApplicationMenu`) можно использовать постоянные английские названия меню, например `File`, `Edit` и `View`. Благодаря этому сочетания клавиш продолжат работать даже после смены языка интерфейса. Примеры приведены в документе [Настройка сочетаний клавиш для меню приложения (на английском)](../menu-access-keys.md).

## Об использовании ИИ

Большая часть кода в этом проекте написана с помощью ИИ-инструментов, и все переводы также выполнены ИИ. Результаты перевода не были напрямую проверены человеком, поэтому возможны неточности перевода и проблемы с брендингом. Если вы заметили что-то некорректное в коде или переводах — включая этот документ, — или считаете, что какой-то подход можно улучшить, открывайте issue или PR, будем рады.

### Процесс перевода

Все переводы прошли процесс, описанный в разделе [Перевод с помощью ИИ](#перевод-с-помощью-ии).

1. `extract` извлекает из исходников Zed строки-кандидаты пользовательского интерфейса. Результаты сохраняются в `catalog/en-US.json` и `manifest/ui-strings.json`.
2. `audit-candidates` проверяет, какие строки попали под правила извлечения, а какие были пропущены; на основании этого ведётся реальный список целей перевода (`accepted`).
3. `prepare-translation` формирует пакеты для каждого языка, включая руководство по стилю, глоссарий и, по возможности, ссылки на языковые пакеты VS Code.
4. Модель ИИ пишет JSON с результатами перевода по пакетам.
5. `merge-translation` объединяет результаты, а `validate` проверяет отсутствующие и лишние записи, плейсхолдеры и согласованность защищённых токенов.

Первоначальные переводы прошли этот процесс для каждого языка с использованием двух моделей — `Sonnet 4.6` и `GPT-5.5`, — каждая из которых независимо выполнила полный перевод с последующей повторной проверкой. Затем два готовых перевода были повторно проверены и объединены в окончательный результат с помощью `Opus 4.6`.

С тех пор при добавлении и улучшении переводов активно используются новейшие модели; сейчас основными являются `Sonnet 5`, `Opus 5` и `GPT-5.6 Sol`.

Подробнее о процессе перевода с помощью ИИ см. в файлах в каталоге `prompts/commands`.

## Лицензия

Содержимое, производное от исходников Zed (`catalog/`, `translations/`, `manifest/`, артефакты релизов и т. п.), распространяется по лицензии [GPL-3.0](../../LICENSE). Проект распространяет модифицированные сборки Zed. Собственный код `zed-i18n` и материалы, на которые ссылаются в [Visual Studio Code Localization Packs](https://github.com/microsoft/vscode-loc), распространяются по лицензии [MIT](../../LICENSE-MIT).

Zed и логотип Zed являются собственностью Zed Industries; авторские права на содержимое VS Code и языковых пакетов VS Code принадлежат Microsoft Corporation.
