<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ElMessage } from "element-plus";

const props = defineProps<{
  project: string;
  story: any;
  shot: any;
}>();
const examples = computed(() => {
  const { project, story, shot } = props;
  const target = `项目「${project}」的 ${shot.id}`;
  const animated = shot.visual_mode === "video";
  const style = story.style_guide?.visual_style || "水彩绘本";
  const full = story.visual_plan?.video_backend === "threejs";
  const count = story.visual_plan?.max_video_shots ??
    story.shots.filter((s) => s.visual_mode === "video").length;
  const focus = shot.animation?.action || shot.visual_description || shot.title || "角色动作";
  return [
    ["创作故事", `为项目「${project}」创作一个适合${story.target_audience || "5～8 岁儿童"}的故事，画风为${style}，约 ${story.target_duration_sec || 90} 秒，${full ? "采用 Three.js 全动画" : "安排 " + count + " 个动画分镜"}。只交付 story.json。`],
    ["批量制作全部分镜", `按照项目「${project}」的故事和实际配音时间线，制作全部${full ? "" : "静态图和"}动画分镜，生成并配置音效，为每个镜头输出带配音、音效和字幕的预览。保留可重跑的源码，先不要合成全片。`],
    [animated ? "检查动画分镜" : "检查静态分镜", animated
      ? `检查${target} 的动作自然度，重点分析「${focus}」。指出不自然的地方和对应时间，先不要修改。`
      : `检查${target} 的静态画面，核对角色姿态、表情和道具是否符合故事，指出问题，先不要修改。`],
    ["单分镜返工", `只返工${target}。${animated ? "调整动作节奏，让重心变化和停顿更自然，同步调整动作音效" : "调整角色姿态和视线，让情绪更贴合情节"}，保持角色造型、背景、配音和镜头总时长不变。先备份旧版，改完更新本镜预览。`],
  ];
});
const drafts = ref<string[]>([]);
watch(examples, (items) => { drafts.value = items.map(([, text]) => text); }, { immediate: true });
const areas: Record<number, HTMLTextAreaElement | null> = {};
async function copyExample(i: number) {
  try {
    await navigator.clipboard.writeText(drafts.value[i]);
    ElMessage.success("已复制" + examples.value[i][0] + "示例");
  } catch {
    areas[i]?.select();
    ElMessage.warning("浏览器未允许复制，已选中文本，请手动复制");
  }
}
</script>

<template>
  <details class="examples">
    <summary>如何与 Codex 交互 · {{ project }} / {{ shot.id }} · 复制示例</summary>
    <p>可先改写再复制。复制不会启动任务。切换项目、分镜或修改相关设定后，示例会重置。</p>
    <div class="fields">
      <div v-for="([title], i) in examples" :key="i">
        <div class="line">
          <b>{{ i+1 }}. {{ title }}</b>
          <button :aria-label="'复制'+title+'示例'" :disabled="!drafts[i]?.trim()"
            @click="copyExample(i)">复制</button>
        </div>
        <textarea :ref="el => areas[i] = el as HTMLTextAreaElement | null" :aria-label="title+'示例'" v-model="drafts[i]" rows="4"/>
        <small v-if="i===2 && shot.visual_mode==='video'">限定范围时可加上「只分析镜内第 2.5～4.5 秒」。</small>
      </div>
    </div>
  </details>
</template>

<style scoped>
.examples { margin-bottom: 20px; background: white; border: 1px solid var(--line); border-radius: 12px; padding: 14px 18px; }
summary { cursor: pointer; color: var(--accent); overflow-wrap: anywhere; }
.line { justify-content: space-between; margin: 10px 0; }
textarea { width: 100%; font-size: 14px; }
p { color: var(--muted); font-size: 14px; }
</style>
