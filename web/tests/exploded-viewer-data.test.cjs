'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const data = require('../prototype/exploded-viewer-data.js');
const model = JSON.parse(
  fs.readFileSync(path.join(__dirname, '../prototype/assets/microduck-reference/model.json'), 'utf8')
);

test('all printed meshes in model.json have finite non-zero separation vectors', () => {
  const meshNames = Object.keys(model.meshes);
  const nonPrinted = new Set(['xl330', 'lens']);

  for (const name of meshNames) {
    assert.ok(data.MESH_NAMES[name], `missing Chinese label for mesh "${name}"`);
    if (nonPrinted.has(name)) {
      assert.equal(data.separationVector(name, 0.05), null);
      continue;
    }
    for (const sideY of [-0.05, 0.05]) {
      const vec = data.separationVector(name, sideY);
      assert.ok(Array.isArray(vec) && vec.length === 3, `missing vector for "${name}"`);
      assert.ok(vec.every(Number.isFinite), `non-finite vector for "${name}"`);
      const len = Math.hypot(vec[0], vec[1], vec[2]);
      assert.ok(len > 0.01, `separation vector too small for "${name}": ${len}`);
    }
  }
});

test('all 15 servo geoms in model.json map to unique physical joint IDs', () => {
  const expectedIds = [10, 11, 12, 13, 14, 20, 21, 22, 23, 24, 30, 31, 32, 33, 34];
  const found = [];

  model.bodies.forEach((body, bodyIndex) => {
    body.geoms.forEach((geom, geomIndex) => {
      if (geom.mesh === 'xl330') {
        const key = `${bodyIndex}:${geomIndex}`;
        const jointId = data.SERVO_GEOM_MAP[key];
        assert.ok(Number.isInteger(jointId), `unmapped xl330 geom at ${key}`);
        found.push(jointId);
      }
    });
  });

  found.sort((a, b) => a - b);
  assert.deepEqual(found, expectedIds);
  for (const id of expectedIds) {
    assert.ok(data.JOINT_LABELS[id], `missing joint label for #${id}`);
  }
});

test('wiring topology integrates bus distribution on trunk IMU without standalone HUB', () => {
  assert.equal(data.ELECTRONICS.hub, undefined);
  assert.ok(data.ELECTRONICS.imu);
  assert.deepEqual(Object.keys(data.SCOPES), ['all', 'trunk', 'legs', 'head']);

  const endpoints = new Set();
  for (const seg of data.WIRE_SEGMENTS) {
    endpoints.add(seg.from);
    endpoints.add(seg.to);
    assert.ok(seg.signals.length >= 2 && seg.signals.length <= 3);
    for (const sig of seg.signals) {
      assert.ok(data.SIGNAL_COLORS[sig], `unknown signal color "${sig}"`);
    }
  }
  for (const required of [
    'battery', 'imu-top-l', 'imu-top-r', 'imu-left', 'imu-right', 'hat',
    10, 11, 12, 13, 14, 20, 21, 22, 23, 24, 30, 31, 32, 33, 34
  ]) {
    assert.ok(endpoints.has(required), `wire topology missing endpoint ${required}`);
  }
});
