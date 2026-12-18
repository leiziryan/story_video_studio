<script setup lang="ts">
import { computed, ref } from "vue";
type Result = {
  pages: string[];
  count: number;
  mode: "normal" | "detail" | "local";
  duration: number;
  options: { start?: number; end?: number; fps?: number };
};
const props = defineProps<{
  disabled: boolean;
  result?: Result;
  media: (path: string) => string;
}>();
const emit = defineEmits<{ generate: [options: Record<string, unknown>] }>();
const mode = ref("normal"), start = ref(0), end = ref(1), fps = ref(10);
const modes = { normal: "常规 · 按时长", detail: "详查 · 4 fps", local: "局部加密" };
const invalid = computed(() => mode.value === "local" &&
  !(Number.isFinite(start.value) && Number.isFinite(end.value) &&
    start.value >= 0 && end.value > start.value && end.value <= (props.result?.duration ?? Infinity)));
function generate() {
  if (invalid.value || props.disabled) return;
  emit("generate", mode.value === "local"
    ? { start: start.value, end: end.value, fps: fps.value }
    : { detail: mode.value === "detail" });
}
</script>

<template>
  <details class="review" :open="!!result">
    <summary>本镜抽样拼图{{ result ? ' · '+result.count+' 帧' : '' }}</summary>
    <p>仅在本机生成拼图，不上传、不触发 AI。需要 AI 视觉检查时，请另行告诉 Codex 镜头和范围。</p>
    <div class="line wrap">
      <button v-for="(label,key) in modes" :key="key" :class="{active:mode===key}"
        @click="mode=key">{{ label }}</button>
    </div>
    <div v-if="mode==='local'" class="line wrap">
      <label>开始（秒）<input type="number" step="0.01" min="0" v-model.number="start"/></label>
      <label>结束（秒）<input type="number" step="0.01" min="0" v-model.number="end"/></label>
      <label>每秒帧数<select v-model.number="fps">
        <option v-for="f in [8,9,10,11,12]" :key="f">{{f}}</option>
      </select></label>
    </div>
    <p v-if="invalid">请填写有效的镜头内时间范围，结束时间须晚于开始时间。</p>
    <button :disabled="disabled || invalid" @click="generate">生成本镜拼图</button>
    <template v-if="result">
      <p>最近一次 · {{ modes[result.mode] }}
        <span v-if="result.mode==='local'">{{result.options.start}}–{{result.options.end}} 秒 · {{result.options.fps || 10}} fps</span>
        · 原片 {{result.duration.toFixed(3)}} 秒 · {{result.pages.length}} 张</p>
      <a v-for="(path,i) in result.pages" :key="path" :href="media(path)" target="_blank" rel="noopener">
        <img loading="lazy" :src="media(path)" :alt="'抽样拼图 '+(i+1)"/>
      </a>
    </template>
  </details>
</template>

<style scoped>
.review { padding: 14px; border: 1px solid var(--line); border-radius: 12px; }
p { color: var(--muted); font-size: 14px; }
.line { margin-bottom: 12px; }
label { flex: 1; min-width: 105px; }
img { width: 100%; border-radius: 6px; }
</style>
