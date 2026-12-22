(function (root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.ExplodedViewerData = api;
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  // Pure data & geometry helpers for the Homepage 01 3D exploded view.
  // Matches the team's actual hardware: no standalone HUB board; bus
  // distribution is integrated into the trunk IMU board (IMU_TO_DXL v1.2, ID 200)
  // mounted on the inner face of the trunk battery backplate.

  const SCOPES = Object.freeze({
    all: Object.freeze({
      id: 'all',
      label: '整机',
      title: '整机装配与走线',
      hint: '15 颗舵机串联双腿、头颈与嘴部，经躯干 IMU 分线板统一分配电源与总线。',
      jointIds: Object.freeze([20, 21, 22, 23, 24, 10, 11, 12, 13, 14, 30, 31, 32, 33, 34]),
      camera: Object.freeze({ yaw: -0.52, pitch: 0.24, radius: 0.50 })
    }),
    trunk: Object.freeze({
      id: 'trunk',
      label: '躯干',
      title: '躯干 · IMU 分线板与电池',
      hint: '躯干外壳、底座、NP-F 电池、集成四路分线的躯干 IMU（ID 200）及左右髋偏航舵机 10 / 20。',
      jointIds: Object.freeze([10, 20]),
      camera: Object.freeze({ yaw: -0.68, pitch: 0.22, radius: 0.25 })
    }),
    legs: Object.freeze({
      id: 'legs',
      label: '双腿',
      title: '双腿 · 左 20–24 / 右 10–14',
      hint: '左右对称五自由度双腿：髋偏航、侧摆、俯仰、膝关节与踝关节串联走线。',
      jointIds: Object.freeze([20, 21, 22, 23, 24, 10, 11, 12, 13, 14]),
      camera: Object.freeze({ yaw: -0.45, pitch: 0.16, radius: 0.34 })
    }),
    head: Object.freeze({
      id: 'head',
      label: '头颈',
      title: '头颈 · 30–34 与主控板',
      hint: '颈俯仰 30 → 头俯仰 31 → 转向 32 → 侧摆 33 → 嘴部 34，连接头腔内 HAT 与 Radxa ZERO 3W。',
      jointIds: Object.freeze([30, 31, 32, 33, 34]),
      camera: Object.freeze({ yaw: -0.78, pitch: 0.22, radius: 0.27 })
    })
  });

  const JOINT_LABELS = Object.freeze({
    20: '左髋偏航',
    21: '左髋侧摆',
    22: '左髋俯仰',
    23: '左膝关节',
    24: '左踝关节',
    10: '右髋偏航',
    11: '右髋侧摆',
    12: '右髋俯仰',
    13: '右膝关节',
    14: '右踝关节',
    30: '颈部俯仰',
    31: '头部俯仰',
    32: '头部偏航',
    33: '头部侧摆',
    34: '鸭嘴开合'
  });

  const MESH_NAMES = Object.freeze({
    right_shell: '右躯干外壳',
    trunk_base: '躯干底座',
    left_shell: '左躯干外壳',
    yaw2roll: '髋部连接件',
    bearing_roll: '髋部轴承支架',
    hip_l: '髋部支架',
    upper_leg_left: '左上腿外壳',
    upper_leg_right: '右上腿外壳',
    leg: '小腿结构件',
    ankle_left: '左踝支架',
    ankle_right: '右踝支架',
    foot_left: '左脚掌',
    foot_right: '右脚掌',
    sole_left: '左脚底',
    sole_right: '右脚底',
    neck: '颈部侧板',
    neck_pitch: '颈部俯仰连接件',
    yaw_roll_motion: '头部转向连接件',
    face_part: '面部壳体',
    top_head_shell: '头盖',
    bottom_head_shell: '头部底壳',
    jaw: '下颌',
    jaw_soft: '嘴部软垫',
    soft_mouth_top: '上嘴软垫',
    noenoeil: '眼部外饰件',
    lens: '摄像头镜头',
    np_f970: '电池包',
    xl330: '关节舵机'
  });

  const SHELL_MESHES = new Set([
    'left_shell', 'right_shell',
    'upper_leg_left', 'upper_leg_right', 'leg',
    'face_part', 'top_head_shell', 'bottom_head_shell'
  ]);

  const ORANGE_MESHES = new Set([
    'sole_left', 'sole_right', 'foot_left', 'foot_right',
    'jaw', 'jaw_soft', 'soft_mouth_top'
  ]);

  const PRINTED_MESHES = new Set([
    'right_shell', 'trunk_base', 'left_shell',
    'yaw2roll', 'bearing_roll', 'hip_l',
    'upper_leg_left', 'upper_leg_right', 'leg',
    'ankle_left', 'ankle_right', 'foot_left', 'foot_right', 'sole_left', 'sole_right',
    'neck', 'neck_pitch', 'yaw_roll_motion',
    'face_part', 'top_head_shell', 'bottom_head_shell',
    'jaw', 'jaw_soft', 'soft_mouth_top', 'noenoeil',
    'np_f970'
  ]);

  // Root-frame (+X forward, +Y left, +Z up) explosion offsets in meters.
  function separationVector(meshName, centerY) {
    if (!PRINTED_MESHES.has(meshName)) return null;
    const side = centerY < 0 ? -1 : 1;
    switch (meshName) {
      case 'right_shell': return [-0.014, -0.075, 0.024];
      case 'left_shell': return [-0.014, 0.075, 0.024];
      case 'trunk_base': return [0.025, 0, -0.034];
      case 'np_f970': return [-0.088, 0, 0.010];
      case 'yaw2roll': return [0.024, side * 0.067, -0.008];
      case 'bearing_roll': return [0.030, side * 0.096, -0.012];
      case 'hip_l': return [0.012, side * 0.116, -0.014];
      case 'upper_leg_left':
      case 'upper_leg_right': return [-0.025, side * 0.145, -0.017];
      case 'leg': return [-0.060, side * 0.132, -0.027];
      case 'sole_left':
      case 'sole_right': return [-0.030, side * 0.132, -0.092];
      case 'foot_left':
      case 'foot_right': return [0.023, side * 0.132, -0.060];
      case 'ankle_left':
      case 'ankle_right': return [-0.052, side * 0.123, -0.019];
      case 'neck': return [0, side * 0.067, 0.033];
      case 'neck_pitch': return [-0.072, 0, 0.058];
      case 'yaw_roll_motion': return [-0.044, -0.024, 0.076];
      case 'face_part': return [0.098, 0, 0.042];
      case 'jaw_soft': return [0.074, 0, -0.039];
      case 'top_head_shell': return [-0.012, 0, 0.105];
      case 'soft_mouth_top': return [0.078, 0, 0.016];
      case 'noenoeil': return [0.155, 0, 0.044];
      case 'jaw': return [0.090, 0, -0.012];
      case 'bottom_head_shell': return [-0.060, 0.020, -0.028];
      default: return null;
    }
  }

  const SERVO_GEOM_MAP = Object.freeze({
    '0:2': 20,
    '0:4': 10,
    '1:1': 21,
    '3:2': 22,
    '3:1': 23,
    '4:1': 24,
    '6:1': 30,
    '6:2': 31,
    '8:1': 32,
    '9:4': 33,
    '9:2': 34,
    '10:1': 11,
    '12:2': 12,
    '12:0': 13,
    '13:0': 14
  });

  // Return the list of isolated views each body belongs to.
  // Hip yaw servos (10/20) sit on body 0 so they appear in both 'trunk' and 'legs'.
  function scopesForPart(bodyIndex, jointId) {
    if (jointId === 10 || jointId === 20) return ['trunk', 'legs'];
    if (bodyIndex === 0) return ['trunk'];
    if ((bodyIndex >= 1 && bodyIndex <= 5) || (bodyIndex >= 10 && bodyIndex <= 14)) return ['legs'];
    if ((bodyIndex >= 6 && bodyIndex <= 9) || bodyIndex === 15) return ['head'];
    return ['trunk'];
  }

  function scopesForJoint(jointId) {
    if (jointId === 10 || jointId === 20) return ['trunk', 'legs'];
    if ((jointId >= 21 && jointId <= 24) || (jointId >= 11 && jointId <= 14)) return ['legs'];
    if (jointId >= 30 && jointId <= 34) return ['head'];
    return ['trunk'];
  }

  // Internal electronics matching the team's actual hardware:
  // - Integrated trunk IMU + 4-port bus distributor (IMU_TO_DXL v1.2, ID 200)
  //   mounted vertically on the front/inner face of the battery backplate.
  // - Head HAT + Radxa ZERO 3W stack behind face_part.
  // - No separate HUB board.
  const ELECTRONICS = Object.freeze({
    imu: Object.freeze({
      id: 'imu',
      label: '躯干 IMU 分线板（ID 200）',
      shortLabel: 'IMU',
      size: Object.freeze([0.0022, 0.025, 0.026]),
      color: 0x1e262b,
      scopes: Object.freeze(['trunk']),
      detail: 'IMU_TO_DXL v1.2 · 固定在电池背板内侧，集成四路 3-pin 总线分线功能。'
    }),
    hat: Object.freeze({
      id: 'hat',
      label: 'HAT 供电与通信板',
      shortLabel: 'HAT',
      size: Object.freeze([0.0024, 0.056, 0.028]),
      color: 0x208778,
      scopes: Object.freeze(['head']),
      detail: '位于鸭脸后侧，连接 ZERO 3W 与单线半双工舵机总线，提供 5V 降压供电。'
    }),
    zero: Object.freeze({
      id: 'zero',
      label: 'Radxa ZERO 3W',
      shortLabel: 'ZERO',
      size: Object.freeze([0.0024, 0.056, 0.028]),
      color: 0x286d9a,
      scopes: Object.freeze(['head']),
      detail: '主控板，运行 robotd / mediad / configd 与 50 Hz 运控策略。'
    })
  });

  // 3-conductor bus signal colors: Black = GND, Red = VIN/Power, White = DATA.
  const SIGNAL_COLORS = Object.freeze({
    gnd: 0x3b4449,
    power: 0xd85a4e,
    data: 0xe6e8df
  });

  // Daisy-chain wiring routes converging directly onto the integrated trunk IMU board.
  const WIRE_SEGMENTS = Object.freeze([
    // Battery -> integrated trunk IMU board (2-core power)
    Object.freeze({ id: 'battery-imu', from: 'battery', to: 'imu-top-l', signals: ['gnd', 'power'], scopes: ['trunk'], label: '电池 → 躯干 IMU 分线板供电', arch: [0.002, 0.004, 0.016] }),

    // Left leg daisy chain: IMU left port -> 20 -> 21 -> 22 -> 23 -> 24
    Object.freeze({ id: 'imu-20', from: 'imu-left', to: 20, signals: ['gnd', 'power', 'data'], scopes: ['trunk', 'legs'], label: 'IMU 分线板 → 左髋 20', arch: [0.003, 0.008, 0.006] }),
    Object.freeze({ id: 'servo-20-21', from: 20, to: 21, signals: ['gnd', 'power', 'data'], scopes: ['legs'], label: '20 → 21 左髋总线', arch: [-0.008, 0.012, 0] }),
    Object.freeze({ id: 'servo-21-22', from: 21, to: 22, signals: ['gnd', 'power', 'data'], scopes: ['legs'], label: '21 → 22 左髋总线', arch: [-0.004, 0.012, 0.008] }),
    Object.freeze({ id: 'servo-22-23', from: 22, to: 23, signals: ['gnd', 'power', 'data'], scopes: ['legs'], label: '22 → 23 左大腿总线', arch: [-0.004, 0.012, 0] }),
    Object.freeze({ id: 'servo-23-24', from: 23, to: 24, signals: ['gnd', 'power', 'data'], scopes: ['legs'], label: '23 → 24 左小腿总线', arch: [-0.010, 0.008, 0] }),

    // Right leg daisy chain: IMU right port -> 10 -> 11 -> 12 -> 13 -> 14
    Object.freeze({ id: 'imu-10', from: 'imu-right', to: 10, signals: ['gnd', 'power', 'data'], scopes: ['trunk', 'legs'], label: 'IMU 分线板 → 右髋 10', arch: [0.003, -0.008, 0.006] }),
    Object.freeze({ id: 'servo-10-11', from: 10, to: 11, signals: ['gnd', 'power', 'data'], scopes: ['legs'], label: '10 → 11 右髋总线', arch: [-0.008, -0.012, 0] }),
    Object.freeze({ id: 'servo-11-12', from: 11, to: 12, signals: ['gnd', 'power', 'data'], scopes: ['legs'], label: '11 → 12 右髋总线', arch: [-0.004, -0.012, 0.008] }),
    Object.freeze({ id: 'servo-12-13', from: 12, to: 13, signals: ['gnd', 'power', 'data'], scopes: ['legs'], label: '12 → 13 右大腿总线', arch: [-0.004, -0.012, 0] }),
    Object.freeze({ id: 'servo-13-14', from: 13, to: 14, signals: ['gnd', 'power', 'data'], scopes: ['legs'], label: '13 → 14 右小腿总线', arch: [-0.010, -0.008, 0] }),

    // Head & neck daisy chain: IMU top port -> 30 -> 31 -> 32 -> 33 -> 34 -> HAT
    Object.freeze({ id: 'imu-30', from: 'imu-top-r', to: 30, signals: ['gnd', 'power', 'data'], scopes: ['trunk', 'head'], label: 'IMU 分线板 → 颈部 30', arch: [0.008, -0.006, 0.018] }),
    Object.freeze({ id: 'servo-30-31', from: 30, to: 31, signals: ['gnd', 'power', 'data'], scopes: ['head'], label: '30 → 31 颈部总线', arch: [-0.014, -0.006, 0] }),
    Object.freeze({ id: 'servo-31-32', from: 31, to: 32, signals: ['gnd', 'power', 'data'], scopes: ['head'], label: '31 → 32 颈部总线', arch: [-0.014, -0.008, 0.004] }),
    Object.freeze({ id: 'servo-32-33', from: 32, to: 33, signals: ['gnd', 'power', 'data'], scopes: ['head'], label: '32 → 33 头部总线', arch: [-0.010, -0.012, 0.006] }),
    Object.freeze({ id: 'servo-33-34', from: 33, to: 34, signals: ['gnd', 'power', 'data'], scopes: ['head'], label: '33 → 34 嘴部总线', arch: [0.004, 0.014, -0.008] }),
    Object.freeze({ id: 'servo-34-hat', from: 34, to: 'hat', signals: ['gnd', 'power', 'data'], scopes: ['head'], label: '34 → HAT 总线', arch: [0.006, 0.010, 0.010] })
  ]);

  const VIEW_PRESETS = Object.freeze({
    front: Object.freeze({ label: '正面', yaw: 0, pitch: 0.14 }),
    side: Object.freeze({ label: '侧面', yaw: -Math.PI / 2, pitch: 0.14 }),
    back: Object.freeze({ label: '背面', yaw: Math.PI, pitch: 0.16 }),
    top: Object.freeze({ label: '俯视', yaw: 0, pitch: 1.32 })
  });

  return {
    SCOPES,
    JOINT_LABELS,
    MESH_NAMES,
    SHELL_MESHES,
    ORANGE_MESHES,
    PRINTED_MESHES,
    SERVO_GEOM_MAP,
    ELECTRONICS,
    SIGNAL_COLORS,
    WIRE_SEGMENTS,
    VIEW_PRESETS,
    separationVector,
    scopesForPart,
    scopesForJoint
  };
});
