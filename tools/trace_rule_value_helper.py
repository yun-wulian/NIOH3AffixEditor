"""Trace the shared numeric-to-text helper for scroll rule slots.

Slot 2 and slot 3 both call Nioh3.exe+0x1D45914 after placing a float at
[RBP-0x78]. This probe reads only that float and the candidate rule object's
small scalar fields. It performs no writes and does not read arbitrary objects.
"""
from __future__ import annotations
import argparse, json, time
from pathlib import Path
import frida

MODULE = 'Nioh3.exe'
SETUP_RVA = 0x111498C
VALUE_HELPER_RVA = 0x1D45914
HEADER = bytes.fromhex('e601e601aa292e13800080066a4f000042b2ae02000000009aa71900')
RULE_IDS = {0x1321: 'slot2', 0x07A6: 'slot3'}

JS = r'''
'use strict';
const mod=Process.findModuleByName(%s);
const setup=mod.base.add(%d), helper=mod.base.add(%d);
const wanted=%s, ruleIds=%s;
let active=false, target=ptr(0);
function match(p){try{const b=new Uint8Array(p.add(0x10).readByteArray(wanted.length));for(let i=0;i<wanted.length;i++)if(b[i]!==wanted[i])return false;return true;}catch(_){return false;}}
function u32(p,o){try{return p.add(o).readU32();}catch(_){return null;}}
function f32(p,o){try{return p.add(o).readFloat();}catch(_){return null;}}
function f32ptr(p){try{return p.readFloat();}catch(_){return null;}}
function regs(c){return {rcx:c.rcx.toString(),rdx:c.rdx.toString(),r8:c.r8.toString(),r9:c.r9.toString(),rax:c.rax.toString(),rdi:c.rdi.toString(),rsi:c.rsi.toString(),r14:c.r14.toString(),r15:c.r15.toString(),rbp:c.rbp.toString(),rsp:c.rsp.toString()};}
Interceptor.attach(setup,{onEnter(){if(match(this.context.r8)){active=true;target=this.context.r8;send({kind:'target_setup',scroll:target.toString()});}}});
Interceptor.attach(helper,{onEnter(){
  this.matched=false;
  if(!active)return;
  const obj=this.context.rdi;
  const rid=u32(obj,0);
  if(ruleIds[rid]===undefined)return;
  this.matched=true;
  const input=f32ptr(this.context.r8);
  send({kind:'value_helper_enter',slot:ruleIds[rid],rule_id:'0x'+rid.toString(16),input_address:this.context.r8.toString(),input_float:input,rule_object:obj.toString(),raw_default:f32(obj,0x14),raw_max:f32(obj,0x18),raw_at_1c:f32(obj,0x1c),regs:regs(this.context),target:target.toString()});
},onLeave(ret){if(this.matched)send({kind:'value_helper_leave',ret:ret.toString()});}});
send({kind:'ready',helper:helper.toString(),ruleIds:ruleIds});
''' % (json.dumps(MODULE), SETUP_RVA, VALUE_HELPER_RVA, json.dumps(list(HEADER)), json.dumps(RULE_IDS))

def main() -> int:
    ap=argparse.ArgumentParser()
    ap.add_argument('--out',type=Path,default=Path('tools/captures/rule_value_helper.json'))
    args=ap.parse_args()
    dev=frida.get_local_device(); proc=next((p for p in dev.enumerate_processes() if p.name.lower()==MODULE.lower()),None)
    if not proc: print('ERROR: Nioh3.exe not found'); return 1
    sess=dev.attach(proc.pid); script=sess.create_script(JS); events=[]
    def on_message(m,d):
        if m['type']!='send':return
        x=m['payload'];events.append(x)
        if x.get('kind') in ('ready','target_setup','value_helper_enter','value_helper_leave'):
            print(json.dumps(x,ensure_ascii=False),flush=True)
    script.on('message',on_message);script.load();print('Select target scroll once; Ctrl+C exits.',flush=True)
    try:
        while True:time.sleep(.25)
    except KeyboardInterrupt:pass
    finally:
        args.out.write_text(json.dumps(events,ensure_ascii=False,indent=2),encoding='utf-8')
        try:script.unload()
        except frida.InvalidOperationError:pass
        try:sess.detach()
        except frida.InvalidOperationError:pass
    return 0
if __name__=='__main__':raise SystemExit(main())
