import json
import re
import shutil
import sys
import zipfile
from collections import deque
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

# Caminho padrão dos mods no Windows (Steam / Epic / GOG)
PASTA_MODS = Path.home() / "AppData/Local/Colossal Order/Cities_Skylines/Addons/Mods"
PASTA_BASE = Path(__file__).resolve().parent
PASTA_PERFIL = PASTA_BASE / "perfil_smods"
PASTA_BACKUP = PASTA_BASE / f"backup_mods_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
PASTA_TEMP = PASTA_BASE / "_temp_downloads"
PASTA_ERROS = PASTA_BASE / "_erros_download"
ARQUIVO_LOG = PASTA_BASE / "historico_atualizacoes.json"
ARQUIVO_CACHE = PASTA_BASE / "cache_mods.json"
ARQUIVO_PENDENTES = PASTA_BASE / "pendentes_mods.json"

URL_BUSCA = "https://smods.ru/?s={}"

# True = inicia minimizado na barra de tarefas (passa no Cloudflare sem atrapalhar sua tela)
# False = abre a janela normalmente na tela (use na 1ª vez se o Cloudflare pedir clique)
MINIMIZAR_NAVEGADOR = True

# Quantidade de abas simultâneas na etapa de checagem
NUM_ABAS_CHECAGEM = 3

# Filtros opcionais
FILTRAR_IDS: set[str] = set()
APENAS_PENDENTES = True
USAR_CACHE_RAPIDO = False
HORAS_VALIDADE_CACHE = 6

MESES = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def carregar_json(caminho: Path, padrao):
    if caminho.exists():
        try:
            return json.loads(caminho.read_text(encoding="utf-8"))
        except Exception:
            return padrao
    return padrao


def salvar_json(caminho: Path, dados):
    caminho.write_text(json.dumps(dados, indent=2, ensure_ascii=False), encoding="utf-8")


def extrair_ids_locais(pasta: Path):
    mods = []
    if not pasta.exists():
        print(f"Pasta não encontrada: {pasta}")
        return mods

    for item in pasta.iterdir():
        if item.is_dir():
            match = re.match(r"^(\d+)\s+(.*)", item.name)
            if match:
                mods.append({
                    "id": match.group(1),
                    "nome_local": match.group(2),
                    "pasta_completa": item.name,
                    "data_local": datetime.fromtimestamp(item.stat().st_mtime),
                    "caminho": item,
                })
    return mods


def parsear_data_skymods(texto_data: str, data_referencia: datetime = None):
    if not texto_data:
        return None

    texto = " ".join(texto_data.strip().split())
    ref = data_referencia or datetime.now()

    m = re.match(r"^(\d{1,2})\s+([A-Za-z]{3})\s+at\s+(\d{1,2}):(\d{2})$", texto)
    if m:
        dia = int(m.group(1))
        mes = MESES.get(m.group(2).lower()[:3])
        hora = int(m.group(3))
        minuto = int(m.group(4))
        if mes:
            ano = ref.year - 1 if mes > ref.month else ref.year
            return datetime(ano, mes, dia, hora, minuto)

    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, fmt)
        except ValueError:
            continue

    return None


def extrair_info_mod_html(html: str):
    soup = BeautifulSoup(html, "html.parser")
    artigo = soup.select_one("#grid-wrapper article.post")
    if not artigo:
        return None

    titulo_el = artigo.select_one("h2.post-title a")
    titulo_site = titulo_el.get_text(strip=True) if titulo_el else "Sem título"
    url_post = titulo_el["href"] if titulo_el and titulo_el.has_attr("href") else None

    url_download = None
    for a in artigo.select("a.skymods-excerpt-btn"):
        if a.get_text(strip=True).lower() == "download" and a.has_attr("href"):
            url_download = a["href"]
            break

    rev_el = artigo.select_one(".skymods-excerpt-meta .skymods-item-date")
    pub_el = artigo.select_one(".post-date time")

    texto_rev = rev_el.get_text(strip=True) if rev_el else ""
    texto_pub = pub_el.get_text(strip=True) if pub_el else ""

    data_site = parsear_data_skymods(texto_rev) or parsear_data_skymods(texto_pub)
    rotulo_data = texto_rev or texto_pub or "Data não encontrada"

    return {
        "titulo_site": titulo_site,
        "data_site": data_site,
        "rotulo_data": rotulo_data,
        "url_download": url_download,
        "url_post": url_post,
    }


