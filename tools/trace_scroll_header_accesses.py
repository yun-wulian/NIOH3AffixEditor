"""Trace instructions that read the selected scroll's six-field header.

This is a read-only Frida Stalker probe.  It follows exactly one invocation of
SetupScrollUI, reports effective addresses within scroll+0x10..+0x27, then
stops following the game thread.  It does not use a preset database or write
game memory.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import frida


MODULE = "Nioh3.exe"
SETUP_RVA = 0x111498C
COPY_SCROLL_RVA = 0x572800
PRESET_LOOKUP_RVA = 0x5702E0
TERRAIN_DECODE_RVA = 0x20DD460
RULE_SELECTOR_RVA = 0x1028880
FINAL_RULE_KEY_LOAD_RVA = 0x1F0D475

JS = r"""
'use strict';
const mod = Process.findModuleByName(%s);
const setup = mod.base.add(%d);
const copyScroll = mod.base.add(%d);
const presetLookup = mod.base.add(%d);
const terrainDecode = mod.base.add(%d);
const ruleSelector = mod.base.add(%d);
const finalRuleKeyLoad = mod.base.add(%d);
const wanted = %s;
let active = false;
let completed = false;
let target = ptr(0);
let tracked = [];
let followedThread = 0;
let accessCount = 0;
let mismatchCount = 0;
const seen = {};

function bytes(address, count) {
  try { return Array.from(new Uint8Array(address.readByteArray(count))); }
  catch (_) { return []; }
}

function u16(address) {
  try { return address.readU16(); }
  catch (_) { return -1; }
}

function matches(address) {
  if (wanted.length === 0) return true;
  const actual = bytes(address.add(0x10), wanted.length);
  if (actual.length !== wanted.length) return false;
  for (let i = 0; i < wanted.length; i++) if (actual[i] !== wanted[i]) return false;
  return true;
}

function registerValue(context, name) {
  try { return context[name]; }
  catch (_) { return null; }
}

function trackedIndex(address) {
  for (let i = 0; i < tracked.length; i++) if (tracked[i].equals(address)) return i;
  return -1;
}

// The game first copies the complete 0xF0-byte scroll into one or more work
// objects.  Follow those copies so consumers of the cloned header are visible.
Interceptor.attach(copyScroll, {
  onEnter() {
    if (!active || tracked.length >= 32) return;
    const sourceIndex = trackedIndex(this.context.rdx);
    if (sourceIndex < 0 || trackedIndex(this.context.rcx) >= 0) return;
    tracked.push(this.context.rcx);
    send({kind: 'scroll_copy', source_index: sourceIndex,
          source: this.context.rdx.toString(), destination_index: tracked.length - 1,
          destination: this.context.rcx.toString()});
  }
});

Interceptor.attach(presetLookup, {
  onEnter() {
    this.capture = active;
    if (!this.capture) return;
    this.output = this.context.rdx;
    this.key = this.context.r8.toUInt32() & 0xffff;
  },
  onLeave(retval) {
    if (!this.capture) return;
    send({kind: 'preset_lookup', key: this.key, key_hex: '0x' + this.key.toString(16),
          output: this.output.toString(), return_value: retval.toString(),
          record: bytes(this.output, 0x60)});
  }
});

Interceptor.attach(terrainDecode, {
  onEnter() {
    this.capture = active;
    if (!this.capture) return;
    this.seed = this.context.r8.toUInt32();
    this.category = this.context.rcx.toUInt32() & 0xff;
    this.scrollType = this.context.rdx.toUInt32() & 0xff;
    try { this.output = this.context.rsp.add(0x30).readPointer(); }
    catch (_) { this.output = ptr(0); }
    send({kind: 'terrain_decode_enter', seed: this.seed,
          seed_hex: '0x' + this.seed.toString(16), category: this.category,
          scroll_type: this.scrollType, output: this.output.toString()});
  },
  onLeave() {
    if (!this.capture) return;
    send({kind: 'terrain_decode_leave', seed: this.seed,
          seed_hex: '0x' + this.seed.toString(16), output: this.output.toString(),
          decoded: this.output.isNull() ? [] : bytes(this.output, 0x28)});
  }
});

// The selector receives a small vector of selection keys that the mission/
// terrain context has ruled out.  Capturing that vector separates the pure
// seed/weight algorithm from the considerably larger context builder.
Interceptor.attach(ruleSelector, {
  onEnter() {
    this.capture = active;
    if (!this.capture) return;
    this.seed = this.context.r8.toUInt32();
    this.category = this.context.rcx.toUInt32() & 0xff;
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
    send({kind: 'rule_selector_enter', seed: this.seed,
          seed_hex: '0x' + this.seed.toString(16), category: this.category,
          excluded_selection_keys: excluded,
          excluded_selection_keys_hex: excluded.map(x => '0x' + x.toString(16)),
          output: this.output.toString()});
  },
  onLeave() {
    if (!this.capture) return;
    const selected = [];
    if (!this.output.isNull()) {
      for (let i = 0; i < 3; i++) selected.push(u16(this.output.add(i * 2)));
    }
    send({kind: 'rule_selector_leave', seed: this.seed,
          selected_selection_keys: selected,
          selected_selection_keys_hex: selected.map(x => '0x' + x.toString(16))});
  }
});

