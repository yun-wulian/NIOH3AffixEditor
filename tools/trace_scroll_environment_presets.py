"""Capture reusable enemy/terrain signatures from existing scrolls.

This Frida probe is read-only.  While SetupScrollUI renders a selected scroll,
it records the six-field header, the decoded seed output, the base preset
record, and localization hashes requested by that render path.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import frida

from dump_affix_names import load_simplified_chinese_localizations


MODULE = "Nioh3.exe"
SETUP_RVA = 0x111498C
LOCALIZE_RVA = 0x3B55E4
PRESET_LOOKUP_RVA = 0x5702E0
TERRAIN_DECODE_RVA = 0x20DD460
RULE_SELECTOR_RVA = 0x1028880
DEFAULT_ARCHIVE_DIR = Path(r"D:\SteamLibrary\steamapps\common\Nioh3\archive")

JS = r"""
'use strict';
const mod = Process.findModuleByName(%s);
const setup = mod.base.add(%d);
const localize = mod.base.add(%d);
const presetLookup = mod.base.add(%d);
const terrainDecode = mod.base.add(%d);
const ruleSelector = mod.base.add(%d);
const rendererCodeRva = 0x1f0b000;
let active = false;
let sequence = 0;
let scroll = ptr(0);
const seenLocalization = new Set();
let enemyOrdinal = 0;

function u8(address, offset) {
  try { return address.add(offset).readU8(); } catch (_) { return -1; }
}
function u16(address, offset) {
  try { return address.add(offset).readU16(); } catch (_) { return -1; }
}
function u32(address, offset) {
  try { return address.add(offset).readU32(); } catch (_) { return -1; }
}
function bytes(address, count) {
  try { return Array.from(new Uint8Array(address.readByteArray(count))); }
  catch (_) { return []; }
}
function hex(value, width) {
  return value < 0 ? null : '0x' + value.toString(16).padStart(width, '0');
}
function pointerSnapshot(address) {
  try {
    if (address.isNull()) return null;
    const range = Process.findRangeByAddress(address);
    if (range === null || range.protection.indexOf('r') < 0) return null;
    return {address: address.toString(), bytes: bytes(address, 0x20)};
  } catch (_) { return null; }
}

Interceptor.attach(setup, {
  onEnter() {
    const candidate = this.context.r8;
    if (u16(candidate, 0) !== 0xE604 || u8(candidate, 0x0f) !== 1) return;
    active = true;
    scroll = candidate;
    sequence++;
    seenLocalization.clear();
    enemyOrdinal = 0;
    send({
      kind: 'environment_scroll', sequence: sequence, scroll: scroll.toString(),
      preset_id: u16(scroll, 0x10), preset_copy_id: u16(scroll, 0x12),
      parameter_code: u32(scroll, 0x14), flags: u32(scroll, 0x18),
      mission_variant: u32(scroll, 0x1c), terrain_seed: u32(scroll, 0x20),
      quality: u8(scroll, 0x30), challenge_count: u8(scroll, 0x33)
    });
  },
  onLeave() {
    if (!active) return;
    send({kind: 'environment_scroll_end', sequence: sequence, scroll: scroll.toString()});
    active = false;
  }
});

Interceptor.attach(presetLookup, {
  onEnter() {
    this.capture = active;
    if (!this.capture) return;
    this.output = this.context.rdx;
    this.key = this.context.r8.toUInt32() & 0xffff;
  },
  onLeave() {
    if (!this.capture) return;
    send({kind: 'environment_base_preset', sequence: sequence,
          preset_key: this.key, preset_key_hex: hex(this.key, 4),
          record: bytes(this.output, 0x68)});
  }
});

Interceptor.attach(terrainDecode, {
  onEnter() {
    this.capture = active;
    if (!this.capture) return;
    this.seed = this.context.r8.toUInt32();
    this.category = this.context.rcx.toUInt32() & 0xff;
    this.scrollType = this.context.rdx.toUInt32() & 0xff;
    this.output = ptr(0);
    try { this.output = this.context.rsp.add(0x30).readPointer(); } catch (_) {}
  },
  onLeave() {
    if (!this.capture) return;
    send({kind: 'environment_seed_decoded', sequence: sequence,
          seed: this.seed, seed_hex: hex(this.seed, 8), category: this.category,
          scroll_type: this.scrollType,
          decoded: this.output.isNull() ? [] : bytes(this.output, 0x28)});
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
      const byteLength = end.sub(begin).toInt32();
      if (byteLength >= 0 && byteLength <= 0x1000 && (byteLength & 1) === 0) {
        for (let offset = 0; offset < byteLength; offset += 2)
          excluded.push(begin.add(offset).readU16());
      }
    } catch (_) {}
    send({kind: 'environment_rule_exclusions', sequence: sequence,
          seed: this.seed, seed_hex: hex(this.seed, 8),
          excluded_selection_keys: excluded,
          excluded_selection_keys_hex: excluded.map(value => hex(value, 4))});
  },
  onLeave() {
    if (!this.capture) return;
    const selected = [];
    if (!this.output.isNull()) {
      for (let index = 0; index < 3; index++) selected.push(u16(this.output, index * 2));
    }
    send({kind: 'environment_rule_selection', sequence: sequence,
          seed: this.seed, seed_hex: hex(this.seed, 8),
          selected_selection_keys: selected,
          selected_selection_keys_hex: selected.map(value => hex(value, 4))});
  }
});

