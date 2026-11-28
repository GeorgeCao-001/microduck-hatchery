"""Train from either an actor-only transfer or an exact local checkpoint.

The stock ``train`` command treats ``--agent.resume True`` as an exact resume:
it restores actor, critic, optimizer, iteration counter and environment
curriculum state.  That is right for resuming the same task, but wrong for
transferring a walking policy into a different task such as SitStand.

This wrapper keeps the normal mjlab CLI and logging behaviour while allowing
an explicit local checkpoint path. ``--warmstart-checkpoint`` loads only the
actor for cross-task transfer. ``--resume-checkpoint`` performs a full resume
for the same task, including the critic, optimizer, iteration and curriculum.

Example:
    python scripts/train_actor_warmstart.py \
      --warmstart-checkpoint /absolute/path/to/model_3500.pt \
      Mjlab-SitStand-Flat-MicroDuck \
      --agent.resume True --agent.max-iterations 3000
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import torch


def _parse_checkpoint_arg() -> tuple[Path, bool]:
    parser = argparse.ArgumentParser(add_help=False)
    checkpoint_group = parser.add_mutually_exclusive_group(required=True)
    checkpoint_group.add_argument("--warmstart-checkpoint", type=Path)
    checkpoint_group.add_argument("--resume-checkpoint", type=Path)
    args, forwarded = parser.parse_known_args()
    actor_only = args.warmstart_checkpoint is not None
    checkpoint_arg = args.warmstart_checkpoint if actor_only else args.resume_checkpoint
    assert checkpoint_arg is not None
    checkpoint = checkpoint_arg.expanduser().resolve()
    if not checkpoint.is_file():
        parser.error(f"checkpoint does not exist: {checkpoint}")

    # mjlab's trainer reads sys.argv itself. Remove this wrapper's option and
    # require its usual resume gate so its normal checkpoint flow is entered.
    if "--agent.resume" not in forwarded:
        forwarded.extend(("--agent.resume", "True"))
    sys.argv = [sys.argv[0], *forwarded]
    return checkpoint, actor_only


def main() -> None:
    checkpoint, actor_only = _parse_checkpoint_arg()

    import mjlab.scripts.train as train_module
    if actor_only:
        from mjlab.rl.runner import MjlabOnPolicyRunner

        def actor_only_load(
            self: MjlabOnPolicyRunner,
            path: str,
            load_cfg: dict | None = None,
            strict: bool = True,
            map_location: str | None = None,
        ) -> dict:
            """Load the policy actor, leaving critic/optimizer/curriculum fresh."""
            del load_cfg
            loaded = torch.load(path, map_location=map_location, weights_only=False)
            actor_state = loaded.get("actor_state_dict")
            if not isinstance(actor_state, dict):
                raise ValueError(
                    "Actor-only warm start requires an rsl_rl 5 checkpoint with "
                    "'actor_state_dict'."
                )

            # rsl_rl 4 checkpoints called the learned action-scale parameter ``std``.
            actor_state = dict(actor_state)
            if "std" in actor_state:
                actor_state["distribution.std_param"] = actor_state.pop("std")
            if "log_std" in actor_state:
                actor_state["distribution.log_std_param"] = actor_state.pop("log_std")

            self.alg.load(
                {"actor_state_dict": actor_state},
                load_cfg={
                    "actor": True,
                    "critic": False,
                    "optimizer": False,
                    "iteration": False,
                    "rnd": False,
                },
                strict=strict,
            )
            print(
                "[INFO] Actor-only warm start loaded: "
                f"{path} (critic, optimizer, iteration and curriculum reset)"
            )
            return {}

        # SitStand's registered MicroduckOnPolicyRunner inherits this method.
        MjlabOnPolicyRunner.load = actor_only_load
    else:
        print(f"[INFO] Full checkpoint resume requested: {checkpoint}")

    # The standard trainer has no absolute local checkpoint option; supplying
    # this path here retains all of its normal task/config/logging behaviour.
    train_module.get_checkpoint_path = lambda *_args, **_kwargs: checkpoint
    train_module.main()


if __name__ == "__main__":
    main()
