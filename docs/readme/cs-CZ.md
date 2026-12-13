<div align="center">
  <h1>Zed-i18n</h1>
  <p><strong>Snadno přeložte editor Zed do svého jazyka.</strong></p>

  [![Zed v1.32.0](https://img.shields.io/badge/Zed-v1.32.0-blue?logo=zedindustries&logoColor=white)](https://github.com/zed-industries/zed/releases/tag/v1.32.0)
  [![Python ≥3.12](https://img.shields.io/badge/Python-≥3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
  [![Source: MIT](https://img.shields.io/badge/Source-MIT-brightgreen)](../../LICENSE-MIT)
  [![Release: GPL-3.0](https://img.shields.io/badge/Release-GPL--3.0-orange)](../../LICENSE)
  <br>
  [![Release build](https://github.com/LI-NA/zed-i18n/actions/workflows/i18n-release.yml/badge.svg)](https://github.com/LI-NA/zed-i18n/actions/workflows/i18n-release.yml)
  [![Latest release](https://img.shields.io/github/v/release/LI-NA/zed-i18n?include_prereleases&label=latest)](https://github.com/LI-NA/zed-i18n/releases/latest)
  [![Downloads](https://img.shields.io/github/downloads/LI-NA/zed-i18n/total)](https://github.com/LI-NA/zed-i18n/releases)

  <p>
    Čeština ·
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
    <a href="ru-RU.md">Русский</a> ·
    <a href="tr-TR.md">Türkçe</a> ·
    <a href="zh-CN.md">简体中文</a> ·
    <a href="zh-TW.md">繁體中文</a>
  </p>
</div>

## Úvod

Zed-i18n je sada nástrojů, která extrahuje UI řetězce z vydaných verzí editoru [Zed](https://zed.dev) a aplikuje překlady, aby bylo možné vytvářet vícejazyčné buildy.

> Zed-i18n je komunitní projekt, který není nijak spjatý se společností Zed Industries; není oficiálně sponzorován ani schválen.

## Podporované jazyky

V adresáři `translations/` jsou aktuálně zahrnuty překlady pro 14 jazyků. Všechny stávající překlady byly vytvořeny pomocí AI; příspěvky od rodilých mluvčích jsou vítány.

cs-CZ · de-DE · es-ES · fr-FR · id-ID · it-IT · ja-JP · ko-KR · pl-PL · pt-BR · ru-RU · tr-TR · zh-CN · zh-TW

## Stažení

Nejnovější buildy si můžete stáhnout z tabulky níže nebo ze sekce [Releases](https://github.com/LI-NA/zed-i18n/releases).

> [!IMPORTANT]
> Počínaje verzí `v1.15.0-i18n.2` jsou všechny jazyky sloučeny do jednoho buildu. Ve sloučeném buildu se uživatelské rozhraní při prvním spuštění zobrazí v jazyce systému a můžete jej změnit nastavením `Display Language` (`ui_locale` v `settings.json`). Stávající buildy pro jednotlivé jazyky přejdou na sloučený build prostřednictvím automatické aktualizace, takže si v případě potřeby změňte jazyk v nastavení. Pokud jste navíc instalovali přes Scoop, dřívější manifesty pro jednotlivé jazyky (například `zed-i18n-cs-CZ`) nadále fungují, ale nyní instalují stejný build pro všechny jazyky.

| Platforma | aarch64 (arm64) | x86_64 (x64) |
| --- | --- | --- |
| Linux | [tar.gz](https://github.com/LI-NA/zed-i18n/releases/latest/download/zed-i18n-linux-aarch64.tar.gz) / [deb](https://github.com/LI-NA/zed-i18n/releases/latest/download/zed-i18n-linux-aarch64.deb) | [tar.gz](https://github.com/LI-NA/zed-i18n/releases/latest/download/zed-i18n-linux-x86_64.tar.gz) / [deb](https://github.com/LI-NA/zed-i18n/releases/latest/download/zed-i18n-linux-x86_64.deb) |
| macOS | [dmg](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-macos-aarch64.dmg) | [dmg](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-macos-x86_64.dmg) |
| Windows | [exe](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-windows-aarch64.exe) / [zip](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-windows-aarch64.zip) | [exe](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-windows-x86_64.exe) / [zip](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-windows-x86_64.zip) |

Podrobnosti o procesu vytváření nejnovějších buildů najdete v sekci [Release buildy](#release-buildy); pokud chcete sestavit projekt sami, podívejte se na [Ruční sestavení](#ruční-sestavení).

### Důvěryhodnost buildů

- Distribuované binární soubory nejsou podepsané kódem; na Windows i macOS se mohou objevit bezpečnostní varování.
- Všechny release buildy jsou vytvářeny přes `.github/workflows/i18n-release.yml`; podrobné logy jsou k nahlédnutí v záložce [Actions](https://github.com/LI-NA/zed-i18n/actions).
- Zdrojový kód Zed je připnutý SHA `zed_commit` v souboru `config/project.toml`, takže je možné ověřit, z jakého přesného zdroje byl build vytvořen.

Nepoužívejte buildy z nedůvěryhodných zdrojů; tam, kde je to možné, si projekt sestavte sami, abyste minimalizovali bezpečnostní rizika.

### Otevření na macOS

U souborů, kterým důvěřujete, klikněte ve Finderu pravým tlačítkem a zvolte `Otevřít`, případně v Terminálu odstraňte karanténní atribut příkazem `xattr -dr com.apple.quarantine /path/to/Zed\ i18n.app`.

## Instalace přes správce balíčků

Na macOS a Linuxu lze aplikaci nainstalovat přes Homebrew cask.

```bash
brew trust LI-NA/zed-i18n
brew tap LI-NA/zed-i18n
brew install --cask zed-i18n
```

Instalace přes Homebrew v Linuxu nemohou využívat vestavěné automatické aktualizace Zed; aktualizujte je příkazem `brew upgrade --cask zed-i18n`. Položky v nabídce aplikací se nevytvářejí automaticky, proto aplikaci spouštějte příkazem `zed-i18n`.

Na Windows přidejte Scoop bucket a poté aplikaci nainstalujte.

```powershell
scoop bucket add zed-i18n https://github.com/LI-NA/scoop-zed-i18n
scoop install zed-i18n/zed-i18n
```

Instalace přes Scoop nemohou využívat vestavěné automatické aktualizace Zed; aktualizujte je příkazem `scoop update`.

## Nastavení vývojového prostředí

Vyžaduje Python 3.12 nebo novější a [`uv`](https://docs.astral.sh/uv/).

```powershell
uv sync
```

Všechny příkazy se spouštějí jako `uv run zed-i18n <command>`.

## Použití

Cílová verze Zed je nastavena v `config/project.toml`. Příkaz `fetch-zed` připraví checkout pro aplikování překladů a sestavení i čistý checkout používaný pro extrakci a kontrolu řetězců. Pokud sestavujete z forku Zed, změňte `zed_repository` na adresu repozitáře forku a v `zed_ref` uveďte název větve nebo tagu forku, čímž se načte zdrojový kód forku. V takovém případě je nutné změnit i `zed_commit` na příslušný commit forku.

```powershell
uv run zed-i18n fetch-zed
uv run zed-i18n extract --zed-root .cache/zed/<version>-clean-extract
# Pouze při aktualizaci verze
uv run zed-i18n generate-version-diff
uv run zed-i18n audit-candidates --zed-root .cache/zed/<version>-clean-extract
uv run zed-i18n prepare-translation --language ko-KR --zed-root .cache/zed/<version>-clean-extract
uv run zed-i18n merge-translation --language ko-KR
uv run zed-i18n validate --language ko-KR
uv run zed-i18n apply --language ko-KR
```

Příkaz `extract` prohledá zdrojové kódy Zed (Rust) a vyhledá kandidáty na UI řetězce, které zapíše do `catalog/en-US.json` a `manifest/ui-strings.json`. Výsledky překladů se ukládají do `translations/<language>.json`.

Při aktualizaci verze vytvoří `generate-version-diff` přehled změn klíčů oproti předchozí verzi v souboru `key-changes.json` ve složce `reports/version-diff/` a `prepare-translation` jej automaticky načte a zahrne dřívější překlady podobných klíčů do dávek jako referenci. Dávky se vytvoří normálně i bez tohoto přehledu.

Nově nalezené řetězce jsou zapsány do `manifest/ui-strings.json` se stavem `needs_review`. Pouze řetězce, které se skutečně zobrazují v UI, by měly být přepnuty na `accepted` a poté přeloženy.

## Překlad pomocí AI

Při překladech řízených AI postupujte podle `prompts/commands/translation-start.md`. Chcete-li porovnat a sloučit výsledky z více modelů, použijte `prompts/commands/translation-review.md`.

Pokud chcete přeložit pouze nově přidané klíče a stávající překlady ponechat beze změny, přečtěte si soubory s příponou `new-keys`.

Chcete-li do překladových dávek zahrnout reference z překladů VS Code, naklonujte níže uvedená úložiště před spuštěním `prepare-translation`. Dávky se vytvoří normálně i bez nich.

```powershell
git clone https://github.com/microsoft/vscode-loc .cache/vscode-loc
git clone https://github.com/microsoft/vscode .cache/vscode-upstream
```

Při přidávání nového jazyka:

1. Napište překladový styl do `prompts/translation/<language>.md` a kurátorský glosář do `prompts/translation/glossary/<lang>.md`.
2. Vygenerujte dávky příkazem `prepare-translation`.
3. Výsledky JSON vytvořené AI slučte pomocí `merge-translation`.
4. Výsledek ověřte příkazem `validate`.

Pokyny pro jednotlivé jazyky jsou v `prompts/translation/<language>.md`. Pokud soubor neexistuje, použije se jako výchozí šablona `prompts/translation/TEMPLATE.md`.

## Ruční sestavení

Ve Windows jsou potřeba [Visual Studio Build Tools](https://visualstudio.microsoft.com/downloads/#build-tools-for-visual-studio-2022), Windows SDK, CMake a [Rust](https://rustup.rs/). Doporučuje se sdílet cache sestavení napříč verzemi prostřednictvím `.cache/zed/target`. Ukázkové sestavení vypadá takto:

```powershell
$env:CARGO_TARGET_DIR = (Resolve-Path .cache\zed\target).Path
$env:CARGO_INCREMENTAL = "1"
cd .cache\zed\v1.32.0
cargo build --release --package zed --target x86_64-pc-windows-msvc -j 8
```

## Release buildy

Release buildy se vytvářejí automaticky přes GitHub Actions podle definice v `.github/workflows/i18n-release.yml`. Zdrojový kód Zed je připnutý na tag `zed_version` a SHA `zed_commit` v `config/project.toml`.

Workflow pro vydání aplikuje `config/distribution.toml`, aby upravil identifikátor zed-i18n, informace v dialogu About a automatické aktualizace. Tím se kontroly aktualizací přesměrují na `zed-i18n`.

> **Poznámka:** Buildy Zed-i18n přesměrovávají cestu automatických aktualizací z oficiálního serveru Zed na soubor `manifest.json` z releasů tohoto repozitáře. Pokud automatické aktualizace nechcete, můžete je v nastavení vypnout.

### Telemetrie

Zed-i18n nemění chování telemetrie. Ve výchozím nastavení se mohou na servery společnosti Zed Industries odesílat anonymní metriky využití a zprávy o pádech aplikace. Telemetrii vypnete tak, že v nastavení Zed přepnete `telemetry.metrics` a `telemetry.diagnostics` na `false`.

## Známá omezení

Většina UI řetězců — nabídky, tlačítka, tooltipy, nastavení, popisky akcí — je nahrazena pomocnými funkcemi, které aplikují lokalizaci. Některé názvy akcí generované dynamicky za běhu v Paletě příkazů nebo Editoru mapy kláves však vyžadují samostatný patch, a proto zatím nejsou pokryty.

U těchto nepřeložených částí uvítáme příspěvky se způsobem, jak je spolehlivě patchovat napříč různými verzemi Zed.

V Linuxu a ve Windows můžete při vlastním nastavení klávesových zkratek pro nabídky aplikace (`app_menu::OpenApplicationMenu`) použít stálé anglické názvy nabídek, například `File`, `Edit` a `View`. Zkratky tak budou fungovat i po změně jazyka uživatelského rozhraní. Příklady nastavení najdete v dokumentu [Nastavení klávesových zkratek nabídek aplikace (anglicky)](../menu-access-keys.md).

## Poznámka k použití AI

Většina kódu v tomto projektu byla napsána s pomocí AI nástrojů a každý překlad byl vytvořen AI. Vzhledem k tomu, že výsledky překladů nebyly přímo zkontrolovány člověkem, mohou se vyskytnout chybné překlady i problémy s brandingem. Pokud narazíte na problémy s překladem — včetně tohoto dokumentu — nebo víte o lepším překladu, otevřete prosím issue nebo PR.

### Postup překladu

Všechny překlady prošly procesem popsaným v sekci [Překlad pomocí AI](#překlad-pomocí-ai).

1. `extract` načte ze zdrojů Zed kandidáty na UI řetězce. Výsledky se ukládají do `catalog/en-US.json` a `manifest/ui-strings.json`.
2. `audit-candidates` kontroluje, které řetězce extrakční pravidla zachytila a které vynechala, a slouží ke správě skutečného seznamu cílů překladu (`accepted`).
3. `prepare-translation` generuje dávky pro jednotlivé jazyky, k nimž přibalí styl, glosář a tam, kde je k dispozici, i reference z jazykových balíčků VS Code.
4. AI model po jednotlivých dávkách zapisuje JSON s výsledky překladu.
5. `merge-translation` výsledky sloučí a `validate` zkontroluje chybějící či nadbytečné položky, placeholdery a konzistenci chráněných tokenů.

Počáteční překlady prošly tímto procesem pro každý jazyk se dvěma modely — `Sonnet 4.6` a `GPT-5.5` — z nichž každý zpracoval kompletní samostatný překlad, který byl následně znovu zkontrolován. Oba hotové překlady pak prošly další revizí a sloučením do finálního výstupu pomocí modelu `Opus 4.6`.

Od té doby se při přidávání a vylepšování překladů aktivně využívají nejnovější modely; v současnosti jsou hlavními `Sonnet 5`, `Opus 5` a `GPT-5.6 Sol`.

Další informace o procesu AI překladu najdete v souborech ve složce `prompts/commands`.

## Licence

Obsah odvozený ze zdrojů Zed (`catalog/`, `translations/`, `manifest/`, artefakty vydání atd.) je licencován pod [GPL-3.0](../../LICENSE). Tento projekt distribuuje upravené buildy editoru Zed. Zdrojový kód `zed-i18n` a materiál odkazovaný z [Visual Studio Code Localization Packs](https://github.com/microsoft/vscode-loc) jsou licencovány pod [MIT](../../LICENSE-MIT).

Zed a logo Zed jsou majetkem společnosti Zed Industries; VS Code a obsah jazykových balíčků VS Code jsou chráněny autorskými právy společnosti Microsoft Corporation.
