from rich.console import Console
from rich.panel import Panel
import os
from mlflow.tracking import MlflowClient

console = Console()

def get_alias(client, model_name: str, alias: str):
    """Returns the version associated with the alias or None."""
    try:
        return client.get_model_version_by_alias(model_name, alias)
    except Exception:
        return None

def find_by_run_id(client, model_name: str, run_id: str):
    """Safely searches for a version by run_id."""
    versions = client.search_model_versions(f"name='{model_name}'")
    for v in versions:
        if v.run_id == run_id:
            return v
    return None

def detect_aliases(client, model_name: str, version: str):
    """Detects ALL real aliases associated with the model version."""
    aliases = []
    for alias in ["champion", "challenger", "veteran"]:
        try:
            v = client.get_model_version_by_alias(model_name, alias)
            if v and str(v.version) == str(version):
                aliases.append(alias)
        except Exception:
            pass
    return aliases

def promote(run_id: str, model_name: str, to: str | None):
    tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "localhost:5000")
    client = MlflowClient(tracking_uri=tracking_uri)

    target = find_by_run_id(client, model_name, run_id)
    if not target:
        print(Panel(f"[red]Run ID '{run_id}' not found in the Model Registry.[/red]"))

    console.print(f"\nTarget model: [bold]{model_name}[/bold] v{target.version}")

    champion = get_alias(client, model_name, "champion")
    challenger = get_alias(client, model_name, "challenger")
    veteran = get_alias(client, model_name, "veteran")

    target_aliases = detect_aliases(client, model_name, target.version)

    if to is None:
        if "challenger" in target_aliases:
            to = "champion"
        elif "champion" in target_aliases:
            console.print(Panel("[red]This model is already the champion![/red]"))
            raise SystemExit(1)
        else:
            to = "challenger"

    if to == "champion" and not target_aliases:
        console.print(
            Panel(
                "[red]Models without an alias cannot be promoted directly to 'champion'.[/red]\n"
                "Use first: [yellow]axiom promote <run_id> --to challenger[/yellow]"
            )
        )
        raise SystemExit(1)

    if to == "challenger":
        msg = (
            "This model will be promoted to [bold]CHALLENGER[/bold].\n"
            "It will enter shadow/canary testing."
        )
        console.print(Panel(msg))

        if challenger:
            client.delete_registered_model_alias(model_name, "challenger")

        client.set_registered_model_alias(
            model_name,
            version=target.version,
            alias="challenger",
        )

        console.print(
            Panel(
                f"[green]New challenger set![/green]\nversion={target.version}",
                border_style="green",
            )
        )
        return

    if to == "champion":
        msg = (
            "This model will be promoted to [bold]CHAMPION[/bold], entering production.\n"
            "The current champion (if it exists) will be moved to 'veteran'."
        )
        console.print(Panel(msg))

        if veteran:
            client.delete_registered_model_alias(model_name, "veteran")

        if champion:
            client.delete_registered_model_alias(model_name, "champion")
            client.set_registered_model_alias(
                model_name,
                version=champion.version,
                alias="veteran",
            )

        client.set_registered_model_alias(
            model_name,
            version=target.version,
            alias="champion",
        )

        if challenger and str(challenger.version) == str(target.version):
            client.delete_registered_model_alias(model_name, "challenger")

        console.print(
            Panel(
                f"[green]New CHAMPION set![/green]\nversion={target.version}",
                border_style="green",
            )
        )
        return

    console.print(Panel(f"[red]Invalid target: {to}[/red]"))
    raise SystemExit(1)