def checar_lote_em_paralelo(paginas: list, lote_mods: list[dict], timeout_seg=25):
    ativas = []

    for page, mod in zip(paginas, lote_mods):
        url = URL_BUSCA.format(quote(mod["id"]))
        estado = {
            "page": page,
            "mod": mod,
            "pronto": False,
            "erro": None,
            "html": None,
        }
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=25000)
        except Exception as e:
            estado["erro"] = f"Falha ao abrir URL: {e}"
            estado["pronto"] = True
        ativas.append(estado)

    passos = int(timeout_seg / 0.4)
    for _ in range(passos):
        todos_prontos = True
        for item in ativas:
            if item["pronto"]:
                continue
            todos_prontos = False
            try:
                titulo = (item["page"].title() or "").strip()
                if "just a moment" not in titulo.lower() and titulo != "":
                    item["page"].wait_for_timeout(300)
                    item["html"] = item["page"].content()
                    item["pronto"] = True
            except Exception:
                pass

        if todos_prontos:
            break
        paginas[0].wait_for_timeout(400)

    resultados = []
    for item in ativas:
        if item["erro"]:
            resultados.append((item["mod"], None, item["erro"]))
            continue

        if not item["html"]:
            try:
                item["html"] = item["page"].content()
            except Exception as e:
                resultados.append((item["mod"], None, f"Página não carregou a tempo: {e}"))
                continue

        if "just a moment" in item["html"].lower() or "cf-browser-verification" in item["html"].lower():
            resultados.append((item["mod"], None, "Bloqueado pelo Cloudflare (rode com MINIMIZAR_NAVEGADOR = False uma vez)"))
            continue

        try:
            info = extrair_info_mod_html(item["html"])
            resultados.append((item["mod"], info, None))
        except Exception as e:
            resultados.append((item["mod"], None, f"Erro ao ler HTML: {e}"))

    return resultados


def clicar_forcado_se_existir(page, seletor: str, timeout_espera=2500) -> bool:
    loc = page.locator(seletor).first
    try:
        loc.wait_for(state="attached", timeout=timeout_espera)
        loc.scroll_into_view_if_needed(timeout=1500)
        try:
            loc.click(force=True, timeout=2500)
        except Exception:
            loc.evaluate("el => el.click()")
        return True
    except Exception:
        return False


def fechar_abas_extras(context):
    abas_principais = set(context.pages[:NUM_ABAS_CHECAGEM])
    for p_extra in list(context.pages):
        if p_extra not in abas_principais:
            try:
                p_extra.close()
            except Exception:
                pass


def salvar_diagnostico_falha(page, mod_id: str):
    try:
        PASTA_ERROS.mkdir(parents=True, exist_ok=True)
        html_path = PASTA_ERROS / f"falha_{mod_id}.html"
        html_path.write_text(page.content(), encoding="utf-8")
    except Exception:
        pass


def baixar_zip_modsbase(context, page, url_modsbase: str, pasta_destino_zip: Path, mod_id: str) -> Path:
    page.goto(url_modsbase, wait_until="domcontentloaded", timeout=25000)

    for _ in range(40):
        try:
            titulo = (page.title() or "").strip()
            if "just a moment" not in titulo.lower() and titulo != "":
                break
        except Exception:
            pass
        page.wait_for_timeout(300)

    btn_passo1 = page.locator("#downloadbtn, button:has-text('Create download link')").first
    try:
        btn_passo1.wait_for(state="visible", timeout=8000)
        with page.expect_navigation(wait_until="domcontentloaded", timeout=15000):
            try:
                btn_passo1.click(force=True, timeout=3000)
            except Exception:
                btn_passo1.evaluate("el => el.form ? el.form.submit() : el.click()")
    except Exception:
        fechar_abas_extras(context)
        clicar_forcado_se_existir(page, "#downloadbtn, button:has-text('Create download link')", timeout_espera=3000)
        page.wait_for_timeout(2000)

    fechar_abas_extras(context)

    btn_final = page.locator("a.dl2-btn[href], a:has-text('Download file')[href]").first
    try:
        btn_final.wait_for(state="attached", timeout=10000)
        link_direto = btn_final.get_attribute("href")
        if not link_direto or link_direto.startswith("#"):
            raise ValueError("href inválido no botão final")

        match_nome = re.search(r'filename%3D%22([^%"]+\.zip)%22', link_direto, re.IGNORECASE)
        if not match_nome:
            match_nome = re.search(r'filename="([^"]+\.zip)"', link_direto, re.IGNORECASE)
        nome_arquivo = match_nome.group(1) if match_nome else f"{mod_id}.zip"

        resp = context.request.get(link_direto, timeout=60000)
        if not resp.ok:
            raise RuntimeError(f"Erro HTTP {resp.status} ao baixar do servidor de arquivos")

        caminho_zip = pasta_destino_zip / nome_arquivo
        caminho_zip.write_bytes(resp.body())
        fechar_abas_extras(context)
        return caminho_zip

    except Exception:
        fechar_abas_extras(context)
        salvar_diagnostico_falha(page, mod_id)
        raise TimeoutError("Não foi possível obter/baixar o link final na etapa 2 (HTML salvo em _erros_download).")


