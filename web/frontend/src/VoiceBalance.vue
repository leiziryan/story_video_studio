<script setup lang="ts">
import {computed, ref, watch} from "vue";
const props = defineProps<{
  report: any; locked: boolean; busy: boolean; sid: string; cast: any[];
  media: (file: string) => string;
}>();
const emit = defineEmits<{submit: [value: any]}>();
const defaults = () => ({auto:true, target:-18, peak:-1.5, trims:{} as Record<string,number>});
const form = ref(defaults());
const open = ref(false);
function load(source = defaults()) {
  form.value = {...source, trims:Object.fromEntries(props.cast.map(v=>[v.id,source.trims[v.id] ?? 0]))};
}
watch(()=>props.report, (r, prev)=>{
  if (!prev || JSON.stringify(prev)!==JSON.stringify(r)) load(r?.settings);
}, {immediate:true});
const invalid = computed(()=>{
  const {target,peak,trims}=form.value;
  return !(target>=-30 && target<=-12 && peak>=-6 && peak<=-0.5) ||
    Object.values(trims).some(n=>typeof n!=="number" || Math.abs(n)>12);
});
const same = computed(()=>{
  const r=props.report?.settings, f=form.value;
  return r && r.auto===f.auto && r.target===f.target && r.peak===f.peak &&
    props.cast.every(v=>(r.trims[v.id]??0)===f.trims[v.id]);
});
function gain(id:string) {
  const l=props.report?.roles[id]?.lufs;
  return form.value.auto && l!=null ? Math.min(12,form.value.target-l) : 0;
}
const db = (n:number) => (n>0?"+":"")+n.toFixed(1)+" dB";
function submit(mode:string) {
  if (mode==="apply" && !confirm("将备份并更新所有可处理的分镜配音。逐句原音、时间线和已有视频不变。继续？")) return;
  emit("submit",{...form.value,mode,sid:props.sid});
}
</script>
<template>
<section class="balance">
  <div class="line wrap">
    <button class="link" :aria-expanded="open" @click="open=!open">
      {{open?'▾':'▸'}} 角色响度均衡
    </button>
    <small>{{report ? '上次分析 · '+report.ready.length+' 镜可处理':'只使用本地逐句 WAV，无需生成 TTS'}}</small>
    <button :disabled="locked || invalid" @click="open=true;submit('analyze')">分析响度</button>
  </div>
  <div v-if="open">
    <small v-if="locked && !busy">请先保存项目并处理校验提示。</small>
    <fieldset :disabled="busy">
      <div class="line wrap controls">
        <label><input type="checkbox" v-model="form.auto"/> 自动均衡</label>
        <label>目标 <input type="number" min="-30" max="-12" step="0.5" v-model.number="form.target" :disabled="!form.auto"/> LUFS</label>
        <label>真峰值上限 <input type="number" min="-6" max="-0.5" step="0.5" v-model.number="form.peak"/> dBTP</label>
        <button @click="load()">重置参数</button>
      </div>
      <small>按角色取逐句响度中位数，自动提升最多 12 dB。手动微调叠加在自动增益上，过响的台词会单独限制峰值。</small>
      <div class="role" v-for="v in cast" :key="v.id">
        <div><strong>{{v.name}}</strong>
          <small>{{report?.roles[v.id]?.lufs!=null ? report.roles[v.id].lufs.toFixed(1)+' LUFS · '+report.roles[v.id].count+' 句':'暂无有效测量'}}</small>
        </div>
        <div>自动 {{db(gain(v.id))}}
          <small v-if="same && report.roles[v.id]?.limited">{{report.roles[v.id].limited}} 句受峰值限制</small>
        </div>
        <label class="trim">微调
          <input type="range" min="-12" max="12" step="0.5" v-model.number="form.trims[v.id]" />
          <output>{{db(form.trims[v.id]??0)}}</output>
        </label>
      </div>
      <small v-if="invalid">目标范围 −30 至 −12 LUFS，峰值范围 −6 至 −0.5 dBTP。</small>
      <details v-if="report && Object.keys(report.skipped).length">
        <summary>跳过 {{Object.keys(report.skipped).length}} 镜 · 查看原因</summary>
        <small v-for="(why,id) in report.skipped" :key="id">{{id}} · {{why}}</small>
      </details>
      <div class="line wrap controls">
        <button :disabled="locked || invalid || !report?.ready.includes(sid)" @click="submit('audition')">生成本镜试听 · {{sid}}</button>
        <button class="primary" :disabled="locked || invalid || !report?.ready.length" @click="submit('apply')">应用并重新拼接</button>
      </div>
    </fieldset>
    <audio v-if="same && report.audition===sid" :src="media('build/voice_balance/audition.wav')" controls preload="none"/>
    <small v-if="same && report.mode==='apply'">上次更新 {{report.changed.length}} 镜{{report.changed.length ? '（'+report.changed.join('、')+'）':''}}。已有视频预览需手动更新。</small>
    <small v-else>试听仅生成临时音频。应用范围为全部可处理分镜，只重拼有变化的镜头。重新配音后请再次分析并应用。</small>
  </div>
</section>
</template>
<style scoped>
.balance{margin-bottom:18px}
.balance .link{font-weight:700;font-size:17px}
fieldset{border:0;margin:0;padding:0;min-width:0}
.controls{margin:16px 0}
.controls label,.trim{display:flex;align-items:center;gap:8px;margin:0}
input[type=number]{width:90px}
input[type=checkbox]{width:auto}
input{accent-color:var(--accent)}
.role{display:grid;grid-template-columns:1fr 1fr 2fr;align-items:center;gap:14px;border-top:1px solid var(--line);padding:13px 0;margin-top:9px}
.trim input{flex:1;min-width:80px;padding:0}
output{min-width:76px;text-align:right;font-variant-numeric:tabular-nums}
summary{cursor:pointer;color:var(--muted)}
@media(max-width:700px){.role{grid-template-columns:1fr 1fr}.trim{grid-column:1/-1}}
</style>
