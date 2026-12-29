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

    manifest = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert res1["counts"]["datasets"] == len(manifest["files"])
    assert res1["counts"]["classifications"] == len(
        [p for p in (b1 / "classifications").glob("*.md") if p.name != "index.md"]
    )
    assert res1["counts"]["crosswalks"] == len(
        [p for p in (b1 / "crosswalks").glob("*.md") if p.name != "index.md"]
    )
    assert res1["counts"]["variables"] == len(
        [p for p in (b1 / "variables").glob("*.md") if p.name != "index.md"]
    )
    assert res1["counts"]["rules"] == len(
        [p for p in (b1 / "rules").glob("*.md") if p.name != "index.md"]
    )
    assert res1["counts"]["computations"] == len(
        [p for p in (b1 / "computations").glob("*.md") if p.name != "index.md"]
    )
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
    manifest = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    out_dir = tmp_path / "cli_odkn"
    runner = CliRunner()
    result = runner.invoke(
        cli_main,
        ["build-odkn", "--data-dir", str(DATA_DIR), "--odkn-dir", str(out_dir)],
    )
    assert result.exit_code == 0, result.output
    assert f"datasets={len(manifest['files'])}" in result.output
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
    expected_total = sum(
        len([p for p in (ODKN_DIR / d).glob("*.md") if p.name != "index.md"])
        for d in ("datasets", "classifications", "crosswalks", "variables", "rules", "computations")
    )
    assert len(concepts) == expected_total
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
    """odkn schema-index --check exits 0 (unchanged) with zero duplicate rows and all variables linked."""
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
    assert {
        "cdr-id.md",
        "desafio-u4ssc.md",
        "estado-cobertura-u4ssc.md",
        "nivel-preparacion-dataton.md",
        "codigo-sie.md",
    }.issubset(expected_vars)
    assert linked_vars == expected_vars


def test_odkn_profile_strict_clean_in_copy(tmp_path: Path) -> None:
    """odkn profile --strict --json succeeds on a tmp_path copy with all tabular concepts profiled and 0 errors."""
    odkn_copy = tmp_path / "odkn_copy"
    shutil.copytree(ODKN_DIR, odkn_copy, symlinks=False)

    expected_tabular = sum(
        len([p for p in (ODKN_DIR / d).glob("*.md") if p.name != "index.md"])
        for d in ("datasets", "classifications", "crosswalks")
    )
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
    assert payload["run_heartbeat"]["concepts_checked"] == expected_tabular
    assert payload["run_heartbeat"]["drifted_count"] == 0
    assert payload["run_heartbeat"]["error_count"] == 0
    assert len(payload["profiled"]) == expected_tabular
    assert payload["warnings"] == []


def test_odkn_pack_and_verify_discovery(tmp_path: Path) -> None:
    """odkn pack + odkn verify --all --min-trust discovery exits 0 with all concepts ok: true."""
    expected_concepts = len(_iter_concept_mds(ODKN_DIR))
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
    assert len(plans) == expected_concepts
    for plan in plans:
        assert plan["ok"] is True, f"Concept failed discovery verify: {plan['concept_id']}"
        assert plan["bundle_tlp_ceiling"] == "TLP:CLEAR"
        assert plan["effective_tlp"] == "TLP:CLEAR"
        assert plan["allow_external_llm_context"] is True
        assert plan["concept_report"]["trust_tier"] == "unverified"


