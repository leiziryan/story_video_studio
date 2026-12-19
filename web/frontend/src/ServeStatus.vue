<script setup lang="ts">
import { ref, watch } from "vue";

const props = defineProps<{ project: string; revision: string; tab: number }>();
const labels = {
  checking: ["检测中…", ""],
  ok: ["已认证", "本机服务已接受共享令牌。"],
  starting: ["已认证 · 准备中", "服务尚未就绪，稍后重试。"],
  offline: ["未连接", "请运行 bash yovoice/start.sh，确认端口后重试。"],
  unauthorized: ["认证失败", "请停止旧服务，用 bash yovoice/start.sh 和 bash web/start.sh 重启。"],
  token: ["令牌不可用", "请检查共享令牌文件的权限，并用启动脚本重启。"],
  config: ["地址配置异常", "检查已保存的 tts.serve 本机地址和 token_env。"],
  unexpected: ["接口异常", "请确认该端口运行的是 YoVoice Serve。"],
  error: ["检测失败", "请检查工作台后端是否已更新并运行。"],
};
const state = ref<keyof typeof labels>("checking");
const address = ref("");
const checked = ref("");
let serial = 0;
async function check() {
  const id = ++serial;
  state.value = "checking";
  address.value = "";
  checked.value = "";
  try {
    const res = await fetch("/api/yovoice/status?name=" + encodeURIComponent(props.project), {
      signal: AbortSignal.timeout(6000),
    });
    if (!res.ok) throw Error();
    const data = await res.json();
    if (id !== serial) return;
    state.value = Object.hasOwn(labels, data.state) ? data.state : "error";
    address.value = data.url ?? "";
  } catch {
    if (id === serial) state.value = "error";
  } finally {
    if (id === serial) checked.value = new Date().toLocaleTimeString();
  }
}
watch(() => [props.project, props.revision], check, { immediate: true });
watch(() => props.tab, t => { if (t === 7) check(); });
</script>
<template>
  <div class="serve">
    <div class="line">
      <span role="status" :class="state" :title="[address, checked, labels[state][1]].join(' ')">
        YoVoice · {{ labels[state][0] }}
      </span>
      <button class="link" :disabled="state === 'checking'" @click="check">测试连接</button>
    </div>
    <small v-if="state !== 'ok' && state !== 'checking'">{{ address }} {{ labels[state][1] }}</small>
    <small v-else-if="state === 'ok'">{{ address }} · {{ checked }}</small>
  </div>
</template>
<style scoped>
.serve { max-width: 345px; font-size: 14px; }
span { font-weight: 600; color: #a33d22; }
span.ok { color: #167050; }
span.checking, span.starting { color: var(--muted); }
small { font-size: 12px; }
button.link { padding: 2px; }
</style>
