"""Trace the concrete target used by parameterized scroll special rules.

The probe is read-only.  Keep it running while browsing scrolls; every
SetupScrollUI invocation is assigned a sequence number.  It reports the rule
record and the localization hash resolved by the game's normal renderer for
direct-hash, automatic-activation, object-reference, and preferred-drop paths.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import frida


MODULE = "Nioh3.exe"
SETUP_RVA = 0x111498C
LOCALIZE_RVA = 0x3B55E4
RULE_SELECTOR_RVA = 0x1028880
PARAMETERIZED_NAME_HASHES = (0x034BA650, 0x0378F7D2, 0x03606B44)
TARGET_CALLS = {
    0x1F0D7A4: "direct_hash",
    0x1F0D816: "automatic_activation",
    0x1F0D8CA: "object_reference",
    0x1F0D94C: "preferred_drop",
}

JS = r"""
'use strict';
const mod = Process.findModuleByName(%s);
const setup = mod.base.add(%d);
const localize = mod.base.add(%d);
const ruleSelector = mod.base.add(%d);
const parameterizedNames = new Set(%s);
const targetCalls = %s;
let active = false;
let sequence = 0;
let scroll = ptr(0);

function u16(address, offset) {
  try { return address.add(offset).readU16(); } catch (_) { return -1; }
}
function u32(address, offset) {
  try { return address.add(offset).readU32(); } catch (_) { return -1; }
}
function f32(address, offset) {
  try { return address.add(offset).readFloat(); } catch (_) { return null; }
}
function hex(value, width) {
  if (value < 0) return null;
  return '0x' + value.toString(16).padStart(width, '0');
}
function header(address) {
  try { return Array.from(new Uint8Array(address.add(0x10).readByteArray(0x18))); }
  catch (_) { return []; }
}
function describeRule(object) {
  const ruleId = u16(object, 0x00);
  const nameHash = u32(object, 0x0c);
  const parameterHash = u32(object, 0x10);
  const selectionKey = u16(object, 0x20);
  const automaticTargetId = u16(object, 0x30);
  const dropTargetId = u16(object, 0x32);
  return {
    rule_object: object.toString(),
    rule_id: ruleId,
    rule_id_hex: hex(ruleId, 4),
    name_hash: nameHash,
    name_hash_hex: hex(nameHash, 8),
    parameter_hash: parameterHash,
    parameter_hash_hex: hex(parameterHash, 8),
    rank_delta: f32(object, 0x14),
    raw_max: f32(object, 0x18),
    raw_at_1c: f32(object, 0x1c),
    selection_key: selectionKey,
    selection_key_hex: hex(selectionKey, 4),
    automatic_target_id: automaticTargetId,
    automatic_target_id_hex: hex(automaticTargetId, 4),
    drop_target_id: dropTargetId,
    drop_target_id_hex: hex(dropTargetId, 4),
    subtype: u16(object, 0x34),
    flags_36: u16(object, 0x36)
  };
}

Interceptor.attach(setup, {
  onEnter() {
    sequence++;
    active = true;
    scroll = this.context.r8;
    send({kind: 'scroll_setup', sequence: sequence, scroll: scroll.toString(),
          header: header(scroll)});
  },
  onLeave() {
    if (!active) return;
    send({kind: 'scroll_setup_end', sequence: sequence, scroll: scroll.toString()});
    active = false;
  }
});

// The generic rule-name localization call is the stable point at which RDI is
// the actual Entry-1116 object and R15 is the displayed slot index.
Interceptor.attach(localize, {
  onEnter() {
    if (!active) return;
    const object = this.context.rdi;
    const nameHash = this.context.rcx.toUInt32();
    if (!parameterizedNames.has(nameHash) || u32(object, 0x0c) !== nameHash) return;
    const event = describeRule(object);
    event.kind = 'runtime_rule_target';
    event.sequence = sequence;
    event.internal_slot = this.context.r15.toUInt32();
    event.slot = event.internal_slot - 9;
    send(event);
  }
});

Interceptor.attach(ruleSelector, {
  onEnter() {
    this.capture = active;
    if (!this.capture) return;
    this.seed = this.context.r8.toUInt32();
    this.output = ptr(0);
    try { this.output = this.context.rsp.add(0x28).readPointer(); } catch (_) {}
    const excluded = [];
    try {
      const begin = this.context.r9.readPointer();
      const end = this.context.r9.add(Process.pointerSize).readPointer();
      const length = end.sub(begin).toInt32();
      if (length >= 0 && length <= 0x1000 && (length & 1) === 0) {
        for (let offset = 0; offset < length; offset += 2)
          excluded.push(begin.add(offset).readU16());
      }
    } catch (_) {}
    send({kind: 'rule_selector_enter', sequence: sequence,
          seed: this.seed, seed_hex: hex(this.seed, 8),
          category: this.context.rcx.toUInt32() & 0xff,
          excluded_selection_keys: excluded,
          excluded_selection_keys_hex: excluded.map(value => hex(value, 4))});
  },
  onLeave() {
    if (!this.capture) return;
    const selected = [];
    if (!this.output.isNull()) {
      for (let index = 0; index < 3; index++) selected.push(u16(this.output, index * 2));
    }
    send({kind: 'rule_selector_leave', sequence: sequence,
          seed: this.seed, selected_selection_keys: selected,
          selected_selection_keys_hex: selected.map(value => hex(value, 4))});
  }
});

Object.keys(targetCalls).forEach(key => {
  const rva = Number(key);
  Interceptor.attach(mod.base.add(rva), {
    onEnter() {
      if (!active) return;
      const object = this.context.rdi;
      const event = describeRule(object);
      event.kind = 'resolved_rule_target';
      event.sequence = sequence;
      event.path = targetCalls[key];
      event.localization_hash = this.context.rcx.toUInt32();
      event.localization_hash_hex = hex(event.localization_hash, 8);
      send(event);
    }
  });
});

send({kind: 'ready', setup: setup.toString(), localize: localize.toString(),
      rule_selector: ruleSelector.toString(),
      target_calls: Object.keys(targetCalls).map(key => ({
        path: targetCalls[key], address: mod.base.add(Number(key)).toString()
      }))});
""" % (
    json.dumps(MODULE),
    SETUP_RVA,
    LOCALIZE_RVA,
    RULE_SELECTOR_RVA,
    json.dumps(PARAMETERIZED_NAME_HASHES),
    json.dumps(TARGET_CALLS),
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Trace concrete targets of parameterized scroll special rules"
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("tools/captures/scroll_rule_targets.json"),
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    device = frida.get_local_device()
    process = next(
        (item for item in device.enumerate_processes() if item.name.lower() == MODULE.lower()),
        None,
    )
    if process is None:
        print(f"ERROR: {MODULE} not found")
        return 1

    session = device.attach(process.pid)
    script = session.create_script(JS)
    events: list[dict] = []

    def on_message(message, _data):
        if message["type"] == "send":
            payload = message["payload"]
            events.append(payload)
            print(json.dumps(payload, ensure_ascii=False), flush=True)
        else:
            print(json.dumps(message, ensure_ascii=False), flush=True)

    script.on("message", on_message)
    script.load()
    print("Browse scrolls containing target rules; press Ctrl+C when finished.", flush=True)
    try:
        while True:
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(events, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        try:
            script.unload()
        except frida.InvalidOperationError:
            pass
        try:
            session.detach()
        except frida.InvalidOperationError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
