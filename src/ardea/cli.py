"""ARDEA command-line interface.

The mandated entry point is ``python run.py --country SG --pillar 6`` (see the
Quick-Start README). This module backs both that wrapper and the installed
``ardea`` console script.

NOTE: no ``from __future__ import annotations`` here — Typer introspects the
runtime parameter types to build the CLI, and stringized annotations break that.
"""

from pathlib import Path

import typer

from ardea.adapters.llm import LlmUnreachableError
from ardea.config import get_settings
from ardea.container import UnknownLlmProfileError, build_container
from ardea.domain.countries import UnknownCountryError, normalize_country
from ardea.domain.models import Pillar
from ardea.pipeline import MAX_PROVISION_CHARS, run_pipeline, run_pipeline_text, write_outputs

app = typer.Typer(add_completion=False, help="ARDEA — RDTII Pillar 6/7 evidence engine.")


@app.command()
def run(
    country: str = typer.Option(..., "--country", "-c", help="Economy name or code (e.g. SG)."),
    pillar: int = typer.Option(6, "--pillar", "-p", help="RDTII pillar: 6 or 7."),
    taxonomy: str | None = typer.Option(None, "--taxonomy", help="guide | template."),
    llm: str | None = typer.Option(
        None, "--llm", help="Override the LLM profile (e.g. stub, deepseek)."
    ),
    text: str | None = typer.Option(
        None, "--text", help="Map a pasted provision directly (Zone-2), skipping discovery."
    ),
    out: Path = typer.Option(Path("data/outputs"), "--out", help="Output directory."),
) -> None:
    """Discover -> extract -> map -> verify -> export for one economy + pillar.

    With ``--text`` the discovery crawl is skipped and the supplied clause is mapped
    directly (raw-provision input mode)."""
    try:
        code = normalize_country(country)
    except UnknownCountryError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    if pillar not in (6, 7):
        typer.secho("--pillar must be 6 or 7", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    if text is not None and not text.strip():
        typer.secho("--text was empty", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    # Bound the paste so an oversized clause can't drive uncapped per-chunk LLM calls.
    if text is not None and len(text) > MAX_PROVISION_CHARS:
        typer.secho(f"--text exceeds {MAX_PROVISION_CHARS} chars", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)

    settings = get_settings()
    overrides: dict[str, str] = {}
    if llm:
        overrides["llm"] = llm
    if taxonomy:
        overrides["taxonomy"] = taxonomy
    if overrides:
        settings = settings.model_copy(update=overrides)

    try:
        container = build_container(settings, taxonomy=taxonomy or settings.taxonomy)
    except UnknownLlmProfileError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc

    try:
        result = (
            run_pipeline_text(container, code, Pillar(pillar), text)
            if text is not None
            else run_pipeline(container, code, Pillar(pillar))
        )
    except LlmUnreachableError as exc:
        # A self-hosted endpoint (ARDEA_LLM=ollama/vllm) with nothing listening —
        # one actionable line, not a transport traceback.
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    paths = write_outputs(result, out / f"{code}_P{pillar}")

    typer.secho(
        f"\n✓ {code} · Pillar {pillar} · taxonomy={result.taxonomy_profile} "
        f"· model={result.cost.model_version}",
        fg=typer.colors.GREEN,
    )
    typer.echo(
        f"  rows={len(result.rows)}  new_evidence={result.new_evidence_count}  "
        f"sources={len(result.sources)}  cost=${result.cost.usd:.4f}  "
        f"({result.cost.seconds:.2f}s)"
    )
    if result.baseline_discrepancies:
        typer.echo(
            f"  baseline error-check: {len(result.baseline_discrepancies)} discrepancy(ies) "
            f"in the Round-1 inventory (see {code}_baseline_discrepancies.csv)"
        )
    for name, path in paths.items():
        typer.echo(f"  {name:14s} -> {path}")


if __name__ == "__main__":  # pragma: no cover
    app()
