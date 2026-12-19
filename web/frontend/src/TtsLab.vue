<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { ElMessage } from "element-plus";

type Settings = {
  text: string; emotion_text: string; mode: "text" | "speaker";
  emotion_weight: number; speed: number; seed: number; backend: "serve" | "cli";
};
type Group = Omit<Settings, "text" | "backend">;
type Sample = Settings & { batch?: string; group?: number; reference: string; file: string; seconds: number };
const p = defineProps<{
  project: string; tts: any; events: any[]; busy: boolean; log: string;
  api: (path: string) => Promise<any>; media: (path: string) => string;
}>();
const emit = defineEmits<{ generate: [trial: Pick<Settings, "text" | "backend"> & { references: string[]; groups?: Group[] }] }>();
const refs = ref<string[]>([]), selected = ref<string[]>([]), history = ref<Sample[]>([]);
const same = ref(true), source = ref(""), started = ref(false);
const name = (path: string) => path.replace(/^assets\/reference\//, "");
const form = reactive<Settings>({
  backend: p.tts.backend ?? "serve", mode: "text", seed: 2026, speed: 0.95, emotion_weight: 0.3,
  text: "米粒来到屋旁的池塘边。话还没出口，月亮就碎了！",
  emotion_text: "原本满心好奇，忽然发现月亮碎了，惊讶又有点不敢相信。",
});
const batchMode = ref(false), extra = ref<Group[]>([]);
const groups = computed<Group[]>(() => batchMode.value ? [form, ...extra.value] : [form]);
const batchFilter = ref("");
const rows = computed(() => {
  if (batchFilter.value) return history.value.filter(x => x.batch === batchFilter.value).reverse();
  return history.value.filter(x => !same.value || x.text === form.text.trim());
});
const count = computed(() => batchMode.value ? groups.value.length : selected.value.length);
const invalidEmotion = computed(() => groups.value.some(g => g.mode === "text" && !g.emotion_text.trim()));
function params({ mode, emotion_text, emotion_weight, speed, seed }: Group): Group {
  return { mode, emotion_text, emotion_weight, speed, seed };
}
function setMode(batch: boolean) {
  batchMode.value = batch;
  batchFilter.value = "";
  if (batch) {
    selected.value = selected.value.slice(0, 1);
    if (!extra.value.length) extra.value.push(params(form));
  }
}
function removeGroup(i: number) {
  if (!i) Object.assign(form, extra.value.shift());
  else extra.value.splice(i - 1, 1);
}
function showBatch(x: Sample) {
  batchFilter.value = x.batch ?? "";
}
watch(() => form.text, () => { batchFilter.value = ""; });
let previousFile = "";
const activeLog = computed(() => p.log.startsWith("tts-lab") ? p.log : "");
async function reload(initial = false) {
  const r = await p.api("tts-lab/" + encodeURIComponent(p.project));
  refs.value = r.references;
  history.value = r.samples;
  const newest = history.value[0];
  if (started.value && !p.busy && newest?.batch && newest.file !== previousFile && batchMode.value) {
    showBatch(newest);
  }
  if (!p.busy) started.value = false;
  selected.value = selected.value.filter(x => refs.value.includes(x));
  if (initial) {
    if (history.value.length) restore(history.value[0]);
    else {
      const narrator = p.tts.voices?.voice_narrator;
      if (narrator) loadControls(narrator);
      const first = refs.value.includes(narrator?.reference) ? narrator.reference : refs.value[0];
      if (first) selected.value = [first];
    }
  }
}
function loadControls(voice: any, event: any = {}) {
  const settings = { mode: "text", seed: -1, speed: 1, emotion_weight: 0.6,
    ...p.tts.defaults, ...voice, ...event };
  const { mode, seed, speed, emotion_weight } = settings;
  Object.assign(form, { mode, seed, speed, emotion_weight });
}
function fromEvent() {
  const e = p.events.find(x => x.id === source.value);
  if (!e) return;
  const voice = p.tts.voices?.[e.speaker_id];
  loadControls(voice, e);
  batchFilter.value = "";
  form.text = e.text;
  form.emotion_text = e.emotion_text || "";
  selected.value = refs.value.includes(voice?.reference) ? [voice.reference] : [];
  source.value = "";
}
function restore(x: Sample) {
  loadControls({}, x);
  Object.assign(form, { text: x.text, emotion_text: x.emotion_text, backend: x.backend });
  selected.value = refs.value.includes(x.reference) ? [x.reference] : [];
  same.value = true;
}
async function copyConfig(x: Sample) {
  const { reference, mode, emotion_weight, speed, seed } = x;
  try {
    await navigator.clipboard.writeText(JSON.stringify({reference, mode, emotion_weight, speed, seed}, null, 2));
    ElMessage.success("已复制角色配置，项目未修改");
  } catch { ElMessage.error("浏览器无法写入剪贴板"); }
}
function submit() {
  previousFile = history.value[0]?.file ?? "";
  started.value = true;
  batchFilter.value = "";
  const references = [...selected.value];
  if (batchMode.value) {
    emit("generate", { text: form.text, backend: form.backend, references, groups: groups.value.map(params) });
  } else emit("generate", { ...form, references });
}
let playing: HTMLAudioElement | undefined;
function solo(e: Event) {
  const next = e.target as HTMLAudioElement;
  if (playing && next !== playing) playing.pause();
  playing = next;
}
onMounted(() => reload(true));
watch(() => p.busy, b => { if (!b) reload(); });
</script>

<template>
  <div class="split lab" @play.capture="solo">
    <section>
      <div class="line"><h2>试听设置</h2><span class="grow"/><button class="link" @click="reload()">刷新素材</button></div>
      <small>仅写入 build/tts_lab，保留正式配音和角色配置。</small>
      <div class="modes">
        <button :class="{active: !batchMode}" @click="setMode(false)">参考音频对比</button>
        <button :class="{active: batchMode}" @click="setMode(true)">参数批量对比</button>
      </div>
      <small v-if="batchMode">固定一段参考和正文。第 2 组默认复制第 1 组，请改动要比较的参数。载入台词或回填样本会更新公共设置和第 1 组。</small>
      <form @submit.prevent="submit">
        <label for="lab-source">从项目台词载入文本和参数</label>
        <select id="lab-source" v-model="source" @change="fromEvent">
          <option value="">自定义文本</option>
          <option v-for="e in events" :key="e.id" :value="e.id">{{ e.id }} · {{ e.text }}</option>
        </select>
        <label for="lab-text">共用试听文本 · {{ form.text.length }}/500</label>
        <textarea id="lab-text" v-model="form.text" required maxlength="500" rows="2"/>
        <div class="line"><b>参考音频</b><small>已选 {{ selected.length }} 段</small>
          <span class="grow"/><button type="button" class="link" @click="selected=[]">清空选择</button>
        </div>
        <small v-if="!refs.length">请把 WAV、AAC、MP3、M4A、OGG 或 FLAC 放入本项目 assets/reference，再刷新素材。</small>
        <div class="choices">
          <div v-for="path in refs" :key="path" class="choice" :class="{chosen:selected.includes(path)}">
            <label>
              <input v-if="batchMode" type="radio" name="lab-reference" :checked="selected[0] === path" @change="selected=[path]"/>
              <input v-else v-model="selected" type="checkbox" :value="path"/> {{ name(path) }}
            </label>
            <details><summary>听原声</summary><audio controls preload="none" :src="media(path)"/></details>
          </div>
        </div>
        <label>运行方式<select v-model="form.backend"><option>serve</option><option>cli</option></select></label>
        <div v-for="(g,i) in groups" :key="i" :class="{panel: batchMode}">
          <div v-if="batchMode" class="line wrap">
            <b>第 {{ i + 1 }} 组</b><span class="grow"/>
            <button type="button" class="link" @click="extra.push(params(g))">复制到末尾</button>
            <button type="button" class="link" :disabled="groups.length===1" @click="removeGroup(i)">移除</button>
          </div>
          <label>情绪模式<select v-model="g.mode"><option value="text">text · 文字引导</option><option value="speaker">speaker · 跟随参考</option></select></label>
        <label v-if="g.mode==='text'">情绪及原因<textarea v-model="g.emotion_text" maxlength="500" required rows="2"/></label>
        <small v-else>跟随参考音频的演绎，不发送情绪描述。</small>
        <div class="numbers">
          <label>强度 0–1<input type="number" required min="0" max="1" step="any" v-model.number="g.emotion_weight"/></label>
          <label>语速 0.5–2<input type="number" required min="0.5" max="2" step="any" v-model.number="g.speed"/></label>
          <label>种子<input type="number" required min="-1" max="9007199254740991" step="1" v-model.number="g.seed"/></label>
        </div>
        </div>
        <button v-if="batchMode" type="button" class="link" @click="extra.push(params(groups[groups.length-1]))">＋ 新增一组（沿用上一组）</button>
        <small>固定种子便于比较。-1 由模型自动选择，回填后可能不同。</small>
        <button class="primary" :disabled="busy || !selected.length || !form.text.trim() || invalidEmotion">
          {{ busy ? '任务执行中…' : '生成试听 · ' + count + ' 段' }}
        </button>
      </form>
      <pre v-if="activeLog">{{ activeLog }}</pre>
    </section>
    <section>
      <div class="line wrap"><h2>试听对比</h2><span class="badge">{{ rows.length }} / {{ history.length }}</span>
        <span class="grow"/><button v-if="batchFilter" class="link" @click="batchFilter=''">退出本批对比</button>
        <label v-else class="filter"><input type="checkbox" v-model="same"/> 仅相同文本</label>
      </div>
      <small>{{ batchFilter ? "仅显示本批次，按组号排列。" : "最新样本在前。" }}切换播放会暂停上一段。回填后可只改一项再生成。</small>
      <div v-if="!rows.length" class="panel">{{ history.length ? '当前文本还没有样本。取消筛选可查看历史记录。' : '勾选两段参考音频，用同一句话对比音色、停顿和收尾。' }}</div>
      <article v-for="x in rows" :key="x.file" class="panel">
        <div class="line wrap"><span v-if="x.group" class="badge">第 {{ x.group }} 组</span><b>{{ name(x.reference) }}</b><span class="grow"/><strong>{{ x.seconds.toFixed(2) }} 秒</strong></div>
        <small>{{ x.backend }} · {{ x.mode }}　强度 {{ x.emotion_weight }}　语速 {{ x.speed }}　种子 {{ x.seed }}</small>
        <p v-if="!same || batchFilter">{{ x.text }}</p>
        <small v-if="x.mode === 'text'">{{ x.emotion_text }}</small>
        <audio controls preload="none" :src="media(x.file)"/>
        <div class="line wrap">
          <button v-if="x.batch && !batchFilter" class="link" @click="showBatch(x)">仅看本批</button>
          <button v-if="batchMode" class="link" @click="extra.push(params(x))">追加为新组</button>
          <button @click="restore(x)">回填调试参数</button>
          <button class="link" @click="copyConfig(x)">复制角色配置</button>
          <a :href="media(x.file)" :download="'trial-'+x.file.split('/').at(-2)+'.wav'">下载</a>
        </div>
      </article>
    </section>
  </div>
</template>

<style scoped>
.lab {align-items:start}
.numbers {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.choices {max-height:245px;overflow:auto;margin-top:8px}
.choice {display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:8px;border-bottom:1px solid var(--line)}
.choice.chosen {background:#f2efff}
.choice label {flex:1;margin:0}
details[open] {width:100%}
summary,a {cursor:pointer;color:var(--accent);font-size:14px}
.modes {display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-bottom:10px}
.modes button {white-space:normal}
input[type=checkbox],input[type=radio] {width:auto;accent-color:var(--accent)}
label.filter {margin:0}
label input[type=number],label select,label textarea {margin-top:5px}
button.primary {margin-top:16px;width:100%;background:var(--accent);color:white}
article strong {color:var(--accent);white-space:nowrap}
article audio {margin:10px 0}
article p {margin:8px 0}
section > small {margin:6px 0 15px}
</style>