def instalar_zip_no_mod(caminho_zip: Path, mod: dict, pasta_backup: Path, pasta_temp: Path):
    pasta_backup.mkdir(parents=True, exist_ok=True)
    bkp_mod = pasta_backup / mod["pasta_completa"]
    if mod["caminho"].exists() and not bkp_mod.exists():
        shutil.copytree(mod["caminho"], bkp_mod)

    sub_temp = pasta_temp / f"extract_{mod['id']}"
    if sub_temp.exists():
        shutil.rmtree(sub_temp)
    sub_temp.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(caminho_zip, "r") as zf:
        zf.extractall(sub_temp)

    itens_extraidos = [p for p in sub_temp.iterdir() if not p.name.startswith("__MACOSX")]
    if len(itens_extraidos) == 1 and itens_extraidos[0].is_dir():
        origem_arquivos = itens_extraidos[0]
    else:
        origem_arquivos = sub_temp

    destino_final = mod["caminho"]
    if destino_final.exists():
        shutil.rmtree(destino_final)
    shutil.copytree(origem_arquivos, destino_final)

    shutil.rmtree(sub_temp, ignore_errors=True)
    caminho_zip.unlink(missing_ok=True)


def salvar_log(entrada: dict):
    historico = carregar_json(ARQUIVO_LOG, [])
    historico.append(entrada)
    salvar_json(ARQUIVO_LOG, historico)


def selecionar_alvo(lista_mods: list[dict]) -> list[dict]:
    alvo = lista_mods

    if APENAS_PENDENTES:
        pendentes_ids = set(carregar_json(ARQUIVO_PENDENTES, []))
        if pendentes_ids:
            alvo = [m for m in alvo if m["id"] in pendentes_ids]

    if FILTRAR_IDS:
        alvo = [m for m in alvo if m["id"] in FILTRAR_IDS]

    return alvo