Interceptor.attach(finalRuleKeyLoad, {
  onEnter() {
    if (!active) return;
    const index = this.context.rax.toUInt32();
    if (index >= 3) return;
    const address = this.context.rbp.add(0x288 + index * 2);
    const selectionKey = u16(address);
    send({kind: 'final_rule_key', slot: index + 1, internal_slot: index + 10,
          selection_key: selectionKey,
          selection_key_hex: selectionKey < 0 ? null : '0x' + selectionKey.toString(16),
          cache_address: address.toString()});
  }
});

function transform(iterator) {
  let instruction;
  while ((instruction = iterator.next()) !== null) {
    const address = instruction.address;
    const inModule = address.compare(mod.base) >= 0 && address.compare(mod.base.add(mod.size)) < 0;
    const candidates = [];
    if (inModule) {
      for (const operand of instruction.operands) {
        if (operand.type !== 'mem') continue;
        const memory = operand.value;
        // Header fields use a base register plus a fixed displacement.  Skipping
        // indexed operands keeps the probe cheap and avoids ambiguous arithmetic.
        if (!memory || !memory.base || memory.index) continue;
        if (operand.access === 'w') continue;
        candidates.push({
          base: memory.base,
          displacement: memory.disp || 0,
          access: operand.access || '?'
        });
      }
    }

    if (candidates.length !== 0) {
      const rva = address.sub(mod.base).toString();
      const next = instruction.next;
      const text = instruction.toString();
      iterator.putCallout(context => {
        if (!active || accessCount >= 256) return;
        for (const candidate of candidates) {
          let baseValue;
          if (candidate.base === 'rip') baseValue = next;
          else baseValue = registerValue(context, candidate.base);
          if (baseValue === null || baseValue === undefined) continue;
          let effective;
          try { effective = baseValue.add(candidate.displacement); }
          catch (_) { continue; }
          let objectIndex = -1;
          for (let i = 0; i < tracked.length; i++) {
            if (effective.compare(tracked[i].add(0x10)) >= 0 &&
                effective.compare(tracked[i].add(0x28)) < 0) {
              objectIndex = i;
              break;
            }
          }
          if (objectIndex < 0) continue;
          const key = rva + ':' + effective.toString();
          if (seen[key]) continue;
          seen[key] = true;
          accessCount++;
          send({
            kind: 'header_access',
            rva: rva,
            instruction: text,
            access: candidate.access,
            effective_address: effective.toString(),
            tracked_object_index: objectIndex,
            tracked_object: tracked[objectIndex].toString(),
            scroll_offset: effective.sub(tracked[objectIndex]).toInt32(),
            header: bytes(target.add(0x10), 0x18)
          });
        }
      });
    }
    iterator.keep();
  }
}

Interceptor.attach(setup, {
  onEnter() {
    if (completed) return;
    if (!matches(this.context.r8)) {
      if (mismatchCount < 8) {
        mismatchCount++;
        send({kind: 'header_mismatch', scroll: this.context.r8.toString(),
              header: bytes(this.context.r8.add(0x10), 0x18)});
      }
      return;
    }
    target = this.context.r8;
    tracked = [target];
    followedThread = Process.getCurrentThreadId();
    active = true;
    send({kind: 'trace_start', scroll: target.toString(), thread_id: followedThread,
          header: bytes(target.add(0x10), 0x18)});
    Stalker.follow(followedThread, {transform: transform});
  },
  onLeave() {
    if (!active) return;
    active = false;
    completed = true;
    Stalker.unfollow(followedThread);
    Stalker.flush();
    Stalker.garbageCollect();
    send({kind: 'trace_end', scroll: target.toString(), access_count: accessCount});
  }
});

send({kind: 'ready', setup: setup.toString(), copy_scroll: copyScroll.toString(),
      preset_lookup: presetLookup.toString(), terrain_decode: terrainDecode.toString(),
      rule_selector: ruleSelector.toString(),
      final_rule_key_load: finalRuleKeyLoad.toString(),
      module_base: mod.base.toString(),
      header_filter_length: wanted.length});
""" % (
    json.dumps(MODULE),
    SETUP_RVA,
    COPY_SCROLL_RVA,
    PRESET_LOOKUP_RVA,
    TERRAIN_DECODE_RVA,
    RULE_SELECTOR_RVA,
    FINAL_RULE_KEY_LOAD_RVA,
    "%WANTED%",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Trace one SetupScrollUI call for reads of scroll+0x10..+0x27"
    )
    parser.add_argument(
        "--header-hex",
        default="",
        help="Optional exact bytes at scroll+0x10 used to select the target; spaces allowed",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("tools/captures/scroll_header_accesses.json"),
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        wanted = list(bytes.fromhex(args.header_hex))
    except ValueError as exc:
        print(f"ERROR: invalid --header-hex: {exc}")
        return 2

    device = frida.get_local_device()
    process = next((p for p in device.enumerate_processes() if p.name.lower() == MODULE.lower()), None)
    if process is None:
        print(f"ERROR: {MODULE} not found")
        return 1

    session = device.attach(process.pid)
    source = JS.replace("%WANTED%", json.dumps(wanted))
    script = session.create_script(source)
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
    print("Select the target scroll once. Wait for trace_end, then press Ctrl+C.", flush=True)
    try:
        while True:
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(events, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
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
