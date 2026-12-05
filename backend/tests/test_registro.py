import json
from datetime import datetime, timezone

from registro import RegistroExecucao, info_modelo, iso


def linhas(registro):
    return [json.loads(l) for l in registro.arquivo.read_text(encoding="utf-8").splitlines()]


def test_iso_em_utc_com_milissegundos():
    assert iso(0.5) == "1970-01-01T00:00:00.500+00:00"


def test_arquivo_pelo_horario_de_inicio_e_criado_so_ao_gravar(tmp_path):
    registro = RegistroExecucao(tmp_path / "registros",
                                datetime(2026, 12, 5, 13, 4, 5, tzinfo=timezone.utc))
    assert registro.arquivo.name == "20261205T130405Z.jsonl"
    assert not registro.arquivo.parent.exists()
    registro.evento("inicio", 0.0, confidence=0.35)
    registro.evento("confianca", 1.0, confidence=0.5)
    assert linhas(registro) == [
        {"horario": iso(0.0), "evento": "inicio", "confidence": 0.35},
        {"horario": iso(1.0), "evento": "confianca", "confidence": 0.5},
    ]


def test_trilha_com_instantes_em_iso(tmp_path):
    registro = RegistroExecucao(tmp_path)
    registro.trilha({"id": 3, "classe": "drink can", "material": "metal", "inicio": 10.0,
                     "fim": 12.0, "decisao": "disparou",
                     "disparo": {"instante": 11.0, "material": "metal", "angulo": 150}})
    (linha,) = linhas(registro)
    assert linha["evento"] == "trilha" and linha["horario"] == iso(12.0)
    assert linha["inicio"] == iso(10.0) and linha["fim"] == iso(12.0)
    assert linha["disparo"] == {"instante": iso(11.0), "material": "metal", "angulo": 150}


def test_falha_de_disco_nao_derruba(tmp_path, caplog):
    bloqueio = tmp_path / "arquivo"
    bloqueio.write_text("")
    registro = RegistroExecucao(bloqueio / "registros")  # pai é arquivo: mkdir falha
    registro.evento("inicio", 0.0)
    registro.evento("inicio", 1.0)
    assert registro.falhou
    assert sum("Registro de execução" in r.message for r in caplog.records) == 1


def test_info_modelo(tmp_path):
    pesos = tmp_path / "best.pt"
    pesos.write_bytes(b"pesos")
    info = info_modelo("../best.pt", pesos, {"date": "2025-10-01", "version": "8.3.0",
                                             "epoch": -1, "model": object()}, {0: "a", 1: "b"})
    assert info["model_path"] == "../best.pt" and info["bytes"] == 5
    assert info["sha256"] == "c220e93047593d1784d36325bb90e4216470fb563d3b28fbd0ed50b9077dae4b"
    assert (info["date"], info["version"], info["epoch"], info["num_classes"]) == ("2025-10-01", "8.3.0", -1, 2)
    assert "model" not in info
