"""Capture internal state at the budget helper's candidate-selection loop."""
from __future__ import annotations
import argparse,json,time
from pathlib import Path
import frida
MODULE='Nioh3.exe';SETUP=0x111498C;GENERATOR=0x1029440;HELPER=0x1026FD0;RNG_RETURN=0x1026FFD;INDEX_USE=0x1027048;NORMAL_SELECTED=0x10270B9;LARGEST_SELECTED=0x102718C
JS=r"""
'use strict';
const mod=Process.mainModule,setup=mod.base.add(__SETUP__),generator=mod.base.add(__GENERATOR__),helper=mod.base.add(__HELPER__),rngReturn=mod.base.add(__RNG__),indexUse=mod.base.add(__INDEX__),normalSelected=mod.base.add(__NORMAL__),largestSelected=mod.base.add(__LARGEST__);
let seed=null,depth=0,nextCallId=1;const traces=new Map(),sent=new Set(),callsByThread=new Map();
function text(x){try{return x.toString();}catch(_){return null;}}
function u32(x){try{return x.toUInt32();}catch(_){return null;}}
function raw(x,n){try{return Array.from(new Uint8Array(x.readByteArray(n)));}catch(_){return [];}}
function f32bytes(value){try{const bytes=new Uint8Array(value);return new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength).getFloat32(0,true);}catch(_){return null;}}
function vector(p){try{const begin=p.readPointer(),end=p.add(Process.pointerSize).readPointer();const count=end.sub(begin).toInt32()/Process.pointerSize;const items=[];for(let i=0;i<count&&i<64;i++){const item=begin.add(i*Process.pointerSize).readPointer();if(!item.isNull())items.push(candidate(item));}return {address:text(p),count,items};}catch(error){return {address:text(p),error:String(error)};}}
function currentCall(){const stack=callsByThread.get(Process.getCurrentThreadId());return stack&&stack.length?stack[stack.length-1]:null;}
function trace(){if(seed===null||sent.has(seed))return null;let t=traces.get(seed);if(!t){t={kind:'enemy_budget_selection_state',seed,seed_hex:'0x'+seed.toString(16).padStart(8,'0'),steps:[]};traces.set(seed,t);}return t;}
function candidate(p){return {pointer:text(p),record:raw(p,0x1c),enemy_id:p.add(4).readU32(),cost:p.add(0xc).readFloat(),relation_group:p.add(0x18).readU8(),kind:p.add(0x1a).readU8(),environment_link:p.add(0x1b).readU8()};}
function describe(site,ctx,p){const t=trace();if(!t||t.steps.length>=64)return;const call=currentCall();const item={site,call_id:call?call.id:null,rcx:text(ctx.rcx),rdx:text(ctx.rdx),r8:text(ctx.r8),r9:text(ctx.r9),rax:text(ctx.rax),rbx:text(ctx.rbx),rsi:text(ctx.rsi),rdi:text(ctx.rdi),stack:raw(ctx.rsp,0x80)};if(p){try{item.selected_record=candidate(p);}catch(error){item.selected_record_error=String(error);}}t.steps.push(item);if(p)send({kind:'enemy_budget_candidate_selected',seed:t.seed,seed_hex:t.seed_hex,call_id:item.call_id,site,lcg_state:u32(ctx.rbx),selected_record:item.selected_record,selected_record_error:item.selected_record_error});}
function emitSeed(value){if(!value||sent.has(value.seed)||value.steps.length===0)return;send(value);sent.add(value.seed);traces.delete(value.seed);}
function switchSeed(value){if(seed!==null&&seed!==value)emitSeed(traces.get(seed));seed=value;}
Interceptor.attach(setup,{onEnter(){try{switchSeed(this.context.r8.add(0x20).readU32()&0x0fffffff);}catch(_){seed=null;}}});
Interceptor.attach(generator,{onEnter(){try{switchSeed(this.context.r8.toUInt32()&0x0fffffff);}catch(_){seed=null;}}});
Interceptor.attach(helper,{onEnter(){depth++;const tid=Process.getCurrentThreadId(),stack=callsByThread.get(tid)||[];this.info={id:nextCallId++,seed,seed_hex:seed===null?null:'0x'+seed.toString(16).padStart(8,'0'),output:this.context.rdx};stack.push(this.info);callsByThread.set(tid,stack);let related=null;try{const q=this.context.rsp.add(0x30).readPointer();related=q.isNull()?null:q.readS32();}catch(_){}send({kind:'enemy_budget_helper_enter',call_id:this.info.id,seed:this.info.seed,seed_hex:this.info.seed_hex,budget:f32bytes(this.context.xmm3),prefer_largest_count:this.context.rsp.add(0x28).readU32(),related_count:related,output_before:vector(this.context.rdx),candidates:vector(this.context.r8)});},onLeave(){send({kind:'enemy_budget_helper_leave',call_id:this.info.id,seed:this.info.seed,seed_hex:this.info.seed_hex,output_after:vector(this.info.output)});const tid=Process.getCurrentThreadId(),stack=callsByThread.get(tid)||[];stack.pop();if(stack.length)callsByThread.set(tid,stack);else callsByThread.delete(tid);depth--;}});
Interceptor.attach(rngReturn,{onEnter(){if(depth>0)describe('rng_return',this.context);}});
Interceptor.attach(indexUse,{onEnter(){if(depth>0)describe('index_use',this.context);const t=trace();if(t&&t.steps.length>=64)emitSeed(t);}});
Interceptor.attach(normalSelected,{onEnter(){if(depth>0)describe('normal_selected',this.context,this.context.rax);}});
Interceptor.attach(largestSelected,{onEnter(){if(depth>0)describe('largest_selected',this.context,this.context.rcx);}});
send({kind:'ready',rng_return:'0x1026ffd',index_use:'0x1027048',normal_selected:'0x10270b9',largest_selected:'0x102718c'});
""".replace('__SETUP__',str(SETUP)).replace('__GENERATOR__',str(GENERATOR)).replace('__HELPER__',str(HELPER)).replace('__RNG__',str(RNG_RETURN)).replace('__INDEX__',str(INDEX_USE)).replace('__NORMAL__',str(NORMAL_SELECTED)).replace('__LARGEST__',str(LARGEST_SELECTED))
def main():
 p=argparse.ArgumentParser();p.add_argument('--out',type=Path,default=Path('tools/captures/scroll_enemy_budget_selection_state.json'));p.add_argument('--seconds',type=float,default=120);a=p.parse_args();d=frida.get_local_device();proc=next((x for x in d.enumerate_processes() if x.name.casefold()==MODULE.casefold()),None)
 if not proc:print('ERROR: Nioh3.exe not found');return 1
 ev=[];s=d.attach(proc.pid);sc=s.create_script(JS)
 def msg(m,_):
  if m['type']=='send':ev.append(m['payload']);print(json.dumps(m['payload'],ensure_ascii=False),flush=True)
  else:print(json.dumps(m,ensure_ascii=False),flush=True)
 sc.on('message',msg);sc.load();print('Switch target scrolls; Ctrl+C ends capture.',flush=True)
 try:time.sleep(a.seconds)
 except KeyboardInterrupt:pass
 finally:
  for seed in list(set()): pass
  a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(ev,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
  try:sc.unload();s.detach()
  except frida.InvalidOperationError:pass
 print(a.out);return 0
if __name__=='__main__':raise SystemExit(main())