if __name__ == "__main__":
    print("Iniciando atualizador...")
    t_inicio = datetime.now()
    lista_mods = extrair_ids_locais(PASTA_MODS)
    alvo = selecionar_alvo(lista_mods)
    cache = carregar_json(ARQUIVO_CACHE, {})

    modo_txt = "Minimizado" if MINIMIZAR_NAVEGADOR else "Visível"
    print(f"Mods locais: {len(lista_mods)} | Selecionados agora: {len(alvo)} | Abas: {NUM_ABAS_CHECAGEM} | Navegador: {modo_txt}\n")

    PASTA_PERFIL.mkdir(exist_ok=True)
    PASTA_TEMP.mkdir(exist_ok=True)

    fila_checagem = deque()
    fila_instalacao = deque()
    atualizados = []
    falhas = []
    novos_pendentes = []

    for mod in alvo:
        mod_id = mod["id"]
        registro_cache = cache.get(mod_id)
        if USAR_CACHE_RAPIDO and registro_cache:
            try:
                checagem_em = datetime.fromisoformat(registro_cache["checado_em"])
                horas_passadas = (datetime.now() - checagem_em).total_seconds() / 3600
                data_site_cache = (
                    datetime.fromisoformat(registro_cache["data_site"])
                    if registro_cache.get("data_site")
                    else None
                )
                if horas_passadas <= HORAS_VALIDADE_CACHE and data_site_cache and data_site_cache <= mod["data_local"]:
                    print(f"[{mod_id}] {mod['nome_local']} -> Pulado via cache.")
                    continue
            except Exception:
                pass
        fila_checagem.append(mod)

    args_chrome = ["--disable-blink-features=AutomationControlled"]
    if MINIMIZAR_NAVEGADOR:
        args_chrome.append("--start-minimized")

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(PASTA_PERFIL),
            headless=False,
            viewport={"width": 1280, "height": 800},
            args=args_chrome,
        )

        paginas = []
        for idx in range(NUM_ABAS_CHECAGEM):
            pg = context.pages[idx] if idx < len(context.pages) else context.new_page()
            paginas.append(pg)

        while fila_checagem:
            lote = []
            while fila_checagem and len(lote) < NUM_ABAS_CHECAGEM:
                lote.append(fila_checagem.popleft())

            print(f"--- Checando lote de {len(lote)} mod(s) em {len(paginas)} aba(s) ---")
            resultados = checar_lote_em_paralelo(paginas[:len(lote)], lote)

            for mod, info, erro in resultados:
                mod_id = mod["id"]
                print(f"[{mod_id}] {mod['nome_local']} (Local: {mod['data_local'].strftime('%d/%m/%Y')})")

                if erro:
                    print(f"   -> Erro na checagem: {erro}")
                    falhas.append((mod, erro))
                    novos_pendentes.append(mod_id)
                    continue

                if not info or not info["data_site"]:
                    print("   -> Sem dados/data suficiente no site.")
                    continue

                cache[mod_id] = {
                    "checado_em": datetime.now().isoformat(),
                    "data_site": info["data_site"].isoformat(),
                }
                salvar_json(ARQUIVO_CACHE, cache)

                print(f"   -> Site: {info['rotulo_data']} ({info['data_site'].strftime('%d/%m/%Y %H:%M')})")
                if info["data_site"] <= mod["data_local"]:
                    print("   -> Já está atualizado.")
                    continue

                if not info["url_download"]:
                    print("   -> Atualização disponível, mas sem link direto de download.")
                    falhas.append((mod, "Sem link direto de download"))
                    novos_pendentes.append(mod_id)
                    continue

                print("   -> Atualização encontrada! Adicionado à fila de download/instalação.")
                fila_instalacao.append((mod, info))

        pagina_download = paginas[0]
        while fila_instalacao:
            mod, info = fila_instalacao.popleft()
            mod_id = mod["id"]
            print(f"\n[INSTALANDO] {mod['nome_local']} ({mod_id})")
            try:
                zip_path = baixar_zip_modsbase(context, pagina_download, info["url_download"], PASTA_TEMP, mod_id)
                instalar_zip_no_mod(zip_path, mod, PASTA_BACKUP, PASTA_TEMP)

                salvar_log({
                    "data_execucao": datetime.now().isoformat(),
                    "id": mod_id,
                    "nome_local": mod["nome_local"],
                    "data_site": info["data_site"].isoformat(),
                    "url_download": info["url_download"],
                    "backup": str(PASTA_BACKUP / mod["pasta_completa"]),
                })
                atualizados.append(mod["nome_local"])
                print("   -> Instalado com sucesso (com backup salvo)!")
            except Exception as e:
                print(f"   -> Falha ao baixar/instalar: {e}")
                falhas.append((mod, str(e)))
                novos_pendentes.append(mod_id)

        context.close()

    salvar_json(ARQUIVO_PENDENTES, novos_pendentes)
    shutil.rmtree(PASTA_TEMP, ignore_errors=True)

    duracao = (datetime.now() - t_inicio).total_seconds()
    print(f"\n=== RESUMO FINAL ({duracao:.1f}s) ===")
    print(f"Atualizados automaticamente: {len(atualizados)}")
    for nome in atualizados:
        print(f"  + {nome}")

    if falhas:
        print(f"\nCom pendência/erro ({len(falhas)} salvos em pendentes_mods.json):")
        for mod, motivo in falhas:
            print(f"  ! {mod['nome_local']} ({mod['id']}): {motivo}")
