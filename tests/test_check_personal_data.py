"""Offline tests for scripts/check_personal_data.py."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("check_personal_data", Path(__file__).resolve().parent.parent / "scripts" / "check_personal_data.py")
cpd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cpd)


def kinds(text, blocklist=()):
    return [(k, m) for _, k, m in cpd.scan_text(text, [cpd.re.compile(cpd.re.escape(b), cpd.re.I) for b in blocklist])]


def test_detects_each_pattern():
    assert ("national number", "85.07.30-033.28") in kinds("Rijksregisternummer 85.07.30-033.28.")
    assert ("national number", "85073003328") in kinds("nr 85073003328")
    assert ("email", "jan.peeters@example.be") in kinds("mail jan.peeters@example.be nu")
    assert any(k == "phone" for k, _ in kinds("bel +32 2 629 21 11"))
    assert any(k == "phone" for k, _ in kinds("tel 02/629.21.11"))
    assert ("blocklist", "JANE") in kinds("Jane Doe", ["jane"]) or ("blocklist", "Jane") in kinds("Jane Doe", ["jane"])


def test_clean_text_and_bad_checksum_pass():
    assert kinds("Artikel 12 van het OER, studiepunten 60, 12345678901 euro") == []
    assert kinds("Besluit van 9 juli 2024 met nummer RSTVB-2324-0482") == []


def test_cli_exit_codes_and_output_hides_context(tmp_path, capsys):
    corpus = tmp_path / "c"
    corpus.mkdir()
    (corpus / "ok.txt").write_text("Gewone tekst over examens.\n")
    assert cpd.main([str(corpus), "--blocklist", str(tmp_path / "none")]) == 0
    (corpus / "bad.txt").write_text("eerste lijn\nSECRETWORD staat hier met extra context\n")
    bl = tmp_path / "bl.txt"
    bl.write_text("# comment\nsecretword\n")
    assert cpd.main([str(corpus), "--blocklist", str(bl)]) == 1
    out = capsys.readouterr().out
    assert "bad.txt:2: blocklist: SECRETWORD" in out
    assert "extra context" not in out
