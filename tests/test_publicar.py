import pytest
from PIL import Image

from igagent import publicar
from igagent.buffer import BufferError
from igagent.publicar import Invalid, build_texts, check_image, check_limits, parse_mentions, required


@pytest.fixture(autouse=True)
def tmp_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # data/ e config/ ficam no tmp
    return tmp_path


def img(tmp_path, w, h, name="vinho.jpg", fmt="JPEG"):
    p = tmp_path / name
    Image.new("RGB", (w, h), "darkred").save(p, fmt)
    return p


def test_mencoes_normaliza_e_valida():
    assert parse_mentions("pmrsinst, @Quinta_do.X  @PMRSINST") == ["@pmrsinst", "@Quinta_do.X"]
    for bad in ("", "   ", "a-b", "x" * 31, "@"):
        with pytest.raises(Invalid):
            parse_mentions(bad)


def test_frase_e_vinho_obrigatorios_e_tal_e_qual():
    assert required("a frase")("  Um tinto que pede lareira.  ") == "Um tinto que pede lareira."
    with pytest.raises(Invalid):
        required("a frase")("   ")


def test_imagem(tmp_path):
    with pytest.raises(Invalid):
        check_image(str(tmp_path / "nao_existe.jpg"))
    with pytest.raises(Invalid):
        check_image(str(img(tmp_path, 100, 100, "x.gif", "GIF")))
    assert check_image(str(img(tmp_path, 1080, 1350)))[1] is None  # 4:5 aceite
    assert check_image(str(img(tmp_path, 1000, 2000)))[1] == (0, 375, 1000, 1625)  # alta demais → 4:5
    assert check_image(str(img(tmp_path, 3000, 1000)))[1] == (545, 0, 2455, 1000)  # larga demais → 1.91:1


def test_textos_e_limites():
    t = build_texts("Frase minha.", "Quinta X, Douro 2019", ["@a", "@b"])
    assert t["instagram"] == "Frase minha.\n\n🍷 Quinta X, Douro 2019\n\n@a @b"
    assert t["facebook"] == t["instagram"]
    assert build_texts("F", "V", ["@a"], "omit")["facebook"] == "F\n\n🍷 V"
    with pytest.raises(Invalid):
        check_limits("x" * 2201)
    with pytest.raises(Invalid):
        check_limits(" ".join(f"@u{i}" for i in range(21)))


