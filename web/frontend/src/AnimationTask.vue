<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage } from "element-plus";

const props = defineProps<{
  project: string; id: string; revision: string; exists: boolean; disabled: boolean;
}>();
const emit = defineEmits(["imported"]);
const file = ref<HTMLInputElement>();
const working = ref(false);
const lip = ref(false);
const fallback = ref("");
const endpoint = computed(() =>
  "/api/animation/" + encodeURIComponent(props.project) + "/" +
  encodeURIComponent(props.id) + "?rev=" + props.revision,
);

async function request(options?: RequestInit) {
  const response = await fetch(endpoint.value + (options && props.exists ? "&replace=true" : ""), options);
  const result = await response.json();
  if (!response.ok) throw Error(result.detail);
  return result;
}

async function copyTask() {
  working.value = true;
  fallback.value = "";
  try {
    const task = await request();
    const prompt = [
      "只制作以下指定分镜，按 prompts/spritekit_animation_prompt.md 执行。使用 Swift、SpriteKit、Metal 离屏渲染和 VideoToolbox 硬件编码。",
      "保留源码和旧版本，输出独立无声 MP4。有配音时另做带声预览。不要写入 assets/videos，不调用 Wan，不执行配音、正式导入或合成。",
      "允许角色静止，禁止自动晃动、全身缩放或用声音驱动身体。仅 simple 模式允许对白驱动嘴部。",
      JSON.stringify({ ...task, lip_sync: lip.value ? "simple" : "off" }, null, 2),
    ].join("\n");
    try {
      await navigator.clipboard.writeText(prompt);
      ElMessage.success("已复制 " + task.shot.id + " · " + task.duration_source + " · " + task.frames + " 帧");
    } catch {
      fallback.value = prompt;
      ElMessage.warning("请在下方文本框中手动复制任务");
    }
  } catch (e) {
    ElMessage.error(String(e));
  } finally {
    working.value = false;
  }
}

async function upload() {
  const clip = file.value?.files?.[0];
  if (!clip || props.disabled) return;
  file.value!.value = "";
  if (!/\.mp4$/i.test(clip.name)) return ElMessage.error("请选择 MP4 文件");
  if (!confirm("将 " + clip.name + " 导入 " + props.project + " / " + props.id +
      (props.exists ? "？现有视频将备份后替换。" : "？"))) return;
  working.value = true;
  try {
    const result = await request({
      method: "PUT", body: clip, headers: { "X-Studio": "local" },
    });
    emit("imported");
    ElMessage.success("已导入 " + result.width + "×" + result.height + " · " + Number(result.duration).toFixed(2) + " 秒");
  } catch (e) {
    ElMessage.error(String(e));
  } finally {
    working.value = false;
  }
}
</script>

<template>
  <section class="panel">
    <div class="line wrap">
      <label>嘴型（仅本次任务）</label>
      <select v-model="lip" @change="fallback = ''">
        <option :value="false">关闭</option>
        <option :value="true">简单开合</option>
      </select>
      <button :disabled="disabled || working" @click="copyTask">复制 SpriteKit 动画任务</button>
      <button :disabled="disabled || working" @click="file?.click()">导入分镜 MP4</button>
      <input hidden type="file" ref="file" accept=".mp4,video/mp4" @change="upload" />
    </div>
    <small>{{ disabled ? "请先保存项目并等待任务结束。" : "仅复制任务，由你交给 Codex。导入后在上方预览，合成时忽略视频内置音轨。" }}</small>
    <textarea v-if="fallback" readonly rows="6" :value="fallback" @focus="($event.target as HTMLTextAreaElement).select()" />
  </section>
</template>
