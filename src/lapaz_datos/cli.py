"""Command-line interface for `lapaz-datos` ETL refresh and ODKN packaging."""

from __future__ import annotations

import importlib
import inspect
import sys
from pathlib import Path

import click

from lapaz_datos.pipeline import run_refresh


@click.group()
def main() -> None:
    """Herramienta CLI para actualización de datos abiertos de Nuestra Señora de La Paz."""


@main.command("refresh")
@click.option(
    "--polite-delay",
    type=float,
    default=0.4,
    show_default=True,
    help="Pausa en segundos entre solicitudes secuenciales a fuentes externas.",
)
@click.option(
    "--keep-snapshot-on-error",
    is_flag=True,
    default=False,
    help="Preserva instantáneas previas válidas si alguna fuente externa falla.",
)
@click.option(
    "--only",
    type=click.Choice(["all", "gamlp", "geo", "federated", "catalogo", "dataton"], case_sensitive=False),
    default="all",
    show_default=True,
    help="Subconjunto de extractores a ejecutar.",
)
@click.option(
    "--data-dir",
    type=click.Path(path_type=Path),
    default=Path("data"),
    show_default=True,
    help="Directorio raíz de salida para instantáneas normalizadas.",
)
@click.option(
    "--catalogo-repo",
    type=click.Path(exists=True, file_okay=False, dir_okay=True, path_type=Path),
    default=None,
    help="Ruta opcional a un clon local de andres-chirinos/catalogo-lapaz.",
)
@click.option(
    "--dataton-repo",
    type=click.Path(exists=True, file_okay=False, dir_okay=True, path_type=Path),
    default=None,
    help="Ruta opcional a un clon local de dataton-lapaz-2026-punto-cero.",
)
def refresh_cmd(
    polite_delay: float,
    keep_snapshot_on_error: bool,
    only: str,
    data_dir: Path,
    catalogo_repo: Path | None,
    dataton_repo: Path | None,
) -> None:
    """Actualiza las instantáneas normalizadas, geometrías, manifiesto y reporte."""
    try:
        result = run_refresh(
            data_dir=data_dir,
            polite_delay=polite_delay,
            keep_snapshot_on_error=keep_snapshot_on_error,
            only=only.lower(),
            catalogo_repo=catalogo_repo,
            dataton_repo=dataton_repo,
        )
    except Exception as exc:
        click.echo(f"Error durante la actualización: {exc}", err=True)
        sys.exit(1)

    files = result["manifest"]["files"]
    preserved = result["reconciliation"].get("preserved_from_snapshot", [])
    click.echo(
        f"Actualización completada: {len(files)} conjuntos normalizados en {data_dir} "
        f"(preservados por error: {len(preserved)})."
    )
    for item in files:
        click.echo(f"  - {item['id']}: {item['rows']} filas ({item['bytes']} B)")


@main.command("build-odkn")
@click.option(
    "--data-dir",
    type=click.Path(path_type=Path),
    default=Path("data"),
    show_default=True,
)
@click.option(
    "--odkn-dir",
    type=click.Path(path_type=Path),
    default=Path("odkn"),
    show_default=True,
)
@click.option(
    "--generated-at",
    type=str,
    default=None,
    help="Marca temporal RFC3339 UTC opcional (por defecto usa data/manifest.json).",
)
def build_odkn_cmd(data_dir: Path, odkn_dir: Path, generated_at: str | None) -> None:
    """Genera o sincroniza el paquete federado ODKN v0.4 / OKF v0.3."""
    try:
        mod = importlib.import_module("lapaz_datos.build_odkn")
    except ModuleNotFoundError:
        click.echo("El módulo lapaz_datos.build_odkn aún no está instalado (hito M2).", err=True)
        sys.exit(1)

    build_fn = getattr(mod, "build_odkn_package", None) or getattr(mod, "main", None)
    if build_fn is None:
        click.echo("lapaz_datos.build_odkn no expone build_odkn_package ni main.", err=True)
        sys.exit(1)

    kwargs: dict[str, object] = {"data_dir": data_dir, "odkn_dir": odkn_dir}
    if "generated_at" in inspect.signature(build_fn).parameters:
        kwargs["generated_at"] = generated_at

    try:
        result = build_fn(**kwargs)
    except Exception as exc:
        click.echo(f"Error al generar el paquete ODKN: {exc}", err=True)
        sys.exit(1)

    if isinstance(result, dict):
        counts = result.get("counts", {})
        click.echo(
            f"Paquete ODKN generado en {odkn_dir} "
            f"(datasets={counts.get('datasets', 0)}, "
            f"classifications={counts.get('classifications', 0)}, "
            f"crosswalks={counts.get('crosswalks', 0)}, "
            f"variables={counts.get('variables', 0)}, "
            f"rules={counts.get('rules', 0)}, "
            f"computations={counts.get('computations', 0)}, "
            f"generated_at={result.get('generated_at', '')})."
        )


if __name__ == "__main__":
    main()