def test_dry_run_com_crop_nao_publica(tmp_path, capsys):
    p = img(tmp_path, 1000, 2000)
    rc = publicar.main(["--imagem", str(p), "--frase", "Frase.", "--mencoes", "a b", "--vinho", "V", "--quando", "já", "--dry-run"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "Frase.\n\n🍷 V\n\n@a @b" in out and "[dry-run]" in out
    assert Image.open(tmp_path / "data/imagens/vinho_crop.jpg").size == (1000, 1250)
    assert not (tmp_path / "data/publicacoes.jsonl").exists()


def test_nao_interativo_falta_campo_falha(tmp_path, capsys):
    rc = publicar.main(["--imagem", str(img(tmp_path, 1080, 1080)), "--frase", "F", "--vinho", "V", "--dry-run"])
    assert rc == 2 and "falta --mencoes" in capsys.readouterr().err


class FakeBuffer:
    def __init__(self, fail=()):
        self.fail, self.posted = set(fail), []

    def channels(self):
        return [{"id": i, "isDisconnected": False, "isLocked": False, "isQueuePaused": False} for i in ("IG", "FB")]

    def upload_image(self, path, org):
        return "A1"

    def create_post(self, channel_id, service, text, asset_ids, due_at, kind="post"):
        self.assets = asset_ids
        if service in self.fail:
            raise BufferError("limite atingido")
        self.posted.append(service)
        return {"id": f"p-{service}", "status": "sent"}


def test_nao_repete_canal_ja_publicado(tmp_path):
    cfg = {"organization_id": "O", "canais": {"instagram": {"id": "IG"}, "facebook": {"id": "FB"}}}
    image, texts = img(tmp_path, 1080, 1080), build_texts("F", "V", ["@a"])
    sig = publicar.signature([image], texts)

    first = FakeBuffer(fail={"facebook"})
    r1 = publicar.publish(first, cfg, [image], texts, None, sig)
    publicar.write_log({"assinatura": sig, "canais": r1})
    assert (r1["instagram"]["estado"], r1["facebook"]["estado"]) == ("ok", "erro")

    second = FakeBuffer()
    r2 = publicar.publish(second, cfg, [image], texts, None, sig)
    assert second.posted == ["facebook"]  # o Instagram já tinha publicado
    assert all(r["estado"] == "ok" for r in r2.values())


FICHA = (
    "Chabiant Saperavi–Cabernet Sauvignon\n"
    "Produtor: Ismayilli Sharab-2, Azerbaijão.\n"
    "Instagram: @chabiantwinery⁠�. �\n"
    "azerbaijan.travel\n"
    "Vinho: tinto seco, 70% Saperavi e 30% Cabernet Sauvignon, 13,5%. A colheita não está visível. �\n"
    "chabiant.az +1\n"
    "CultX: pesquisa sem resultados; entrada não confirmada.\n"
)


def test_ficha_limpa_citacoes_sem_reescrever():
    vinho, mentions = publicar.parse_ficha(FICHA)
    assert mentions == ["chabiantwinery"]
    assert vinho == (
        "Chabiant Saperavi–Cabernet Sauvignon\n"
        "Produtor: Ismayilli Sharab-2, Azerbaijão.\n"
        "Vinho: tinto seco, 70% Saperavi e 30% Cabernet Sauvignon, 13,5%. A colheita não está visível."
    )


def test_cultx_com_dados_fica():
    vinho, _ = publicar.parse_ficha("Vinho X\nCultX: 4,5/5 em 120 avaliações.\n")
    assert vinho == "Vinho X\nCultX: 4,5/5 em 120 avaliações."


def test_quando_obrigatorio(tmp_path, capsys):
    assert publicar.parse_when("já") == ("publicar já", None)
    assert publicar.parse_when("2099-01-02 09:00")[1] == "2099-01-02T09:00:00.000Z"
    for bad in ("", "amanhã", "2020-01-01 09:00"):
        with pytest.raises(Invalid):
            publicar.parse_when(bad)
    rc = publicar.main(["--imagem", str(img(tmp_path, 1080, 1080)), "--frase", "F", "--mencoes", "a",
                        "--vinho", "V", "--dry-run"])
    assert rc == 2 and "falta --quando" in capsys.readouterr().err


def test_carrossel_dry_run_com_crop(tmp_path, capsys):
    a, b = img(tmp_path, 1152, 1536, "a.jpg"), img(tmp_path, 1080, 1350, "b.jpg")
    rc = publicar.main(["--imagem", str(a), "--imagem", str(b), "--frase", "F", "--mencoes", "x",
                        "--vinho", "V", "--quando", "já", "--dry-run"])
    out = capsys.readouterr().out
    assert rc == 0 and out.count("Imagem: ") == 2
    assert Image.open(tmp_path / "data/imagens/a_crop.jpg").size == (1152, 1440)
    too_many = ["--imagem", str(b)] * 11 + ["--frase", "F", "--mencoes", "x", "--vinho", "V", "--quando", "já", "--dry-run"]
    assert publicar.main(too_many) == 2


def test_historias_dry_run_sem_crop_nem_legenda(tmp_path, capsys):
    a = img(tmp_path, 1152, 1536, "a.jpg")
    rc = publicar.main(["--story", "--imagem", str(a), "--quando", "já", "--dry-run"])
    out = capsys.readouterr().out
    assert rc == 0 and "História:" in out and "a.jpg" in out
    assert not (tmp_path / "data/imagens").exists()  # sem crop


def test_historia_usa_tipo_story_e_sem_texto():
    from igagent.buffer import BufferClient

    class Resp:
        status_code = 200
        def __init__(self, body): self.body = body
        def json(self): return self.body

    class Session:
        def post(self, url, json=None, **kw):
            self.sent = json["variables"]["input"]
            return Resp({"data": {"createPost": {"post": {"id": "p1", "status": "sending"}}}})

    c = BufferClient("k", Session())
    c.create_post("IG", "instagram", "", ["A1"], None, kind="story")
    assert c.session.sent["metadata"] == {"instagram": {"type": "story", "shouldShareToFeed": False}}
    assert "text" not in c.session.sent and c.session.sent["mode"] == "shareNow"