def test_agent_trust_boundary_and_sidecar_discipline() -> None:
    """Every concept respects agent trust boundary (draft, generated, ZERO verified[]) and strict Plane 2/3 sidecars."""
    concepts = _iter_concept_mds(ODKN_DIR)
    expected_tabular = sum(
        len([p for p in (ODKN_DIR / d).glob("*.md") if p.name != "index.md"])
        for d in ("datasets", "classifications", "crosswalks")
    )
    assert len(concepts) >= expected_tabular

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

    # Verify all policy sidecars match tabular concepts dynamically
    policy_files = sorted((ODKN_DIR / ".odkn" / "policy").rglob("*.policy.json"))
    assert len(policy_files) == expected_tabular
    for pf in policy_files:
        pol = json.loads(pf.read_text(encoding="utf-8"))
        assert pol["schema_version"] == "0.3"
        assert pol["authoritative"] is False
        assert pol["access_tier_hint"] == "L0"
        assert pol["client_guardrails"] == {
            "allow_external_llm_context": True,
            "has_personal_data": False,
        }

    # Verify all access sidecars (no leading '/' on refs, max_bytes_hint >= actual CSV size)
    access_files = sorted((ODKN_DIR / ".odkn" / "access").rglob("*.access.json"))
    assert len(access_files) == expected_tabular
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
    ds_mds = [p for p in (ODKN_DIR / "datasets").glob("*.md") if p.name != "index.md"]
    assert len(ds_mds) == len(manifest["files"])
    for entry in manifest["files"]:
        csv_name = Path(entry["path"]).name
        vendored = ODKN_DIR / "datasets" / csv_name
        assert vendored.is_file(), f"Missing vendored CSV: {vendored}"
        assert _sha256_file(vendored) == entry["sha256"]
        assert vendored.stat().st_size == entry["bytes"]