Interceptor.attach(localize, {
  onEnter() {
    if (!active) return;
    const hash = this.context.rcx.toUInt32();
    const callsite = this.returnAddress.sub(mod.base).toString();
    const key = callsite + ':' + hash;
    if (seenLocalization.has(key)) return;
    seenLocalization.add(key);
    send({kind: 'environment_localization', sequence: sequence,
          hash: hash, hash_hex: hex(hash, 8), callsite_rva: callsite});
    if (callsite === '0x1f0ce26') {
      enemyOrdinal++;
      const registerNames = ['rdx', 'r8', 'r9', 'rbx', 'rsi', 'rdi', 'r12', 'r13', 'r14', 'r15'];
      const registers = {};
      const snapshots = {};
      for (const name of registerNames) {
        const value = this.context[name];
        registers[name] = value.toString();
        const snapshot = pointerSnapshot(value);
        if (snapshot !== null) snapshots[name] = snapshot;
      }
      send({kind: 'environment_enemy_context', sequence: sequence,
            ordinal: enemyOrdinal, hash: hash, hash_hex: hex(hash, 8),
            registers: registers, snapshots: snapshots,
            enemy_records: bytes(this.context.r13,
              Math.min(this.context.rdx.toUInt32() * 12, 0x100)),
            backtrace: Thread.backtrace(this.context, Backtracer.ACCURATE)
              .map(address => address.sub(mod.base).toString()),
            stack: bytes(this.context.rsp, 0x40)});
    }
  }
});

send({kind: 'ready', setup: setup.toString(), localize: localize.toString(),
      preset_lookup: presetLookup.toString(), terrain_decode: terrainDecode.toString(),
      rule_selector: ruleSelector.toString()});
send({kind: 'environment_renderer_code', rva: rendererCodeRva,
      code: bytes(mod.base.add(rendererCodeRva), 0x2500)});
""" % (
    json.dumps(MODULE), SETUP_RVA, LOCALIZE_RVA, PRESET_LOOKUP_RVA,
    TERRAIN_DECODE_RVA, RULE_SELECTOR_RVA
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive-dir", type=Path, default=DEFAULT_ARCHIVE_DIR)
    parser.add_argument(
        "--out", type=Path,
        default=Path("tools/captures/scroll_environment_presets.json"),
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    locale, _ = load_simplified_chinese_localizations(args.archive_dir, "archive_17.bin")
    device = frida.get_local_device()
    process = next(
        (item for item in device.enumerate_processes() if item.name.casefold() == MODULE.casefold()),
        None,
    )
    if process is None:
        print(f"ERROR: {MODULE} not found")
        return 1

    session = device.attach(process.pid)
    script = session.create_script(JS)
    events: list[dict] = []

    def on_message(message: dict, _data: bytes | None) -> None:
        if message["type"] != "send":
            print(json.dumps(message, ensure_ascii=False), flush=True)
            return
        event = message["payload"]
        if event.get("kind") == "environment_renderer_code":
            events.append(event)
            return
        if event.get("kind") == "environment_localization":
            event["text"] = locale.get(event["hash"], f"0x{event['hash']:08X}")
        elif event.get("kind") == "environment_scroll":
            for field in ("preset_id", "preset_copy_id"):
                event[field + "_hex"] = f"0x{event[field]:04X}"
            for field in ("parameter_code", "flags", "mission_variant", "terrain_seed"):
                event[field + "_hex"] = f"0x{event[field]:08X}"
        events.append(event)
        print(json.dumps(event, ensure_ascii=False), flush=True)

    script.on("message", on_message)
    script.load()
    print(
        "Browse scrolls with different enemies/terrain. Ctrl+C writes the capture.",
        flush=True,
    )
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
