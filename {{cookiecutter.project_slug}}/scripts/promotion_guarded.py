"""
Guarded promotion script:
- Runs eval flow (champion vs challenger) with required dataset.
- If eval passes (exit code 0), promotes target run_id to the requested alias.
- Optionally requires manual approval or Slack webhook confirmation.
"""

import argparse
import os
import subprocess
import sys
import requests


def run_eval(model_name: str, min_auc_delta: float, min_acc_delta: float, dataset_path: str):
    cmd = [
        sys.executable,
        "-m",
        "src.flows.eval",
        "run",
        "--model_name",
        model_name,
        "--min_auc_delta",
        str(min_auc_delta),
        "--min_acc_delta",
        str(min_acc_delta),
        "--dataset_path",
        dataset_path,
    ]
    return subprocess.run(cmd).returncode


def promote(run_id: str, to: str, model_name: str):
    cmd = [
        sys.executable,
        "-m",
        "src.flows.utils.promote",
        run_id,
        "--to",
        to,
    ]
    env = os.environ.copy()
    env["MODEL_NAME"] = model_name
    subprocess.run(cmd, check=True, env=env)


def notify_slack(message: str):
    webhook = os.getenv("SLACK_WEBHOOK_URL")
    if not webhook:
        return
    try:
        requests.post(webhook, json={"text": message}, timeout=5)
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    parser.add_argument("--to", default=None, help="champion|challenger")
    parser.add_argument("--model_name", default=os.getenv("MODEL_NAME", "my_model"))
    parser.add_argument("--min_auc_delta", type=float, default=0.0)
    parser.add_argument("--min_acc_delta", type=float, default=0.0)
    parser.add_argument("--dataset_path", required=True, help="CSV with f0,target for eval")
    parser.add_argument("--skip_eval", action="store_true")
    parser.add_argument("--auto_approve", action="store_true", help="skip manual prompt")
    args = parser.parse_args()

    if not args.skip_eval:
        rc = run_eval(args.model_name, args.min_auc_delta, args.min_acc_delta, args.dataset_path)
        if rc != 0:
            print("Eval failed; aborting promotion.")
            notify_slack(f":x: Promotion blocked for {args.model_name} run_id={args.run_id}")
            sys.exit(rc)

    if not (args.auto_approve or os.getenv("AUTO_APPROVE") == "1"):
        confirmation = input(
            f"Promote run_id={args.run_id} to {args.to or 'auto'}? (y/N): "
        ).strip().lower()
        if confirmation != "y":
            print("Promotion cancelled.")
            sys.exit(1)

    promote(args.run_id, args.to, args.model_name)
    notify_slack(f":white_check_mark: Promoted run_id={args.run_id} to {args.to or 'auto'}")


if __name__ == "__main__":
    main()