def test_classifications_and_crosswalks_coauthors_and_residuals() -> None:
    """Verify classifications (incl. desafios-u4ssc, capitulos-sit), '+' M:N weights, 1:0 residuals, and cuadros-sit-a-anuario."""
    # Classifications row counts derived dynamically where appropriate
    with (DATA_DIR / "normalized" / "fuentes_catalogo.csv").open("r", encoding="utf-8", newline="") as fh:
        expected_eco_n = sum(1 for _ in csv.DictReader(fh))
    with (DATA_DIR / "normalized" / "dataton_desafios_scorecard.csv").open("r", encoding="utf-8", newline="") as fh:
        expected_desafios_n = sum(1 for _ in csv.DictReader(fh))
    with (DATA_DIR / "normalized" / "catalogo_sit_indice.csv").open("r", encoding="utf-8", newline="") as fh:
        expected_caps = {r["capitulo"].strip() for r in csv.DictReader(fh) if r["capitulo"].strip()}

    expected_cls_counts = {
        "macrodistritos-lapaz.csv": 9,
        "distritos-municipales-lapaz.csv": 23,
        "categorias-tematicas.csv": 9,
        "fuentes-institucionales-gamlp.csv": 16,
        "fuentes-ecosistema.csv": expected_eco_n,
        "desafios-u4ssc.csv": expected_desafios_n,
        "capitulos-sit.csv": len(expected_caps),
    }
    for fname, expected_n in expected_cls_counts.items():
        with (ODKN_DIR / "classifications" / fname).open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        assert len(rows) == expected_n, f"{fname}: expected {expected_n} rows, got {len(rows)}"

    with (ODKN_DIR / "classifications" / "desafios-u4ssc.csv").open("r", encoding="utf-8", newline="") as fh:
        des_rows = list(csv.DictReader(fh))
    assert {r["code"] for r in des_rows} == {"D1", "D2", "D3", "D4", "D5"}
    assert all(int(r["nivel_actual"]) <= 5 for r in des_rows)

    with (ODKN_DIR / "classifications" / "capitulos-sit.csv").open("r", encoding="utf-8", newline="") as fh:
        cap_rows = list(csv.DictReader(fh))
    assert {r["code"]: r["label"] for r in cap_rows} == {
        "1": "Aspectos Generales",
        "2": "Información General",
        "3": "Grandes Cifras",
        "4": "Anexos",
    }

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

    # Crosswalk 5: cuadros-sit-a-anuario (dynamic parity vs catalogo_sit_crosswalk.csv)
    with (DATA_DIR / "normalized" / "catalogo_sit_crosswalk.csv").open("r", encoding="utf-8", newline="") as fh:
        sit_src_rows = list(csv.DictReader(fh))
    with (ODKN_DIR / "crosswalks" / "cuadros-sit-a-anuario.csv").open("r", encoding="utf-8", newline="") as fh:
        sit_cw_rows = list(csv.DictReader(fh))
    assert len(sit_cw_rows) == len(sit_src_rows)
    assert {(r["source_code"], r["target_code"]) for r in sit_cw_rows} == {
        (r["cdr_id"], r["codigo_tabla"]) for r in sit_src_rows
    }
    assert all(r["cardinality"] in {"1:1", "N:1"} for r in sit_cw_rows)
    assert all(r["valid_from"] == "2023-09-20" for r in sit_cw_rows)
    assert all(r["rule_ref"] == "/rules/deduplicacion-sit-anuario.md" for r in sit_cw_rows)
    sit_cw_fm, _ = _parse_frontmatter(ODKN_DIR / "crosswalks" / "cuadros-sit-a-anuario.md")
    assert sit_cw_fm is not None
    sit_lineage_paths = {
        item["path"]
        for item in sit_cw_fm["x-odkn"]["lineage"]
        if item.get("relation") == "prov:used" and "path" in item
    }
    assert {
        "/classifications/capitulos-sit.md",
        "/datasets/gamlp-anuario-catalogo.md",
        "/datasets/catalogo-sit-indice.md",
    }.issubset(sit_lineage_paths)

    # Every rule_ref across all crosswalks resolves inside odkn/rules/
    for cw_csv in sorted((ODKN_DIR / "crosswalks").glob("*.csv")):
        with cw_csv.open("r", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                ref = r["rule_ref"]
                assert ref.startswith("/rules/")
                assert (ODKN_DIR / ref.lstrip("/")).is_file(), f"Missing rule_ref {ref} in {cw_csv}"


def test_territorio_d5_education_and_boolean_contracts() -> None:
    """Verify 4 D5 education columns in territorial contracts and boolean typing for new datasets."""
    d5_cols = {
        "unidades_educativas",
        "estudiantes_2024",
        "ue_con_internet_pct",
        "ue_con_laboratorio_pct",
    }
    for slug in ("territorio-macrodistritos", "territorio-distritos"):
        schema = json.loads((ODKN_DIR / "datasets" / f"{slug}.schema.json").read_text(encoding="utf-8"))
        schema_cols = {f["name"] for f in schema["fields"]}
        assert d5_cols.issubset(schema_cols), f"Missing D5 cols in {slug}.schema.json"

        odcs = yaml.safe_load((ODKN_DIR / "datasets" / f"{slug}.odcs.yaml").read_text(encoding="utf-8"))
        odcs_cols = {p["name"] for p in odcs["schema"][0]["properties"]}
        assert d5_cols.issubset(odcs_cols), f"Missing D5 cols in {slug}.odcs.yaml"

    edu_schema = json.loads(
        (ODKN_DIR / "datasets" / "dataton-educacion-urbana.schema.json").read_text(encoding="utf-8")
    )
    edu_types = {f["name"]: f["type"] for f in edu_schema["fields"]}
    assert edu_types["tiene_internet"] == "boolean"
    assert edu_types["geo_validado"] == "boolean"

    sit_schema = json.loads(
        (ODKN_DIR / "datasets" / "catalogo-sit-indice.schema.json").read_text(encoding="utf-8")
    )
    sit_types = {f["name"]: f["type"] for f in sit_schema["fields"]}
    assert sit_types["tiene_datos"] == "boolean"
    assert sit_types["es_tasa_no_aditiva"] == "boolean"


def test_attested_computations_duckdb_execution(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Extract verbatim SQL from all odkn/computations/*.md and execute against odkn/datasets/*.csv in DuckDB."""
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
        with (ODKN_DIR / "datasets" / "federado_indicadores.csv").open("r", encoding="utf-8", newline="") as f:
            expected_fed_rows = sum(1 for _ in csv.DictReader(f))
        assert expected_fed_rows >= 1000
        assert sum(levels.values()) == expected_fed_rows

        # 5. cobertura-metas-u4ssc.md (positive check + negative cap > 5 check)
        sql5 = _extract_computation_sql(ODKN_DIR / "computations" / "cobertura-metas-u4ssc.md")
        rows5 = con.execute(sql5).fetchall()
        assert [r[0] for r in rows5] == ["D1", "D2", "D3", "D4", "D5"]
        with (ODKN_DIR / "datasets" / "dataton_metas_u4ssc.csv").open("r", encoding="utf-8", newline="") as f:
            metas_rows = list(csv.DictReader(f))
        assert sum(r[2] for r in rows5) == len(metas_rows)
        assert sum(r[3] for r in rows5) == sum(1 for m in metas_rows if m["estado_cobertura"] == "con_datos")
        assert sum(r[4] for r in rows5) == sum(1 for m in metas_rows if m["estado_cobertura"] == "fuente_candidata")
        assert sum(r[5] for r in rows5) == sum(1 for m in metas_rows if m["estado_cobertura"] == "brecha")
        assert all(r[7] <= 5 and r[9] <= 5 and r[11] is True for r in rows5)

        # Negative test: violating nivel_actual > 5 must abort DuckDB query with error()
        tampered = tmp_path / "odkn_tampered"
        (tampered / "datasets").mkdir(parents=True)
        shutil.copy2(ODKN_DIR / "datasets" / "dataton_metas_u4ssc.csv", tampered / "datasets" / "dataton_metas_u4ssc.csv")
        sc_src = ODKN_DIR / "datasets" / "dataton_desafios_scorecard.csv"
        with sc_src.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            sc_fields = list(reader.fieldnames or [])
            sc_rows = list(reader)
        sc_rows[0]["nivel_actual"] = "6"
        with (tampered / "datasets" / "dataton_desafios_scorecard.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=sc_fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(sc_rows)
        monkeypatch.chdir(tampered)
        with pytest.raises(duckdb.InvalidInputException, match="Tope automático 0..5 violado"):
            con.execute(sql5).fetchall()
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


def _copy_data_dir_and_update_manifest(src_data: Path, dst_data: Path) -> Path:
    shutil.copytree(src_data, dst_data, symlinks=False)
    return dst_data


def _refresh_manifest_entry(data_dir: Path, dataset_id: str, csv_name: str) -> None:
    manifest_path = data_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    csv_path = data_dir / "normalized" / csv_name
    raw = csv_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    for item in manifest["files"]:
        if item["id"] == dataset_id:
            item["sha256"] = sha
            item["bytes"] = len(raw)
            break
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def test_coauthor_raw_equals_composite_and_dynamic_institution_code(tmp_path: Path) -> None:
    """Co-authored fuente_raw == fuente_codigo (including a brand-new code) builds cleanly with 0 ODKN-E013 errors."""
    data_mut = _copy_data_dir_and_update_manifest(DATA_DIR, tmp_path / "data_mut")
    cat_path = data_mut / "normalized" / "gamlp_catalogo.csv"
    with cat_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    # Row 0: co-authored fuente_raw == fuente_codigo with 3 known codes (reproduces Defect 1)
    rows[0]["fuente_raw"] = "GAMLP-SMP+INE+UDAPE"
    rows[0]["fuente_codigo"] = "GAMLP-SMP+INE+UDAPE"
    # Row 1: co-authored fuente_raw == fuente_codigo with duplicate part + brand-new institutional code
    rows[1]["fuente_raw"] = "GAMLP-SMP+INE+NUEVA-ENT"
    rows[1]["fuente_codigo"] = "GAMLP-SMP+INE+INE+NUEVA-ENT"

    with cat_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    _refresh_manifest_entry(data_mut, "gamlp_catalogo", "gamlp_catalogo.csv")

    odkn_mut = tmp_path / "odkn_mut"
    res = build_odkn_package(data_dir=data_mut, odkn_dir=odkn_mut)
    assert res["profile"]["drifted"] == 0
    assert res["profile"]["errors"] == 0

    # Strict ODKN + crosswalk validation must return zero findings (no ODKN-E013 overlap or weight 2.00)
    proc = _run_odkn_cli("validate", "--strict", "--check-crosswalk", "--json", str(odkn_mut))
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    assert proc.stdout.strip() == "[]"

    # Verify crosswalk weights sum strictly to 1.00 and zero duplicate (source_code, target_code) pairs
    with (odkn_mut / "crosswalks" / "fuentes-gamlp-normalizacion.csv").open("r", encoding="utf-8", newline="") as fh:
        cw_rows = list(csv.DictReader(fh))
    seen_pairs: set[tuple[str, str]] = set()
    mn_sums: dict[str, Decimal] = defaultdict(Decimal)
    for r in cw_rows:
        pair = (r["source_code"], r["target_code"])
        assert pair not in seen_pairs, f"Duplicate crosswalk pair: {pair}"
        seen_pairs.add(pair)
        if r["cardinality"] == "M:N":
            mn_sums[r["source_code"]] += Decimal(r["weight"])
    assert mn_sums["GAMLP-SMP+INE+UDAPE"] == Decimal("1.00")
    assert mn_sums["GAMLP-SMP+INE+NUEVA-ENT"] == Decimal("1.00")

    # Verify brand-new institutional code NUEVA-ENT was appended to classifications/fuentes-institucionales-gamlp.csv
    with (odkn_mut / "classifications" / "fuentes-institucionales-gamlp.csv").open("r", encoding="utf-8", newline="") as fh:
        cls_rows = list(csv.DictReader(fh))
    cls_codes = {r["code"] for r in cls_rows}
    assert "NUEVA-ENT" in cls_codes
    cw_targets = {r["target_code"] for r in cw_rows if r["target_code"]}
    assert cw_targets.issubset(cls_codes)
    # Also verify singular Spanish pluralization ("1 serie", never "1 series")
    for r in cls_rows:
        assert "1 series" not in r["notes"], f"Pluralization defect in {r['code']}: {r['notes']}"


def test_missing_or_null_manifest_files_fail_closed_and_preserve_existing_odkn(tmp_path: Path) -> None:
    """Empty manifest['files'] = [] and manifest['files'] = None both fail closed without touching odkn_dir or tracebacks."""
    runner = CliRunner()

    for label, files_value in [("empty_list", []), ("null_files", None)]:
        data_bad = _copy_data_dir_and_update_manifest(DATA_DIR, tmp_path / f"data_{label}")
        manifest_path = data_bad / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"] = files_value
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        sentinel_dir = tmp_path / f"odkn_{label}"
        sentinel_dir.mkdir(parents=True)
        sentinel_file = sentinel_dir / "sentinel.txt"
        sentinel_file.write_text("keep-me\n", encoding="utf-8")

        with pytest.raises(ValueError):
            build_odkn_package(data_dir=data_bad, odkn_dir=sentinel_dir)
        assert sentinel_file.read_text(encoding="utf-8") == "keep-me\n"

        cli_res = runner.invoke(
            cli_main,
            ["build-odkn", "--data-dir", str(data_bad), "--odkn-dir", str(sentinel_dir)],
        )
        assert cli_res.exit_code == 1
        assert "Error al generar el paquete ODKN:" in cli_res.output
        assert "Traceback" not in cli_res.output
        assert "During handling of the above exception" not in cli_res.output
        assert sentinel_file.read_text(encoding="utf-8") == "keep-me\n"


def test_strict_generated_at_rfc3339_validation_and_dynamic_temporal_end(tmp_path: Path) -> None:
    """--generated-at accepts strict RFC 3339 with timezone (Z or ±HH:MM) and rejects date-only, naive, empty, or garbage."""
    runner = CliRunner()

    # Valid UTC and non-UTC offset
    out_utc = tmp_path / "odkn_utc"
    res_utc = runner.invoke(
        cli_main,
        [
            "build-odkn",
            "--data-dir",
            str(DATA_DIR),
            "--odkn-dir",
            str(out_utc),
            "--generated-at",
            "2027-06-15T12:00:00Z",
        ],
    )
    assert res_utc.exit_code == 0, res_utc.output
    assert "generated_at=2027-06-15T12:00:00Z" in res_utc.output
    macro_fm, _ = _parse_frontmatter(out_utc / "datasets" / "territorio-macrodistritos.md")
    assert macro_fm is not None
    assert macro_fm["x-odkn"]["coverage"]["temporal"]["end"] == "2027-12-31"

    out_offset = tmp_path / "odkn_offset"
    res_offset = runner.invoke(
        cli_main,
        [
            "build-odkn",
            "--data-dir",
            str(DATA_DIR),
            "--odkn-dir",
            str(out_offset),
            "--generated-at",
            "2026-12-28T08:00:00-04:00",
        ],
    )
    assert res_offset.exit_code == 0, res_offset.output
    assert "generated_at=2026-12-28T12:00:00Z" in res_offset.output

    # Invalid values must fail cleanly with exit 1 and no raw traceback
    for bad_ts in ("2026-12-28", "2026-12-28T12:00:00", "", "not-a-date", "2026-13-45T99:99:99Z"):
        out_bad = tmp_path / f"odkn_bad_{abs(hash(bad_ts))}"
        with pytest.raises(ValueError):
            build_odkn_package(data_dir=DATA_DIR, odkn_dir=out_bad, generated_at=bad_ts)
        assert not out_bad.exists()

        cli_bad = runner.invoke(
            cli_main,
            [
                "build-odkn",
                "--data-dir",
                str(DATA_DIR),
                "--odkn-dir",
                str(out_bad),
                "--generated-at",
                bad_ts,
            ],
        )
        assert cli_bad.exit_code == 1
        assert "Error al generar el paquete ODKN:" in cli_bad.output
        assert "Traceback" not in cli_bad.output
        assert not out_bad.exists()


def test_build_odkn_return_profile_reflects_run_heartbeat(tmp_path: Path) -> None:
    """build_odkn_package() return dict profile['drifted'] and profile['errors'] match .odkn/drift/_run.json."""
    out_dir = tmp_path / "odkn_hb"
    res = build_odkn_package(data_dir=DATA_DIR, odkn_dir=out_dir)
    run_hb = json.loads((out_dir / ".odkn" / "drift" / "_run.json").read_text(encoding="utf-8"))
    expected_tabular = (
        res["counts"]["datasets"]
        + res["counts"]["classifications"]
        + res["counts"]["crosswalks"]
    )

    assert res["profile"]["profiled"] == expected_tabular == run_hb["concepts_checked"]
    assert res["profile"]["drifted"] == run_hb["drifted_count"] == 0
    assert res["profile"]["errors"] == run_hb["error_count"] == 0


def test_cli_no_double_invocation_on_internal_type_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CLI build-odkn must invoke build_odkn_package once and exit cleanly on internal TypeError."""
    import lapaz_datos.build_odkn as build_mod

    calls: list[dict[str, Any]] = []

    def _boom(
        data_dir: Path = Path("data"),
        odkn_dir: Path = Path("odkn"),
        generated_at: str | None = None,
    ) -> dict[str, Any]:
        calls.append({"data_dir": data_dir, "odkn_dir": odkn_dir, "generated_at": generated_at})
        raise TypeError("simulated internal type error")

    monkeypatch.setattr(build_mod, "build_odkn_package", _boom)
    runner = CliRunner()
    res = runner.invoke(
        cli_main,
        [
            "build-odkn",
            "--data-dir",
            str(DATA_DIR),
            "--odkn-dir",
            str(tmp_path / "out"),
            "--generated-at",
            "2026-12-28T12:00:00Z",
        ],
    )
    assert res.exit_code == 1
    assert len(calls) == 1
    assert calls[0]["generated_at"] == "2026-12-28T12:00:00Z"
    assert "Error al generar el paquete ODKN: simulated internal type error" in res.output
    assert "Traceback" not in res.output


def test_dynamic_rule_frontmatter_descriptions_reflect_reconciliation(tmp_path: Path) -> None:
    """Rule frontmatter descriptions dynamically interpolate reconciliation_report.json values."""
    data_mut = _copy_data_dir_and_update_manifest(DATA_DIR, tmp_path / "data_recon")
    recon_path = data_mut / "processed" / "reconciliation_report.json"
    recon = json.loads(recon_path.read_text(encoding="utf-8"))
    recon["gamlp"]["macrodistrito_distrito_mismatches_repaired"][0]["rows_repaired"] = 77
    recon["gamlp"]["fuente_regex_fallbacks"] = ["fallback-1"]
    recon["geo"]["geodesic_area_corrections"][0]["geodesic_ha"] = 4799.12
    recon["catalogo_sit"]["dedup_winner_counts"]["sit"] = 41
    recon["dataton"]["readiness_max_nivel"] = 5
    recon["dataton"]["d5_geocoding"]["macro_dist_reconciled"] = 22
    recon_path.write_text(json.dumps(recon, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    out_dir = tmp_path / "odkn_recon"
    build_odkn_package(data_dir=data_mut, odkn_dir=out_dir)

    dab133_fm, _ = _parse_frontmatter(out_dir / "rules" / "reparacion-dab133-gremiales.md")
    assert dab133_fm is not None
    assert "reparando 77 filas corrompidas" in dab133_fm["description"]

    sur_fm, _ = _parse_frontmatter(out_dir / "rules" / "correccion-superficie-sur.md")
    assert sur_fm is not None
    assert "4.799,12 ha" in sur_fm["description"]

    _, norm_body = _parse_frontmatter(out_dir / "rules" / "normalizacion-gamlp.md")
    assert "`1` fallbacks heurísticos" in norm_body

    sit_fm, _ = _parse_frontmatter(out_dir / "rules" / "deduplicacion-sit-anuario.md")
    assert sit_fm is not None
    assert "sit=41" in sit_fm["description"]

    esc_fm, esc_body = _parse_frontmatter(out_dir / "rules" / "escala-preparacion-dataton.md")
    assert esc_fm is not None
    assert "máximo actual 5" in esc_fm["description"]
    assert "revisión humana institucional" in esc_body

    d5_fm, d5_body = _parse_frontmatter(out_dir / "rules" / "privacidad-educacion-d5.md")
    assert d5_fm is not None
    assert "22 reconciliaciones jerárquicas D5" in d5_fm["description"]
    assert "pii_check.total_hits = 0" in d5_body


def test_build_odkn_fail_closed_preserves_existing_bundle_on_profile_or_index_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If sync_schema_indexes or profile_bundle_dir fails, prior valid odkn_dir remains byte-for-byte intact."""
    import lapaz_datos.build_odkn as build_mod

    odkn_dir = tmp_path / "odkn_existing"
    build_odkn_package(data_dir=DATA_DIR, odkn_dir=odkn_dir)
    before_hashes = _snapshot_tree_hashes(odkn_dir)
    assert (odkn_dir / ".odkn" / "drift" / "_run.json").is_file()

    def _profile_boom(*args, **kwargs):
        raise RuntimeError("simulated strict profiler failure")

    monkeypatch.setattr(build_mod, "profile_bundle_dir", _profile_boom)
    with pytest.raises(RuntimeError, match="simulated strict profiler failure"):
        build_odkn_package(data_dir=DATA_DIR, odkn_dir=odkn_dir)
    assert _snapshot_tree_hashes(odkn_dir) == before_hashes

    monkeypatch.undo()

    def _index_boom(*args, **kwargs):
        raise RuntimeError("simulated schema-index failure")

    monkeypatch.setattr(build_mod, "sync_schema_indexes", _index_boom)
    with pytest.raises(RuntimeError, match="simulated schema-index failure"):
        build_odkn_package(data_dir=DATA_DIR, odkn_dir=odkn_dir)
    assert _snapshot_tree_hashes(odkn_dir) == before_hashes


def test_build_odkn_rejects_symlinks_path_traversal_and_empty_geo_bbox(tmp_path: Path) -> None:
    """Reject symlinks in data_dir/odkn_dir, traversal paths in manifest.json, and empty GeoJSON/TopoJSON bboxes."""
    from lapaz_datos.build_odkn import _compute_geojson_points_bbox, _compute_topojson_bbox

    # 1. Symlinked CSV inside data/normalized/ pointing outside data_dir must be rejected
    data_sym = _copy_data_dir_and_update_manifest(DATA_DIR, tmp_path / "data_sym")
    outside_file = tmp_path / "secret.csv"
    outside_file.write_text("a,b\n1,2\n", encoding="utf-8")
    target_csv = data_sym / "normalized" / "calidad_aire_estaciones.csv"
    target_csv.unlink()
    target_csv.symlink_to(outside_file)
    with pytest.raises(ValueError, match="Symlink not permitted"):
        build_odkn_package(data_dir=data_sym, odkn_dir=tmp_path / "out_sym")

    # 2. Symlinked odkn_dir must be rejected without touching its target
    real_target = tmp_path / "real_target"
    real_target.mkdir()
    sentinel = real_target / "keep.txt"
    sentinel.write_text("safe\n", encoding="utf-8")
    odkn_link = tmp_path / "odkn_link"
    odkn_link.symlink_to(real_target)
    with pytest.raises(ValueError, match="Symlink not permitted"):
        build_odkn_package(data_dir=DATA_DIR, odkn_dir=odkn_link)
    assert sentinel.read_text(encoding="utf-8") == "safe\n"

    # 3. Manifest path traversal (`../`) or non-canonical path must be rejected
    data_trav = _copy_data_dir_and_update_manifest(DATA_DIR, tmp_path / "data_trav")
    manifest_path = data_trav / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"][0]["path"] = "data/normalized/../../etc/passwd"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid manifest path"):
        build_odkn_package(data_dir=data_trav, odkn_dir=tmp_path / "out_trav")

    # 4. Empty GeoJSON and empty TopoJSON must raise ValueError instead of returning [inf, inf, -inf, -inf]
    empty_gj = tmp_path / "empty.geojson"
    empty_gj.write_text('{"type": "FeatureCollection", "features": []}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="Empty or non-finite GeoJSON"):
        _compute_geojson_points_bbox(empty_gj)

    empty_topo = tmp_path / "empty.topojson"
    empty_topo.write_text('{"type": "Topology", "objects": {}, "arcs": []}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="Empty or non-finite TopoJSON"):
        _compute_topojson_bbox(empty_topo)


def test_odkn_write_csv_neutralizes_formula_payloads(tmp_path: Path) -> None:
    """_write_csv neutralizes OWASP formula prefixes while preserving plain negative numbers and missing dashes."""
    from lapaz_datos.build_odkn import _write_csv

    out_csv = tmp_path / "cls.csv"
    _write_csv(
        out_csv,
        ["code", "label", "weight", "notes"],
        [
            {"code": "1", "label": "=SUM(A1:A2)", "weight": -0.5, "notes": "-"},
            {"code": "2", "label": "+CMD|calc", "weight": 1.0, "notes": "-42,5"},
            {"code": "3", "label": "@HYPERLINK()", "weight": 0.5, "notes": "-2+3"},
        ],
    )
    with out_csv.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows[0]["label"] == "'=SUM(A1:A2)"
    assert rows[0]["weight"] == "-0.5"
    assert rows[0]["notes"] == "-"
    assert rows[1]["label"] == "'+CMD|calc"
    assert rows[1]["notes"] == "-42,5"
    assert rows[2]["label"] == "'@HYPERLINK()"
    assert rows[2]["notes"] == "'-2+3"




