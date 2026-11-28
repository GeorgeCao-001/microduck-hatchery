# Copyright 2026 ftservo
# Licensed under the Apache License, Version 2.0.
# HD1910 actuator adapted from ftservo/ftservo-bam commit
# 4f7c0b0de3debf9c1ab254fc9654676e8aab9317, bam/feetech/actuator.py.
"""Workspace-local Feetech HD1910 controller for the shared BAM M6 engine.

Only adds the lowercase JSON key to this process's actuator registry; shared
package files and the existing STS3215 controller are untouched.
"""

from dataclasses import dataclass

from bam.actuator import VoltageControlledActuator
from bam.actuators import actuators
from bam.parameter import Parameter
from bam.testbench import Pendulum


from .friction_dr_bam import FrictionDRBamActuator, FrictionDRBamActuatorCfg

FTSERVO_BAM_COMMIT = "4f7c0b0de3debf9c1ab254fc9654676e8aab9317"


class HD1910Actuator(VoltageControlledActuator):
    """Manufacturer's HD1910 P-only firmware model, with no goal slew limiter."""

    def __init__(self, testbench_class=Pendulum):
        super().__init__(
            testbench_class, vin=7.4, kp=32, error_gain=0.163, max_pwm=0.97,
        )

    def initialize(self):
        self.model.kt = Parameter(0.61, 0.3, 1.0)
        self.model.R = Parameter(5, 2.0, 7.0)
        self.model.armature = Parameter(0.001, 0.0001, 0.007)

    def get_extra_inertia(self):
        return self.model.armature.value


def _make_hd1910():
    return HD1910Actuator(Pendulum)


def register_hd1910_actuator():
    """Correct upstream's HD1910/hd1910 key mismatch without replacing entries."""
    existing = actuators.get("hd1910")
    if existing is not None and existing is not _make_hd1910:
        raise ValueError("A different hd1910 BAM actuator is already registered")
    actuators["hd1910"] = _make_hd1910


class HD1910BamActuator(FrictionDRBamActuator):
    """M6 friction follows ftservo's strict drive/backdrive and sign masks."""

    def _compute_friction_budget(self, motor_torque, external_torque, stribeck_coeff):
        p = self._bam_model
        # Manufacturer M6: quadratic friction only with opposing torque signs;
        # neither direction applies at equal torque magnitudes.
        drive = (external_torque.abs() < motor_torque.abs()).to(motor_torque.dtype)
        backdrive = (external_torque.abs() > motor_torque.abs()).to(motor_torque.dtype)
        opposing = external_torque.sign() != motor_torque.sign()
        budget = (
            p.friction_base.value
            + (external_torque * p.load_friction_external.value
               - motor_torque * p.load_friction_motor.value).abs()
            + stribeck_coeff * (
                p.friction_stribeck.value
                + (external_torque * p.load_friction_external_stribeck.value
                   - motor_torque * p.load_friction_motor_stribeck.value).abs()
                + opposing * (
                    drive * p.load_friction_external_quad.value * external_torque.abs().square()
                    + backdrive * p.load_friction_motor_quad.value * motor_torque.abs().square()
                )
            )
        )
        fs = getattr(self, "friction_scale", None)
        return budget if fs is None else budget * fs


@dataclass(kw_only=True)
class HD1910BamActuatorCfg(FrictionDRBamActuatorCfg):
    """Use the manufacturer's controller with BAM-native friction randomization."""

    def __post_init__(self):
        register_hd1910_actuator()
        super().__post_init__()
        # This wrapper implements M6 specifically; keep the source JSON intact.
        import json
        from pathlib import Path
        data = json.loads(Path(self._resolved_json_path).read_text())
        if data["model"] != "m6" or data["actuator"] != "hd1910":
            raise ValueError("HD1910BamActuatorCfg requires the hd1910 M6 parameter file")

    def build(self, entity, target_ids, target_names):
        return HD1910BamActuator(self, entity, target_ids, target_names)
