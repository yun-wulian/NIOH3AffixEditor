"""Capture the small intermediate arrays used to order scroll enemy names.

The hook is deliberately narrow and read-only.  It observes the common enemy
post-processing routine immediately before and after it assigns display-slot
metadata.  No Stalker, memory scan, or game-memory write is used.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import frida


MODULE = "Nioh3.exe"
SETUP_RVA = 0x111498C
COMMON_ENTER_RVA = 0x102B533
# At this instruction R13 has just been restored from [RBP-0x18].
COMMON_LEAVE_RVA = 0x102BE4B
LOCALIZE_RVA = 0x3B55E4

JS = r"""
'use strict';
const mod = Process.findModuleByName(%(module)s);
const setup = mod.base.add(%(setup)d);
const commonEnter = mod.base.add(%(common_enter)d);
const commonLeave = mod.base.add(%(common_leave)d);
const localize = mod.base.add(%(localize)d);
const stateByThread = new Map();
let selectedSeed = null;
let displayHashes = [];

function hex(value, width) {
  return '0x' + value.toString(16).padStart(width, '0');
}

function safeBytes(address, length) {
  try { return Array.from(new Uint8Array(address.readByteArray(length))); }
  catch (_) { return []; }
}

function readVector(address, stride, limit) {
  const result = {address: address.toString(), stride: stride, records: []};
  try {
    const begin = address.readPointer();
    const end = address.add(Process.pointerSize).readPointer();
    result.begin = begin.toString();
    result.end = end.toString();
    const byteLength = end.sub(begin).toInt32();
    if (byteLength < 0 || byteLength %% stride !== 0) {
      result.error = 'invalid vector byte length ' + byteLength;
      return result;
    }
    const count = Math.min(byteLength / stride, limit);
    result.count = byteLength / stride;
    for (let index = 0; index < count; index++) {
      const item = begin.add(index * stride);
      result.records.push({index: index, address: item.toString(), bytes: safeBytes(item, stride)});
    }
    if (result.count > limit) result.truncated = true;
  } catch (error) { result.error = String(error); }
  return result;
}

function readGroups(container) {
  const result = {container: container.toString(), groups: []};
  try {
    const begin = container.readPointer();
    const end = container.add(Process.pointerSize).readPointer();
    result.begin = begin.toString();
    result.end = end.toString();
    const byteLength = end.sub(begin).toInt32();
    if (byteLength < 0 || byteLength %% 0x28 !== 0) {
      result.error = 'invalid group-vector byte length ' + byteLength;
      return result;
    }
    const count = Math.min(byteLength / 0x28, 8);
    result.count = byteLength / 0x28;
    for (let index = 0; index < count; index++) {
      const group = begin.add(index * 0x28);
      result.groups.push({
        index: index,
        address: group.toString(),
        header: safeBytes(group, 0x28),
        output_records: readVector(group, 0x14, 32)
      });
    }
  } catch (error) { result.error = String(error); }
  return result;
}

Interceptor.attach(setup, {
  onEnter() {
    try {
      selectedSeed = this.context.r8.add(0x20).readU32() & 0x0fffffff;
      displayHashes = [];
    }
    catch (_) { selectedSeed = null; }
  }
});

Interceptor.attach(commonEnter, {
  onEnter() {
    const tid = Process.getCurrentThreadId();
    let environmentKey = null;
    try { environmentKey = this.context.rsp.add(0x38).readU8(); } catch (_) {}
    const event = {
      kind: 'enemy_display_common_enter',
      thread_id: tid,
      seed: selectedSeed,
      seed_hex: selectedSeed === null ? null : hex(selectedSeed, 8),
      environment_key: environmentKey,
      environment_key_hex: environmentKey === null ? null : hex(environmentKey, 2),
      groups: readGroups(this.context.r13)
    };
    stateByThread.set(tid, {seed: selectedSeed, container: this.context.r13});
    send(event);
  }
});

Interceptor.attach(commonLeave, {
  onEnter() {
    const tid = Process.getCurrentThreadId();
    const state = stateByThread.get(tid);
    if (state === undefined) return;
    send({
      kind: 'enemy_display_common_leave',
      thread_id: tid,
      seed: state.seed,
      seed_hex: state.seed === null ? null : hex(state.seed, 8),
      groups: readGroups(this.context.r13)
    });
    stateByThread.delete(tid);
  }
});

Interceptor.attach(localize, {
  onEnter() {
    if (this.returnAddress.sub(mod.base).toString() !== '0x1f0ce26') return;
    const hash = this.context.rcx.toUInt32();
    if (displayHashes.length >= 3) return;
    displayHashes.push(hash);
    send({
      kind: 'enemy_display_hash',
      seed: selectedSeed,
      seed_hex: selectedSeed === null ? null : hex(selectedSeed, 8),
      ordinal: displayHashes.length,
      hash: hash,
      hash_hex: hex(hash, 8)
    });
  }
});

send({kind: 'ready', common_enter_rva: '0x102b533', common_leave_rva: '0x102be4b'});
""" % {
    "module": json.dumps(MODULE),
    "setup": SETUP_RVA,
    "common_enter": COMMON_ENTER_RVA,
    "common_leave": COMMON_LEAVE_RVA,
    "localize": LOCALIZE_RVA,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("tools/captures/scroll_enemy_display_order.json"),
    )
    parser.add_argument("--seconds", type=float, default=120.0)
    args = parser.parse_args()

    device = frida.get_local_device()
    process = next(
        (item for item in device.enumerate_processes() if item.name.casefold() == MODULE.casefold()),
        None,
    )
    if process is None:
        print(f"ERROR: {MODULE} not found")
        return 1

    events: list[dict] = []
    session = device.attach(process.pid)
    script = session.create_script(JS)

    def on_message(message, _data):
        if message["type"] == "send":
            payload = message["payload"]
            events.append(payload)
            if payload.get("kind") != "ready":
                print(json.dumps({
                    "kind": payload.get("kind"),
                    "seed_hex": payload.get("seed_hex"),
                    "environment_key_hex": payload.get("environment_key_hex"),
                    "group_count": payload.get("groups", {}).get("count"),
                    "ordinal": payload.get("ordinal"),
                    "hash_hex": payload.get("hash_hex"),
                }, ensure_ascii=False), flush=True)
        else:
            print(json.dumps(message, ensure_ascii=False), flush=True)

    script.on("message", on_message)
    script.load()
    print("Switch among several known scrolls; Ctrl+C ends capture.", flush=True)
    try:
        time.sleep(args.seconds)
    except KeyboardInterrupt:
        pass
    finally:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(events, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        try:
            script.unload()
        except frida.InvalidOperationError:
            pass
        try:
            session.detach()
        except frida.InvalidOperationError:
            pass
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
