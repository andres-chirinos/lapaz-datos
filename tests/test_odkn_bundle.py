"""Comprehensive verification tests for Milestone M2 ODKN v0.4 / OKF v0.3 bundle."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml
from click.testing import CliRunner
from odkn.validator import ValidationOptions, validate_bundle_dir

from lapaz_datos.build_odkn import BUNDLE_PREFIXES, GENERATED_BY, build_odkn_package
from lapaz_datos.cli import main as cli_main

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
ODKN_DIR = REPO_ROOT / "odkn"
ODKN_BIN = Path(sys.executable).parent / "odkn"

RFC3339_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FOOTNOTE_RE = re.compile(r"\[\^([A-Za-z0-9_-]+)\]")
MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _snapshot_tree_hashes(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            rel = path.relative_to(root).as_posix()
            result[rel] = _sha256_file(path)
    return result


def _parse_frontmatter(md_path: Path) -> tuple[dict[str, Any] | None, str]:
    text = md_path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return None, text
    end_idx = text.find("\n---\n", 4)
    assert end_idx != -1, f"Unclosed YAML frontmatter in {md_path}"
    fm_text = text[4:end_idx]
    body = text[end_idx + 5 :]
    # Also check for duplicate YAML keys strictly
    class _UniqueKeyLoader(yaml.SafeLoader):
        pass

    def _construct_mapping(loader: yaml.SafeLoader, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        mapping: dict[Any, Any] = {}
        for key_node, value_node in node.value:
            key = loader.construct_object(key_node, deep=deep)
            if key in mapping:
                raise AssertionError(f"Duplicate YAML key {key!r} in {md_path}")
            mapping[key] = loader.construct_object(value_node, deep=deep)
        return mapping

    _UniqueKeyLoader.add_constructor(
        yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
        _construct_mapping,
    )
    data = yaml.load(fm_text, Loader=_UniqueKeyLoader)
    assert isinstance(data, dict), f"Frontmatter must be mapping in {md_path}"
    return data, body


def _strip_fenced_code(body: str) -> str:
    return re.sub(r"```.*?```", "", body, flags=re.DOTALL)


def _iter_concept_mds(bundle_root: Path) -> list[Path]:
    concepts: list[Path] = []
    for md in sorted(bundle_root.rglob("*.md")):
        rel = md.relative_to(bundle_root)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if rel.name in {"index.md", "log.md"}:
            continue
        concepts.append(md)
    return concepts


def _run_odkn_cli(*args: str, cwd: Path = REPO_ROOT) -> subprocess.CompletedProcess[str]:
    cmd = [str(ODKN_BIN), *args]
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)


def _extract_computation_sql(md_path: Path) -> str:
    _, body = _parse_frontmatter(md_path)
    match = re.search(r"^#\s+Computation\s*$(.*)", body, flags=re.MULTILINE | re.DOTALL)
    assert match is not None, f"Missing '# Computation' section in {md_path}"
    section = match.group(1)
    blocks = re.findall(r"```sql\n(.*?)\n```", section, flags=re.DOTALL)
    assert len(blocks) == 1, f"Expected exactly 1 SQL code block in {md_path}, found {len(blocks)}"
    return blocks[0].strip()


def test_build_odkn_idempotent_and_data_read_only(tmp_path: Path) -> None:
    """Running build_odkn_package twice produces byte-identical bundles, removes stale files, and never mutates data/."""
    data_before = _snapshot_tree_hashes(DATA_DIR)

    b1 = tmp_path / "bundle_1"
    b2 = tmp_path / "bundle_2"

    res1 = build_odkn_package(data_dir=DATA_DIR, odkn_dir=b1)
    res2 = build_odkn_package(data_dir=DATA_DIR, odkn_dir=b2)

    assert res1["counts"] == {
        "datasets": 8,
        "classifications": 5,
        "crosswalks": 4,
        "variables": 10,
        "rules": 7,
        "computations": 4,
    }
    assert res1["counts"] == res2["counts"]
    assert res1["generated_at"] == res2["generated_at"]

    hashes_b1 = _snapshot_tree_hashes(b1)
    hashes_b2 = _snapshot_tree_hashes(b2)
    assert hashes_b1 == hashes_b2

    # Plant stale orphan sidecar and stale concept, then rebuild in-place and confirm cleanup + byte identity
    orphan_access = b1 / ".odkn" / "access" / "datasets" / "stale-orphan.access.json"
    orphan_access.write_text('{"stale": true}\n', encoding="utf-8")
    stale_md = b1 / "datasets" / "stale-concept.md"
    stale_md.write_text("# stale\n", encoding="utf-8")

    build_odkn_package(data_dir=DATA_DIR, odkn_dir=b1)
    assert not orphan_access.exists()
    assert not stale_md.exists()
    assert _snapshot_tree_hashes(b1) == hashes_b2

    # Verify data/ was untouched byte-for-byte
    assert _snapshot_tree_hashes(DATA_DIR) == data_before


def test_cli_build_odkn_command(tmp_path: Path) -> None:
    """CLI `lapaz-datos build-odkn` runs cleanly and writes a valid ODKN bundle."""
    out_dir = tmp_path / "cli_odkn"
    runner = CliRunner()
    result = runner.invoke(
        cli_main,
        ["build-odkn", "--data-dir", str(DATA_DIR), "--odkn-dir", str(out_dir)],
    )
    assert result.exit_code == 0, result.output
    assert "datasets=8" in result.output
    assert (out_dir / "index.md").is_file()
    assert (out_dir / ".odkn" / "drift" / "_run.json").is_file()

    findings = validate_bundle_dir(out_dir, opts=ValidationOptions(check_crosswalk=True))
    assert findings == []


def test_odkn_validate_strict_check_crosswalk_zero_findings() -> None:
    """odkn validate --strict --check-crosswalk --json odkn exits 0 with stdout '[]'."""
    proc = _run_odkn_cli("validate", "--strict", "--check-crosswalk", "--json", str(ODKN_DIR))
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    assert proc.stdout.strip() == "[]"

    findings = validate_bundle_dir(ODKN_DIR, opts=ValidationOptions(check_crosswalk=True))
    assert findings == []


def test_okf_v03_structural_invariants() -> None:
    """Verify OKF v0.3 root/subdir/log/footnote/link structural invariants offline."""
    # Root index.md
    root_fm, root_body = _parse_frontmatter(ODKN_DIR / "index.md")
    assert root_fm is not None
    assert root_fm["okf_version"] == "0.3"
    assert isinstance(root_fm["okf_version"], str)
    assert root_fm["license"] == "CC-BY-4.0"
    x_odkn = root_fm["x-odkn"]
    assert x_odkn["base_uri"] == "https://andres-chirinos.github.io/lapaz-datos/odkn/"
    assert x_odkn["tlp_ceiling"] == "TLP:CLEAR"
    assert x_odkn["trust_policy"] == "gradual"
    assert x_odkn["type_map"] == {"Classification": "data", "Crosswalk": "data"}
    assert set(BUNDLE_PREFIXES.keys()).issubset(set(x_odkn["prefixes"].keys()))
    assert root_body.strip()

    # log.md: NO frontmatter (E006), newest-first ## YYYY-MM-DD (E005, W118)
    log_fm, log_body = _parse_frontmatter(ODKN_DIR / "log.md")
    assert log_fm is None
    headings = [line[3:].strip() for line in log_body.splitlines() if line.startswith("## ")]
    assert headings, "log.md must contain at least one date heading"
    for h in headings:
        assert ISO_DATE_RE.match(h), f"Invalid log.md date heading: {h!r}"
    assert headings == sorted(headings, reverse=True), "log.md headings must be newest-first"

    # Subdirectory index.md files: NO frontmatter (E004)
    for subdir in ("datasets", "classifications", "crosswalks", "variables", "rules", "computations"):
        idx_path = ODKN_DIR / subdir / "index.md"
        assert idx_path.is_file()
        sub_fm, _ = _parse_frontmatter(idx_path)
        assert sub_fm is None, f"{idx_path} must not have YAML frontmatter (OKF E004)"

    # All concepts: valid type, unique sources[].id with leading-/, matching footnotes (W108), valid relative links (W115)
    concepts = _iter_concept_mds(ODKN_DIR)
    assert len(concepts) == 38
    for concept in concepts:
        fm, body = _parse_frontmatter(concept)
        assert fm is not None
        assert isinstance(fm.get("type"), str) and fm["type"].strip()
        sources = fm.get("sources", [])
        source_ids: set[str] = set()
        for src in sources:
            sid = src["id"]
            assert sid not in source_ids, f"Duplicate source id {sid} in {concept}"
            source_ids.add(sid)
            res = src["resource"]
            assert res.startswith("/"), f"Source resource must use leading '/' in {concept}: {res}"
            target = ODKN_DIR / res.split("#", 1)[0].lstrip("/")
            assert target.exists(), f"Missing source resource {res} in {concept}"

        stripped = _strip_fenced_code(body)
        for fn_id in FOOTNOTE_RE.findall(stripped):
            assert fn_id in source_ids, f"Footnote [^{fn_id}] in {concept} missing from sources[]"

        for link in MD_LINK_RE.findall(stripped):
            if link.startswith(("http://", "https://", "#")):
                continue
            resolved = (concept.parent / link.split("#", 1)[0]).resolve()
            assert resolved.exists(), f"Broken relative link {link!r} in {concept}"


def test_odkn_schema_index_check_unchanged_and_deduplicated() -> None:
    """odkn schema-index --check exits 0 (unchanged) with zero duplicate rows and all 10 variables linked."""
    proc = _run_odkn_cli("schema-index", "--check", str(ODKN_DIR))
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    assert "unchanged" in proc.stdout

    text = (ODKN_DIR / "variables" / "index.md").read_text(encoding="utf-8")
    assert "## Schema Index" in text
    table_lines = [
        line for line in text.split("## Schema Index", 1)[1].splitlines() if line.startswith("| `")
    ]
    assert len(table_lines) > 100

    seen_pairs: set[tuple[str, str]] = set()
    linked_vars: set[str] = set()
    for line in table_lines:
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
        pair = (cols[0].strip("`"), cols[1].strip("`"))
        assert pair not in seen_pairs, f"Duplicate (Resource, Column) in variables/index.md: {pair}"
        seen_pairs.add(pair)
        m = re.search(r"\[([a-z0-9-]+\.md)\]\(\1\)", cols[3])
        if m:
            linked_vars.add(m.group(1))

    expected_vars = {p.name for p in (ODKN_DIR / "variables").glob("*.md") if p.name != "index.md"}
    assert len(expected_vars) == 10
    assert linked_vars == expected_vars


def test_odkn_profile_strict_clean_in_copy(tmp_path: Path) -> None:
    """odkn profile --strict --json succeeds on a tmp_path copy with 17 concepts profiled and 0 errors."""
    odkn_copy = tmp_path / "odkn_copy"
    shutil.copytree(ODKN_DIR, odkn_copy, symlinks=False)

    manifest = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    proc = _run_odkn_cli(
        "profile",
        str(odkn_copy),
        "--now",
        manifest["generated_at"],
        "--strict",
        "--json",
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    payload = json.loads(proc.stdout)
    assert payload["run_heartbeat"]["concepts_checked"] == 17
    assert payload["run_heartbeat"]["drifted_count"] == 0
    assert payload["run_heartbeat"]["error_count"] == 0
    assert len(payload["profiled"]) == 17
    assert payload["warnings"] == []


def test_odkn_pack_and_verify_discovery(tmp_path: Path) -> None:
    """odkn pack + odkn verify --all --min-trust discovery exits 0 with all concepts ok: true."""
    archive = tmp_path / "lapaz-datos-odkn.tar.gz"
    pack_proc = _run_odkn_cli("pack", str(ODKN_DIR), "-o", str(archive))
    assert pack_proc.returncode == 0, f"stderr={pack_proc.stderr}\nstdout={pack_proc.stdout}"
    assert archive.is_file()
    assert archive.stat().st_size < 50 * 1024 * 1024

    with tarfile.open(archive, "r:gz") as tf:
        members = tf.getmembers()
        assert len(members) < 2000
        assert all(not m.issym() and not m.islnk() for m in members)

    verify_proc = _run_odkn_cli("verify", "--all", "--min-trust", "discovery", str(archive))
    assert verify_proc.returncode == 0, f"stderr={verify_proc.stderr}\nstdout={verify_proc.stdout}"
    plans = json.loads(verify_proc.stdout)
    assert len(plans) == 38
    for plan in plans:
        assert plan["ok"] is True, f"Concept failed discovery verify: {plan['concept_id']}"
        assert plan["bundle_tlp_ceiling"] == "TLP:CLEAR"
        assert plan["effective_tlp"] == "TLP:CLEAR"
        assert plan["allow_external_llm_context"] is True
        assert plan["concept_report"]["trust_tier"] == "unverified"


def test_agent_trust_boundary_and_sidecar_discipline() -> None:
    """Every concept respects agent trust boundary (draft, generated, ZERO verified[]) and strict Plane 2/3 sidecars."""
    concepts = _iter_concept_mds(ODKN_DIR)
    assert len(concepts) == 38

    for concept in concepts:
        fm, _ = _parse_frontmatter(concept)
        assert fm is not None
        assert fm.get("status") == "draft", f"{concept} must be status: draft"
        assert "verified" not in fm, f"Agent trust violation: verified[] present in {concept}"
        assert "hidden" not in fm, f"hidden flag forbidden in {concept}"
        gen = fm.get("generated")
        assert isinstance(gen, dict), f"Missing generated block in {concept}"
        assert gen.get("by") == GENERATED_BY
        assert RFC3339_UTC_RE.match(str(gen.get("at", ""))), f"Invalid generated.at in {concept}"
        tags = fm.get("tags", [])
        assert "TLP:CLEAR" in tags
        assert "TLP:RED" not in tags

    # Verify all 17 policy sidecars
    policy_files = sorted((ODKN_DIR / ".odkn" / "policy").rglob("*.policy.json"))
    assert len(policy_files) == 17
    for pf in policy_files:
        pol = json.loads(pf.read_text(encoding="utf-8"))
        assert pol["schema_version"] == "0.3"
        assert pol["authoritative"] is False
        assert pol["access_tier_hint"] == "L0"
        assert pol["client_guardrails"] == {
            "allow_external_llm_context": True,
            "has_personal_data": False,
        }

    # Verify all 17 access sidecars (no leading '/' on refs, max_bytes_hint >= actual CSV size)
    access_files = sorted((ODKN_DIR / ".odkn" / "access").rglob("*.access.json"))
    assert len(access_files) == 17
    for af in access_files:
        acc = json.loads(af.read_text(encoding="utf-8"))
        assert acc["schema_version"] == "0.4"
        for res in acc["resources"]:
            assert not res["distribution_ref"].startswith("/")
            assert not res["contract_ref"].startswith("/")
            dist_path = ODKN_DIR / res["distribution_ref"]
            assert dist_path.is_file()
            assert res["max_bytes_hint"] >= dist_path.stat().st_size


def test_hygiene_no_symlinks_lf_no_bom_and_manifest_sha_parity() -> None:
    """Zero symlinks in odkn/ & data/, UTF-8 no-BOM LF everywhere in odkn/, and exact SHA-256 parity with data/manifest.json."""
    for root in (ODKN_DIR, DATA_DIR):
        for p in root.rglob("*"):
            assert not p.is_symlink(), f"Forbidden symlink detected: {p}"

    text_exts = {".md", ".csv", ".yaml", ".yml", ".json"}
    for p in ODKN_DIR.rglob("*"):
        if p.is_file() and p.suffix in text_exts:
            raw = p.read_bytes()
            assert not raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM in {p}"
            assert b"\r" not in raw, f"CR byte found in {p}"
            assert raw.endswith(b"\n"), f"Missing trailing LF in {p}"
            decoded = raw.decode("utf-8")
            assert "<!--" not in decoded, f"HTML comment found in {p}"

    manifest = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["files"]) == 8
    for entry in manifest["files"]:
        csv_name = Path(entry["path"]).name
        vendored = ODKN_DIR / "datasets" / csv_name
        assert vendored.is_file(), f"Missing vendored CSV: {vendored}"
        assert _sha256_file(vendored) == entry["sha256"]
        assert vendored.stat().st_size == entry["bytes"]


def test_classifications_and_crosswalks_coauthors_and_residuals() -> None:
    """Verify 5 classifications, '+' co-author 0.50/0.50 M:N splitting, and 1:0 territorial residuals."""
    # Classifications row counts
    expected_cls_counts = {
        "macrodistritos-lapaz.csv": 9,
        "distritos-municipales-lapaz.csv": 23,
        "categorias-tematicas.csv": 9,
        "fuentes-institucionales-gamlp.csv": 16,
        "fuentes-ecosistema.csv": 32,
    }
    for fname, expected_n in expected_cls_counts.items():
        with (ODKN_DIR / "classifications" / fname).open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        assert len(rows) == expected_n, f"{fname}: expected {expected_n} rows, got {len(rows)}"

    # Crosswalk 1: distritos-a-macrodistritos (23 rows: 20 N:1 + 3 1:1)
    with (ODKN_DIR / "crosswalks" / "distritos-a-macrodistritos.csv").open("r", encoding="utf-8", newline="") as fh:
        dm_rows = list(csv.DictReader(fh))
    assert len(dm_rows) == 23
    assert {int(r["source_code"]) for r in dm_rows} == set(range(1, 24))
    assert {int(r["target_code"]) for r in dm_rows} == set(range(1, 10))
    assert sum(1 for r in dm_rows if r["cardinality"] == "1:1") == 3
    assert sum(1 for r in dm_rows if r["cardinality"] == "N:1") == 20

    # Crosswalk 2: codigos-dpa-20101-a-020101 (9 rows -> 020101)
    with (ODKN_DIR / "crosswalks" / "codigos-dpa-20101-a-020101.csv").open("r", encoding="utf-8", newline="") as fh:
        dpa_rows = list(csv.DictReader(fh))
    assert len(dpa_rows) == 9
    assert all(r["target_code"] == "020101" for r in dpa_rows)
    dpa_sources = {r["source_code"] for r in dpa_rows}
    assert {"20101", "BO-L:LA_PAZ", "NUESTRA SEÑORA DE LA PAZ"}.issubset(dpa_sources)

    # Crosswalk 3: fuentes-gamlp-normalizacion (64 rows, all '+' co-authors split 0.50/0.50 -> 1.00)
    with (ODKN_DIR / "crosswalks" / "fuentes-gamlp-normalizacion.csv").open("r", encoding="utf-8", newline="") as fh:
        fn_rows = list(csv.DictReader(fh))
    assert len(fn_rows) == 64
    assert sum(1 for r in fn_rows if r["cardinality"] == "1:1") == 4
    assert sum(1 for r in fn_rows if r["cardinality"] == "N:1") == 32
    assert sum(1 for r in fn_rows if r["cardinality"] == "M:N") == 28

    mn_sums: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    for r in fn_rows:
        if r["cardinality"] == "M:N":
            mn_sums[(r["source_code"], r["valid_from"])] += Decimal(r["weight"])
    assert len(mn_sums) == 14
    for grp, total_w in mn_sums.items():
        assert total_w == Decimal("1.00"), f"M:N weight sum != 1.00 for {grp}: {total_w}"

    fn_sources = {r["source_code"] for r in fn_rows}
    for comp in ("GAMLP-SMP+INE", "INE+GAMLP-SMP", "INE+UDAPE", "UDAPE+INE"):
        assert comp in fn_sources
    # Every fuente_raw in gamlp_catalogo.csv is covered
    with (DATA_DIR / "normalized" / "gamlp_catalogo.csv").open("r", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            assert r["fuente_raw"].strip() in fn_sources

    # Crosswalk 4: macrodistritos-variantes-texto (20 N:1 + 4 1:0 residuals)
    with (ODKN_DIR / "crosswalks" / "macrodistritos-variantes-texto.csv").open("r", encoding="utf-8", newline="") as fh:
        mv_rows = list(csv.DictReader(fh))
    assert len(mv_rows) == 24
    res_rows = [r for r in mv_rows if r["cardinality"] == "1:0"]
    assert len(res_rows) == 4
    assert {r["source_code"] for r in res_rows} == {
        "Otro",
        "Sur - Mallasa",
        "Varios",
        "Varios Macrodistritos",
    }
    assert all(r["target_code"] == "" for r in res_rows)
    assert all(r["rule_ref"] == "/rules/residuos-territoriales.md" for r in res_rows)

    # Every rule_ref across all 4 crosswalks resolves inside odkn/rules/
    for cw_csv in sorted((ODKN_DIR / "crosswalks").glob("*.csv")):
        with cw_csv.open("r", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                ref = r["rule_ref"]
                assert ref.startswith("/rules/")
                assert (ODKN_DIR / ref.lstrip("/")).is_file(), f"Missing rule_ref {ref} in {cw_csv}"


def test_attested_computations_duckdb_execution(monkeypatch: pytest.MonkeyPatch) -> None:
    """Extract verbatim SQL from all 4 odkn/computations/*.md and execute against odkn/datasets/*.csv in DuckDB."""
    monkeypatch.chdir(ODKN_DIR)
    con = duckdb.connect(":memory:")
    try:
        # 1. cobertura-gamlp-macrodistritos.md
        sql1 = _extract_computation_sql(ODKN_DIR / "computations" / "cobertura-gamlp-macrodistritos.md")
        rows1 = con.execute(sql1).fetchall()
        assert len(rows1) == 13
        residuals1 = [r for r in rows1 if r[0] == "RESIDUAL_1_0"]
        assert len(residuals1) == 4
        assert sum(r[3] for r in residuals1) == 168
        assert sum(r[3] for r in rows1) == 8701

        # 2. auditoria-territorial-superficie.md
        sql2 = _extract_computation_sql(ODKN_DIR / "computations" / "auditoria-territorial-superficie.md")
        rows2 = con.execute(sql2).fetchall()
        assert len(rows2) == 9
        assert sum(r[4] for r in rows2) == 23
        sur_row = next(r for r in rows2 if r[0] == "5")
        assert sur_row[1] == "Sur"
        assert sur_row[5] == pytest.approx(4784.77, abs=0.01)
        assert sur_row[6] == pytest.approx(2305.0, abs=0.01)
        assert sur_row[8] == pytest.approx(0.0, abs=0.01)

        # 3. perfil-calidad-aire-estaciones.md
        sql3 = _extract_computation_sql(ODKN_DIR / "computations" / "perfil-calidad-aire-estaciones.md")
        rows3 = con.execute(sql3).fetchall()
        assert len(rows3) == 3
        assert {r[0] for r in rows3} == {
            "lpz-garaje-municipal",
            "lpz-hospital-los-pinos",
            "lpz-siarh-zona-sur",
        }
        for r in rows3:
            assert r[5] > 0  # total_dias_medidos
            assert r[8] is not None and r[8] > 0  # ica_ponderado_dias

        # 4. separacion-municipal-vs-departamental.md
        sql4 = _extract_computation_sql(ODKN_DIR / "computations" / "separacion-municipal-vs-departamental.md")
        rows4 = con.execute(sql4).fetchall()
        assert len(rows4) == 4
        levels = {r[0]: r[2] for r in rows4}
        assert set(levels.keys()) == {"departamental", "macrodistrito", "municipal", "nacional"}
        assert sum(levels.values()) == 1192
    finally:
        con.close()


def test_curie_suffixes_dry_sla_and_bundle_caps() -> None:
    """Verify every CURIE has a non-empty local suffix, SLA lives strictly in ODCS, and bundle fits open_bundle caps."""
    all_files = [p for p in ODKN_DIR.rglob("*") if p.is_file()]
    total_bytes = sum(p.stat().st_size for p in all_files)
    assert len(all_files) < 2000
    assert total_bytes < 50 * 1024 * 1024

    for concept in _iter_concept_mds(ODKN_DIR):
        fm, _ = _parse_frontmatter(concept)
        assert fm is not None
        x_odkn = fm.get("x-odkn") or {}
        for contract in x_odkn.get("contracts", []):
            assert "sla" not in contract, f"DRY violation: sla duplicated in frontmatter of {concept}"
        for section in ("lineage", "relations", "distributions", "metadata", "contracts"):
            for entry in x_odkn.get(section, []):
                ref = entry.get("ref")
                if isinstance(ref, str) and not ref.startswith(("http://", "https://")):
                    assert ":" in ref, f"Invalid CURIE without ':' in {concept}: {ref!r}"
                    prefix, local = ref.split(":", 1)
                    assert prefix in BUNDLE_PREFIXES, f"Undeclared prefix {prefix!r} in {concept}"
                    assert local.strip(), f"Bare CURIE with empty local part in {concept}: {ref!r}"

