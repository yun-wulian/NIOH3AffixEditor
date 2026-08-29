"""Capture group-0/group-2 enemy-selector branch decisions from a running game.

This script is read-only: it hooks the captured generator dispatch and LCG
output routine, then records the selected A98 row fields and random outputs for
each scroll shown in the UI. Switch to two known group-0 and two known group-2
scrolls while it runs. It does not write game memory.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import frida


MODULE = "Nioh3.exe"
SETUP_RVA = 0x111498C
GENERATOR_RVA = 0x1029440
DISPATCH_RVA = 0x1029A41
RNG_RVA = 0x30DCD4
CONFIG_LOOKUP_RVA = 0x645DB0
GROUP_ZERO_POOL_THRESHOLD_ID = 0xCEFC

JS = r"""
'use strict';
const mod = Process.findModuleByName(%(module)s);
const setup = mod.base.add(%(setup)d);
const generator = mod.base.add(%(generator)d);
const dispatch = mod.base.add(%(dispatch)d);
const rng = mod.base.add(%(rng)d);
const configLookup = mod.base.add(%(config_lookup)d);
let activeSeed = null;
let generation = null;

function hex(value, width) {
  return '0x' + value.toString(16).padStart(width, '0');
}
function bytes(address, length) {
  try { return Array.from(new Uint8Array(address.readByteArray(length))); }
  catch (_) { return []; }
}
function xmmLowU32(value) {
  const raw = new Uint8Array(value);
  if (raw.length < 4) throw new Error('XMM0 is shorter than four bytes');
  return (raw[0] | (raw[1] << 8) | (raw[2] << 16) | (raw[3] << 24)) >>> 0;
}

Interceptor.attach(setup, {
  onEnter() {
    const scroll = this.context.r8;
    try {
      activeSeed = scroll.add(0x20).readU32() & 0x0fffffff;
      send({kind: 'scroll', seed: activeSeed, seed_hex: hex(activeSeed, 8)});
    } catch (_) { activeSeed = null; }
  }
});

Interceptor.attach(generator, {
  onEnter() {
    generation = { seed: this.context.r8.toUInt32() & 0x0fffffff, random: [] };
  },
  onLeave() {
    if (generation === null) return;
    generation.kind = 'generator';
    generation.seed_hex = hex(generation.seed, 8);
    send(generation);
    generation = null;
  }
});

Interceptor.attach(dispatch, {
  onEnter() {
    if (generation === null) return;
    // RDI is the selected A98 record at Nioh3.exe+0x1029A41. Keep every
    // read independent so an unexpected table layout cannot discard the
    // branch ID needed to classify this generation.
    const row = this.context.rdi;
    generation.dispatch_rdi = row.toString();
    try { generation.group = row.add(0x29).readU8(); }
    catch (error) { generation.dispatch_error = String(error); return; }
    try { generation.a98_hex = bytes(row, 0x30); }
    catch (error) { generation.a98_hex_error = String(error); }
    try {
      generation.a98 = {
        budgets: [row.add(4).readFloat(), row.add(8).readFloat(), row.add(0xc).readFloat(),
                  row.add(0x10).readFloat(), row.add(0x14).readFloat()],
        fields_2a_2e: bytes(row.add(0x2a), 5)
      };
    } catch (error) { generation.a98_error = String(error); }
  }
});

Interceptor.attach(rng, {
  onEnter() { this.inGenerator = generation !== null; },
  onLeave(retval) {
    if (!this.inGenerator || generation === null) return;
    // The scalar float result is returned in XMM0; capture its raw low word.
    try {
      generation.random.push({ return_rva: this.returnAddress.sub(mod.base).toString(),
        xmm0_low_u32: xmmLowU32(this.context.xmm0) });
    } catch (error) {
      generation.random.push({ return_rva: this.returnAddress.sub(mod.base).toString(),
        xmm0_error: String(error) });
    }
  }
});

Interceptor.attach(configLookup, {
  onEnter(args) {
    this.captureConfig = args[1].toUInt32() === %(threshold_id)d;
  },
  onLeave(retval) {
    if (!this.captureConfig) return;
    const event = {kind: 'config_cefc', address: retval.toString()};
    if (!retval.isNull()) {
      try { event.integer_value = retval.add(0x10).readS32(); }
      catch (error) { event.integer_error = String(error); }
      try { event.multiplier = retval.add(0x18).readFloat(); }
      catch (error) { event.multiplier_error = String(error); }
    }
    send(event);
  }
});
send({kind: 'ready', generator_rva: '0x1029440', dispatch_rva: '0x1029a41',
      rng_rva: '0x30dcd4', config_lookup_rva: '0x645db0', config_id: '0xcefc'});
""" % {
    "module": json.dumps(MODULE),
    "setup": SETUP_RVA,
    "generator": GENERATOR_RVA,
    "dispatch": DISPATCH_RVA,
    "rng": RNG_RVA,
    "config_lookup": CONFIG_LOOKUP_RVA,
    "threshold_id": GROUP_ZERO_POOL_THRESHOLD_ID,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path,
        default=Path("tools/captures/scroll_enemy_branch_trace.json"),
    )
    parser.add_argument("--seconds", type=float, default=90.0)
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
    script.on(
        "message",
        lambda message, _data: events.append(message["payload"])
        if message["type"] == "send" else print(json.dumps(message)),
    )
    script.load()
    print("Switch among group-0 and group-2 scrolls now; Ctrl+C ends capture.")
    try:
        time.sleep(args.seconds)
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
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
