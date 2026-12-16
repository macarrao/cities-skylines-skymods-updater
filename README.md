# Atualizador de Mods - Cities: Skylines (Skymods / ModsBase)

Script em Python para verificar, baixar e atualizar automaticamente os mods locais de **Cities: Skylines** a partir do Skymods e ModsBase, criando backup automatico antes de substituir qualquer pasta.

## Funcionalidades

- **Deteccao automatica:** Le as pastas no formato `<ID> <Nome do Mod>` na pasta `Addons/Mods` do jogo.
- **Checagem paralela:** Consulta multiplos mods simultaneamente em abas paralelas.
- **Download direto via ModsBase:** Baixa o `.zip` diretamente pela URL final, evitando pop-ups e anuncios.
- **Backup automatico:** Salva uma copia da versao anterior em `backup_mods_AAAAMMDD_HHMMSS/` antes de atualizar.
- **Fila de retentativa:** Caso algum mod falhe por instabilidade, a proxima execucao foca apenas nos pendentes.

## Instalacao

```bash
git clone [https://github.com/SEU-USUARIO/SEU-REPOSITORIO.git](https://github.com/SEU-USUARIO/SEU-REPOSITORIO.git)
cd SEU-REPOSITORIO

pip install -r requirements.txt
playwright install chromium

Como usar
Confira se o caminho PASTA_MODS no topo de atualizador_mods.py corresponde a sua pasta de mods.
Execute:

python atualizador_mods.py


Nota sobre o Cloudflare: Na primeira execucao, se o Skymods exibir uma verificacao manual do Cloudflare, altere MINIMIZAR_NAVEGADOR = False no topo do script, resolva a verificacao uma unica vez e volte para True.


# Cities: Skylines Mod Updater (Skymods / ModsBase)

A Python automation script to check, download, and update local **Cities: Skylines** mods from Skymods and ModsBase, automatically creating backups before replacing any mod folder.

## Features

- **Automatic Mod Detection:** Scans folders formatted as `<ID> <Mod Name>` inside the game's `Addons/Mods` directory.
- **Parallel Checking:** Checks multiple mods simultaneously using parallel browser tabs.
- **Direct ModsBase Download:** Submits the download form and fetches the `.zip` file directly from the final server URL, bypassing pop-ups and ad overlays.
- **Automatic Backups:** Saves a full copy of the previous mod version in `backup_mods_YYYYMMDD_HHMMSS/` before updating.
- **Retry Queue:** If a mod fails due to network instability, subsequent runs automatically focus on pending mods (`pendentes_mods.json`).

## Prerequisites

- Python 3.10 or higher
- Chromium (installed automatically via Playwright)

## Installation

```bash
git clone [https://github.com/macarrao/cities-skylines-skymods-updater.git](https://github.com/macarrao/cities-skylines-skymods-updater.git)
cd YOUR-REPOSITORY

pip install -r requirements.txt
playwright install chromium

Usage
Make sure the PASTA_MODS path at the top of atualizador_mods.py matches your local Cities: Skylines Mods folder.
Run the script:

python atualizador_mods.py

Note on Cloudflare: On your first run, if Skymods displays a manual Cloudflare verification challenge, set MINIMIZAR_NAVEGADOR = False at the top of the script, solve the challenge once in the opened browser window, and then set it back to True (your session is saved locally in perfil_smods/).
