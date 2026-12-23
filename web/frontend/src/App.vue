<script setup lang="ts">
import { computed, ref, watch, onMounted } from "vue";
import { ElMessage } from "element-plus";
import Ajv from "ajv";
import CodexExamples from "./CodexExamples.vue";
import ServeStatus from "./ServeStatus.vue";
import VoiceBalance from "./VoiceBalance.vue";
import TtsLab from "./TtsLab.vue";
import Fields from "./Fields.vue";

const tabs = [
  "故事策划",
  "角色与场景",
  "分镜编辑",
  "配音与字幕",
  "渲染配置",
  "生产任务",
  "JSON 与版本",
  "TTS 调试",
];
const meta = ref<any>(),
  data = ref<any>(),
  name = ref(""),
  revision = ref(""),
  disk = ref(""),
  files = ref<string[]>([]),
  versions = ref<string[]>([]);
const tab = ref(0),
  index = ref(0),
  group = ref("video"),
  dialog = ref(false),
  newName = ref(""),
  template = ref(""),
  theme = ref(""),
  age = ref("6–9 岁"),
  style = ref("水彩绘本"),
  pref = ref("AI 推荐"),
  ratio = ref("16:21");
const s = computed(() => data.value?.story),
  c = computed(() => data.value?.config),
  shot = computed(() => s.value?.shots?.[index.value]);
const dirty = computed(
  () => !!data.value && disk.value !== JSON.stringify(data.value),
);
const log = ref(""),
  busy = ref(false),
  server = ref<string[]>([]),
  local = ref<string[]>([]),
  pending = ref(false),
  jsonKey = ref("story"),
  raw = ref(""),
  jsonEdited = ref(false);
const pretty = (x: any) => JSON.stringify(x, null, 2),
  copy = (x: any) => JSON.parse(JSON.stringify(x));
const state = computed(() => [...new Set([...local.value, ...server.value])]);
const videos = computed(() =>
  s.value.shots.filter((x) => x.visual_mode === "video"),
);
const events = computed(() =>
  s.value.shots.flatMap((x) => x.voice_events ?? []),
);
const ui = computed(() => meta.value.schemas.ui);
const rules = computed(() => meta.value.schemas.config);
const controls = computed(() => {
  const a =
    meta.value.schemas.story.properties.shots.items.properties.voice_events
      .items.properties;
  return {
    properties: Object.fromEntries(
      Object.entries(a).filter(
        ([k]) =>
          ![
            "id",
            "type",
            "speaker_id",
            "text",
            "subtitle_text",
            "emotion_text",
          ].includes(k),
      ),
    ),
  };
});
const steps = [
  { title: "配音", buttons: [["prepare","生成配音清单"],["tts-plan","配音预检"],["tts","生成全部配音"]] },
  { title: "分镜", buttons: [["visual-prepare","准备分镜任务"],["visual-render","渲染缺失素材"],["preview","生成全部预览"]] },
  { title: "成片", buttons: [["validate","检查素材"],["subtitles","生成字幕"],["render","合成成片"]] },
];
const locked = computed(() => busy.value || dirty.value || jsonEdited.value || pending.value || !!state.value.length || !revision.value);
const sources = ref<string[]>([]), tasks = ref<string[]>([]);
const balance = ref<any>(null);
const shotInfo = ref<Record<string,any>>({});
function voiceStatus(id:string) {
  if (!asset(id,"voice")) return "待生成";
  const info = shotInfo.value[id];
  return info?.voice_current ? Number(info.seconds).toFixed(2)+" 秒" : "需更新";
}
const historyPath = (sid:string, v:string) =>
  "/api/history-preview/"+encodeURIComponent(name.value)+"/"+encodeURIComponent(sid)+"/"+v;

const previewPath = (id:string) => "build/previews/" + id + ".mp4";
const hasPreview = (id:string) => files.value.includes(previewPath(id));
function inventory(r:any) {
  sources.value = r.sources;
  tasks.value = r.tasks;
  shotInfo.value = r.shot_info;
  balance.value = r.balance;
  files.value = r.files;
  stamp.value = Date.now();
}
const full = computed(() => s.value?.visual_plan?.video_backend === "threejs");
function syncCount() {
  if (full.value) return;
  s.value.visual_plan ??= {video_backend:"python"};
  s.value.visual_plan.max_video_shots = videos.value.length;
}
function editShot(i:number) {
  index.value = i;
  navigate(2);
}
const stamp = ref(Date.now());
const media = (path: string) =>
  "/api/media/" +
  encodeURIComponent(name.value) +
  "/" +
  path.split("/").map(encodeURIComponent).join("/") +
  "?v=" +
  stamp.value;
function asset(id: string, folder = "images") {
  return (
    files.value.find((f) =>
      f.startsWith("assets/" + folder + "/" + id + "."),
    ) || ""
  );
}
function play(id: string) {
  return asset(id, "voice_events") || asset(id, "voice");
}
const checks: any = {};
async function api(path: string, method = "GET", body?: any) {
  const r = await fetch("/api/" + path, {
    method,
    headers: { "Content-Type": "application/json", "X-Studio": "local" },
    body: JSON.stringify(body),
  });
  const out = await r.json();
  if (!r.ok) {
    const msg =
      typeof out.detail === "string" ? out.detail : pretty(out.detail);
    ElMessage.error(msg);
    throw Error(msg);
  }
  return out;
}
let serial = 0,
  timer: number;
watch(
  data,
  () => {
    if (!data.value) return;
    const n = ++serial;
    local.value = Object.keys(checks).flatMap((k) =>
      checks[k](data.value[k])
        ? []
        : checks[k].errors.map((e) => k + e.instancePath + " " + e.message),
    );
    server.value = [];
    pending.value = true;
    clearTimeout(timer);
    timer = window.setTimeout(async () => {
      try {
        let a = await api("check", "POST", data.value);
        if (n === serial) server.value = a;
      } catch {
        if (n === serial) server.value = ["检查服务不可用"];
      } finally {
        if (n === serial) pending.value = false;
      }
    }, 250);
  },
  { deep: true },
);
function accept(n: string, r: any) {
  name.value = n;
  data.value = r.data;
  revision.value = r.revision;
  disk.value = JSON.stringify(r.data);
  inventory(r);
  versions.value = r.versions;
  stamp.value = Date.now();
  jsonEdited.value = false;
  if (!shot.value) index.value = 0;
  raw.value = pretty(data.value[jsonKey.value]);
  if (r.running && !busy.value) listen(r.running);
}
function discard() {
  return (
    !busy.value &&
    (!(dirty.value || jsonEdited.value) || confirm("放弃未保存的修改？"))
  );
}
async function open(n: string) {
  if (!n || !discard()) {
    (document.querySelector("header select") as HTMLSelectElement).value =
      name.value;
    return;
  }
  const r = await api("project/" + encodeURIComponent(n));
  index.value = 0;
  log.value = "";
  accept(n, r);
}
async function navigatorCopy() {
  await navigator.clipboard.writeText(
    (document.querySelector("textarea[readonly]") as HTMLTextAreaElement).value,
  );
  ElMessage.success("已复制");
}
function wizard() {
  ratio.value = meta.value.template.story.aspect_ratio;
  newName.value = "";
  theme.value = "";
  template.value = "";
  dialog.value = true;
}
async function create() {
  if (!newName.value.trim() || !discard()) return;
  let d = template.value
    ? (await api("project/" + encodeURIComponent(template.value))).data
    : copy(meta.value.template);
  if (!template.value) {
    const t = d.story;
    t.continuity_bible.global_style_lock = style.value + "，无文字";
    t.project_title = theme.value || newName.value;
    t.target_audience = age.value;
    t.style_guide.visual_style = style.value;
    t.aspect_ratio = ratio.value;
    const size =
      ratio.value === "16:21" ? [1024, 1344] : ratio.value === "1:1"
        ? [1024, 1024]
        : ratio.value === "9:16"
          ? [1080, 1920]
          : [1920, 1080];
    t.visual_plan.image_resolution = size.join("x");
    d.config.video.width = size[0];
    d.config.video.height = size[1];
    t.planning = {
      theme: theme.value || newName.value,
      scene_preference: pref.value,
    };
    t.shots[0].image_prompt = t.shots[0].image_prompt.replace(
      "水彩绘本，16:21",
      style.value + "，" + ratio.value,
    );
  }
  const n = newName.value.trim(),
    r = await api("project/" + encodeURIComponent(n), "PUT", { data: d });
  meta.value.projects.push(n);
  dialog.value = false;
  tab.value = index.value = 0;
  log.value = "";
  accept(n, r);
}
async function save() {
  if (jsonEdited.value) return ElMessage.warning("请先应用 JSON");
  accept(
    name.value,
    await api("project/" + encodeURIComponent(name.value), "PUT", {
      data: data.value,
      revision: revision.value,
    }),
  );
  ElMessage.success("已保存到项目目录");
}
function navigate(i: number) {
  if (jsonEdited.value && !confirm("放弃未应用的 JSON？")) return;
  jsonEdited.value = false;
  tab.value = i;
  raw.value = pretty(data.value[jsonKey.value]);
}
function apply() {
  try {
    const x = JSON.parse(raw.value.replace(/^\s*```json\s*|\s*```\s*$/gi, ""));
    const k = jsonKey.value;
    if (!checks[k](x))
      throw Error(
        checks[k].errors
          .map((e) => e.instancePath + " " + e.message)
          .join("；"),
      );
    data.value[k] = x;
    index.value = 0;
    jsonEdited.value = false;
    raw.value = pretty(x);
    if (k === "story") {
      syncVoices();
      const size = x.visual_plan?.image_resolution?.split("x").map(Number);
      if (size?.length === 2 && size.every(Number.isInteger)) {
        c.value.video.width = size[0];
        c.value.video.height = size[1];
      }
    }
    ElMessage.success("已更新草稿，请检查后保存");
  } catch (e) {
    ElMessage.error(String(e));
  }
}
function syncVoices() {
  const t = c.value.tts;
  t.voices ??= {};
  for (const v of s.value.voice_cast || [])
    t.voices[v.id] ??= { reference: "assets/reference/" + v.id + ".wav" };
}
async function restore(v: string) {
  if (!discard()) return;
  data.value = await api("version/" + encodeURIComponent(name.value) + "/" + v);
  index.value = 0;
  jsonEdited.value = false;
  navigate(6);
}
function download(k: string) {
  let a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([pretty(data.value[k])], { type: "application/json" }),
  );
  a.download = k === "story" ? "story.json" : "render_config.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function uid(arr: any[], prefix: string) {
  let n = 1;
  while (arr.some((x) => x.id === prefix + String(n).padStart(3, "0"))) n++;
  return prefix + String(n).padStart(3, "0");
}
function syncName(x: any) {
  for (const v of s.value.voice_cast || [])
    if (v.character_id === x.id) v.name = x.name;
}
function addCharacter() {
  let t = s.value,
    id = uid(t.characters, "char_"),
    n = "角色" + (t.characters.length + 1);
  t.characters.push({
    id,
    name: n,
    appearance: "",
    identity_lock: "",
    wardrobe_lock: "",
  });
  t.voice_cast.push({
    id: uid(t.voice_cast, "voice_"),
    name: n,
    type: "character",
    character_id: id,
    voice_description: "",
  });
  syncVoices();
}
function relink() {
  s.value.shots.forEach((x, i) => {
    if (!x.continuity || !i) return;
    const prev = s.value.shots[i - 1];
    if (prev.scene_id !== x.scene_id) x.continuity.relation = "location_change";
    else if (x.continuity.relation === "location_change")
      x.continuity.relation = "continuous_action";
  });
}
function addShot() {
  let a = s.value.shots,
    x = copy(shot.value);
  x.id = uid(a, "shot_");
  x.shot_no = a.length + 1;
  x.title = "新分镜";
  x.voice_events = [];
  x.image_prompt = "";
  x.visual_description = "";
  if (x.continuity) {
    x.continuity.from_shot_id = a.at(-1).id;
    x.continuity.relation =
      x.scene_id === a.at(-1).scene_id
        ? "continuous_action"
        : "location_change";
  }
  x.sfx_notes = [];
  if (x.animation) x.animation = {action:"", beats:[], ...(full.value ? {motion_level:"subtle"} : {})};
  a.push(x);
  syncCount();
  index.value = a.length - 1;
}
function removeShot() {
  if (s.value.shots.length < 2 || !confirm("移除当前分镜？已有素材会保留。"))
    return;
  const [old] = s.value.shots.splice(index.value, 1);
  index.value = Math.max(0, index.value - 1);
  if (c.value.transitions?.by_shot) delete c.value.transitions.by_shot[old.id];
  s.value.shots.forEach((x, i) => {
    x.shot_no = i + 1;
    if (!x.continuity) return;
    x.continuity.from_shot_id = i ? s.value.shots[i - 1].id : null;
    if (!i) x.continuity.relation = "establishing";
    x.continuity.context_shot_ids = (
      x.continuity.context_shot_ids || []
    ).filter((k) => k !== old.id);
  });
  if (c.value.audio?.sound_effects)
    c.value.audio.sound_effects = c.value.audio.sound_effects.filter((e) => e.shot_id !== old.id);
  syncCount();
  relink();
}
function mode(video: boolean) {
  const x = shot.value,
    q = x.continuity;
  if (video === (x.visual_mode === "video")) return;
  if (video) {
    q.start_state = q.frame_state;
    q.end_state = copy(q.frame_state);
    delete q.frame_state;
    Object.assign(x, {
      visual_mode: "video", camera_motion: "none",
      animation: {action: x.visual_description || "", beats: []},
    });
  } else {
    q.frame_state = q.start_state;
    delete q.start_state;
    delete q.end_state;
    delete x.animation;
    Object.assign(x, {visual_mode: "image", camera_motion: "zoom_in"});
  }
  syncCount();
}
function removeEvent(i:number) {
  const [old] = shot.value.voice_events.splice(i,1);
  const a = shot.value.animation;
  if (a?.beats) a.beats = a.beats.filter((b) => b.event_id !== old.id);
}
function addBeat() {
  const x = shot.value;
  x.animation.beats ??= [];
  x.animation.beats.push({event_id:x.voice_events[0].id, action:""});
}
function addEvent() {
  let a = shot.value.voice_events,
    sp = s.value.voice_cast.find((v) => v.type === "narrator");
  a.push({
    id: uid(
      events.value,
      "voice_" + String(index.value + 1).padStart(3, "0") + "_",
    ),
    type: "narration",
    speaker_id: sp.id,
    text: "",
    emotion_text: "自然、平静，客观讲述眼前发生的事情",
    pause_after_sec: 0.2,
  });
}
function speaker(e: any) {
  e.type =
    s.value.voice_cast.find((v) => v.id === e.speaker_id)?.type === "narrator"
      ? "narration"
      : "dialogue";
}
async function refresh() {
  const n = name.value;
  const r = await api("project/" + encodeURIComponent(n));
  if (n !== name.value) return;
  inventory(r);
  if (revision.value !== r.revision) {
    if (!dirty.value && !jsonEdited.value) accept(n,r);
    else ElMessage.warning("磁盘配置已更新。当前草稿已保留，请先导出草稿再重新加载。");
  }
}
function listen(id: string) {
  busy.value = true;
  log.value = "";
  const es = new EventSource("/api/log/" + id);
  es.onmessage = (e) => {
    const r = JSON.parse(e.data);
    log.value = (log.value + r.lines.join("\n") + "\n").slice(-32000);
    if (r.code !== null) {
      es.close();
      busy.value = false;
      log.value += r.code === 0 ? "任务完成" : "任务失败 · " + r.code;
      refresh();
    }
  };
  es.onerror = () => {
    es.close();
    busy.value = false;
    log.value += "日志连接中断，请刷新项目查看状态";
  };
}
async function run(action: string, sid?:string, options:Record<string,unknown>={}) {
  if (action === "tts-lab" ? busy.value || !revision.value : locked.value) return;
  if (action === "visual-render" && !confirm(
    "将执行该项目的分镜源码及扩展，请确认来源可信。" +
    (sid ? " 将备份并替换 " + sid + " 的正式素材。" : " 已有素材会跳过。")
  )) return;
  if (["tts","render"].includes(action) && !confirm("将运行本地任务并更新生成文件，继续？")) return;
  busy.value = true;
  try {
    listen(
      await api(
        "run/" + encodeURIComponent(name.value) + "/" + action,
        "POST",
        { ...options, revision: revision.value, shot: sid, trusted: action === "visual-render" },
      ),
    );
  } catch {
    busy.value = false;
  }
}
function updateState(e: Event) {
  try {
    shot.value.continuity = JSON.parse((e.target as HTMLTextAreaElement).value);
  } catch {
    ElMessage.error("连续性 JSON 未应用，请检查格式");
  }
}
onMounted(async () => {
  meta.value = await api("meta");
  const ajv = new Ajv({
    strict: false,
    allErrors: true,
    allowUnionTypes: true,
  });
  for (const k of ["story", "config"])
    checks[k] = ajv.compile(meta.value.schemas[k]);
  if (meta.value.projects.length)
    await open(meta.value.projects.includes("demo") ? "demo" : meta.value.projects[0]).catch(() => {});
  if (!data.value) wizard();
});
window.onbeforeunload = (e) => {
  if (data.value && (dirty.value || jsonEdited.value)) e.preventDefault();
};
</script>
<template>
  <header>
    <strong>◈　故事工坊</strong
    ><select
      :value="name"
      @change="open(($event.target as HTMLSelectElement).value)"
      :disabled="busy"
    >
      <option v-for="p in meta?.projects" :key="p">{{ p }}</option></select
    ><button @click="wizard" :disabled="busy">＋ 新建项目</button
    ><span class="grow"></span>
    <ServeStatus :project="revision ? name : ''" :revision="revision" :tab="tab" />
    <template v-if="data"
      ><small>{{
        busy
          ? "任务运行中"
          : dirty || jsonEdited
            ? "草稿未保存"
            : "已与磁盘同步"
      }}</small
      ><button @click="open(name)" :disabled="busy">重新加载</button
      ><button
        class="primary"
        @click="save"
        :disabled="busy || pending || !!state.length || jsonEdited"
      >
        保存版本
      </button></template
    >
  </header>
  <main v-if="data">
    <div class="line wrap">
      <div>
        <small>本地项目　/　{{ name }}</small>
        <h1>{{ s.project_title || name }}</h1>
      </div>
      <span class="grow" /><span class="badge"
        >{{ s.shots.length }} 镜　·　{{ events.length }} 条配音　·　动画 {{ videos.length }} 镜</span
      >
    </div>
    <nav>
      <button
        v-for="(t, i) in tabs"
        :key="i"
        :class="{ active: tab === i }"
        @click="navigate(i)"
      >
        {{ t }}
      </button>
    </nav>
    <TtsLab v-if="tab === 7 && revision" :key="name" :project="name" :tts="c.tts" :events="events"
      :api="api" :media="media" :busy="busy" :log="log" @generate="run('tts-lab', undefined, { trial: $event })" />
    <section v-if="tab === 7 && !revision">请先创建并保存项目。</section>
    <CodexExamples v-if="shot && tab !== 7" :project="name" :story="s" :shot="shot" />
    <details v-if="state.length" class="warn" open>
      <summary>{{ state.length }} 项待检查</summary>
      <div v-for="m in state.slice(0, 8)" :key="m">{{ m }}</div>
    </details>
    <div v-if="tab === 0" class="split">
      <section>
        <h2>故事蓝图</h2>
        <label>片名</label><input v-model="s.project_title" />
        <div class="fields">
          <div>
            <label>目标年龄</label><input v-model="s.target_audience" />
          </div>
          <div>
            <label>目标时长（秒）</label
            ><input type="number" v-model.number="s.target_duration_sec" />
          </div>
        </div>
        <template v-if="s.visual_plan"
          ><div class="fields">
            <div>
              <label>角色与动画</label>
              <p>{{ full ? "Three.js 全动画" : "Python 程序化绘本" }} · 默认关闭嘴型</p>
            </div>
            <div v-if="!full">
              <label>指定动画镜头数</label>
              <input type="number" min="0" v-model.number="s.visual_plan.max_video_shots"/>
              <small>当前 {{ videos.length }} 镜。切换分镜类型会同步实际数量。</small>
            </div></div></template
        ><template v-if="s.style_guide"
          ><label>视觉风格</label><input v-model="s.style_guide.visual_style"
        /></template>
        <template v-if="s.planning"
          ><label>创意主题</label><input v-model="s.planning.theme" /><label
            >场景偏好</label
          ><select v-model="s.planning.scene_preference">
            <option>紧凑 1–2 个</option>
            <option>均衡 3–4 个</option>
            <option>丰富 5 个以上</option>
            <option>AI 推荐</option>
          </select></template
        ><label>故事正文</label
        ><textarea rows="9" v-model="s.story_text"></textarea>
      </section>
      <section>
        <h2>交互式策划</h2>
        <p>
          复制仓库中的策划提示词，到对话模型中逐步确认蓝图。将生成的完整
          story.json 粘贴至「JSON 与版本」中应用。当前分镜不会随正文自动重写。
        </p>
        <textarea
          rows="8"
          readonly
          :value="
            meta.prompt +
            '\n本次创作要求：' +
            pretty({
              主题: s.planning?.theme || s.project_title,
              场景: s.planning?.scene_preference || 'AI 推荐',
              年龄: s.target_audience,
              时长: s.target_duration_sec,
              画幅: s.aspect_ratio,
              分辨率: c.video.width + 'x' + c.video.height,
              帧率: c.video.fps,
              视觉: s.style_guide?.visual_style,
              video_backend: s.visual_plan?.video_backend || 'python',
              strategy: s.visual_plan?.strategy,
              指定动画镜头数: s.visual_plan?.max_video_shots,
            })
          "
          @focus="($event.target as HTMLTextAreaElement).select()"
        ></textarea>
        <button @click="navigatorCopy">复制策划提示词</button
        ><button
          @click="
            jsonKey = 'story';
            navigate(6);
          "
        >
          导入故事 JSON
        </button>
      </section>
    </div>
    <div v-if="tab === 1" class="split">
      <section>
        <div class="line">
          <h2>角色设定</h2>
          <button v-if="s.voice_cast && s.characters" @click="addCharacter">
            ＋ 角色
          </button>
        </div>
        <div v-for="x in s.characters" :key="x.id" class="panel">
          <small>{{ x.id }}</small
          ><template
            v-for="k in [
              'name',
              'appearance',
              'identity_lock',
              'wardrobe_lock',
              'personality',
              'identity_prompt',
            ]"
            :key="k"
            ><label>{{ k }}</label
            ><input v-model="x[k]" @change="syncName(x)"
          /></template>
        </div>
      </section>
      <section>
        <div class="line">
          <h2>空间与光线</h2>
          <button
            @click="
              s.scenes.push({ id: uid(s.scenes, 'scene_'), name: '新场景' })
            "
          >
            ＋ 场景
          </button>
        </div>
        <div v-for="x in s.scenes" :key="x.id" class="panel">
          <small>{{ x.id }}</small
          ><template
            v-for="k in [
              'name',
              'description',
              'spatial_layout',
              'lighting',
              'time_weather',
            ]"
            :key="k"
            ><label>{{ k }}</label
            ><input v-model="x[k]"
          /></template>
        </div>
      </section>
    </div>
    <VoiceBalance v-if="tab === 3" :key="name" :report="balance" :locked="locked"
      :sid="shot.id" :cast="s.voice_cast || []" :media="media" :busy="busy"
      @submit="run('balance', undefined, {balance: $event})" />
    <div v-if="tab === 2 || tab === 3" class="editor">
      <section class="rail">
        <div class="line">
          <h2>分镜</h2>
          <button v-if="s.schema_version === '3.1'" @click="addShot">
            ＋ 新镜头
          </button>
        </div>
        <button
          class="tile"
          v-for="(x, i) in s.shots"
          :key="x.id"
          :class="{ active: index === i }"
          @click="index = Number(i)"
        >
          <img v-if="asset(x.id)" :src="media(asset(x.id))" /><span
            v-else
            class="num"
            >{{ String(+i + 1).padStart(2, "0") }}</span
          >
          <span
            >{{ x.title || x.id
            }}<small
              >{{ x.visual_mode === "video" ? "视频" : "图片" }} ·
              {{ x.voice_events?.length ?? 0 }} 条配音</small
            ></span
          >
        </button>
      </section>
      <section :key="shot.id">
        <div class="line">
          <h2>{{ shot.title }}</h2>
          <small>{{ shot.id }} · 已保存配音 {{ voiceStatus(shot.id) }}</small>
        </div>
        <template v-if="tab === 2">
          <video v-if="hasPreview(shot.id)" controls :src="media(previewPath(shot.id))"/>
          <video v-else-if="shot.visual_mode==='video' && asset(shot.id,'videos')" controls :src="media(asset(shot.id,'videos'))"/>
          <img v-else-if="shot.visual_mode==='image' && asset(shot.id)" class="preview" :src="media(asset(shot.id))"/>
          <p>{{ hasPreview(shot.id) ? '最近一次预览 · 配音、音效与字幕' : '尚无带声预览' }}　·　{{ sources.includes(shot.id) ? '源码就绪' : '待 Codex 创作' }}</p>
          <div class="line wrap">
            <button :disabled="locked" @click="run('visual-prepare',shot.id)">准备本镜任务</button>
            <button :disabled="locked" @click="run('backup',shot.id)">备份本镜</button>
            <button :disabled="locked || !sources.includes(shot.id)" @click="run('visual-render',shot.id)">渲染本镜</button>
            <button :disabled="locked" @click="run('preview',shot.id)">更新预览</button>
            <button :disabled="busy" @click="refresh">重新扫描</button>
          </div>
          <small>返工直接告诉 Codex 项目名、镜头 ID 和修改要求。修改后重新扫描。</small>
          <details v-if="Object.keys(shotInfo[shot.id]?.backups || {}).length"><summary>分镜备份与旧版预览</summary>
            <div v-for="(playable,v) in shotInfo[shot.id].backups" :key="v">
              <small>history/{{ shot.id }}/{{ v }}/</small>
              <a v-if="playable" :href="historyPath(shot.id,String(v))" target="_blank" rel="noopener">查看旧版</a>
            </div>
          </details>
          <pre v-if="log">{{ log }}</pre>
          <label>标题</label><input v-model="shot.title" /><label>场景</label
          ><select v-model="shot.scene_id" @change="relink">
            <option v-for="x in s.scenes" :key="x.id" :value="x.id">
              {{ x.name }}
            </option>
          </select>
          <label>画面描述</label
          ><textarea v-model="shot.visual_description" /><label
            >图片提示词</label
          ><textarea v-model="shot.image_prompt" rows="5" />
          <template v-if="shot.continuity"
            ><div class="line">
              <button
                v-if="!full"
                :class="{ active: shot.visual_mode === 'image' }"
                @click="mode(false)"
              >
                静态图片</button
              ><button
                :class="{ active: shot.visual_mode === 'video' }"
                @click="mode(true)"
              >
                视频分镜
              </button>
            </div>
            <template v-if="shot.visual_mode === 'video'">
              <button v-if="!shot.animation" @click="shot.animation={action:'',beats:[]}">添加动作设计</button>
              <template v-else>
                <label v-if="full">运动等级
                  <select v-model="shot.animation.motion_level">
                    <option v-for="(level,i) in ['ambient','subtle','action','performance','custom']" :key="level" :value="level">L{{ i }} · {{ level }}</option>
                  </select>
                </label>
                <label>主要动作 · 时长由配音和转场决定</label><textarea v-model="shot.animation.action"/>
                <div class="fields">
                  <div><label>情绪与表情</label><input v-model="shot.animation.expression"/></div>
                  <div><label>环境变化</label><input v-model="shot.animation.environment"/></div>
                </div>
                <label>镜头运动</label><input v-model="shot.animation.camera"/>
                <label>动作与台词</label>
                <div v-for="(beat,j) in shot.animation.beats" :key="j" class="panel">
                  <select v-model="beat.event_id"><option v-for="e in shot.voice_events" :key="e.id" :value="e.id">{{ e.id }} · {{ e.text }}</option></select>
                  <input v-model="beat.action" placeholder="这句台词对应的动作"/>
                  <button class="link" @click="shot.animation.beats.splice(j,1)">移除动作</button>
                </div>
                <button :disabled="!shot.voice_events?.length" @click="addBeat">＋ 关联动作</button>
              </template>
            </template>
            <label>音效建议（每行一条）</label>
            <textarea :value="(shot.sfx_notes || []).join('\n')" @change="shot.sfx_notes=($event.target as HTMLTextAreaElement).value.split('\n').filter(Boolean)"/>
            <div v-for="fx in c.audio?.sound_effects?.filter(e=>e.shot_id===shot.id)" class="panel">
              <small>{{ fx.file }} · {{ fx.offset_sec || 0 }} 秒</small>
              <audio v-if="files.includes(fx.file)" controls :src="media(fx.file)"/>
            </div>
            <label>连续性 · continuity</label
            ><textarea
              rows="10"
              class="mono"
              :value="pretty(shot.continuity)"
              @change="updateState"
            />
          </template>
          <label>预计秒数（静默镜头使用）</label
          ><input
            type="number"
            v-model.number="shot.estimated_seconds"
          /><button
            class="link"
            v-if="s.schema_version === '3.1' && s.shots.length > 1"
            @click="removeShot"
          >
            移除分镜
          </button></template
        >
        <template v-else>
          <div class="line wrap">
            <small v-for="v in s.voice_cast" :key="v.id"
              >{{ v.name }} ×
              {{ events.filter((e) => e.speaker_id === v.id).length }}</small
            >
          </div>
          <div class="line wrap">
            <button :disabled="locked" @click="run('tts',shot.id)">生成本镜配音</button>
            <button :disabled="locked" @click="run('preview',shot.id)">更新本镜预览</button>
          </div>
          <pre v-if="log">{{ log }}</pre>
          <audio v-if="play(shot.id)" :src="media(play(shot.id))" controls />
          <template v-if="shot.voice_events && s.voice_cast">
            <div v-for="(e, i) in shot.voice_events" :key="e.id" class="panel">
              <div class="line">
                <small>{{ e.id }}</small
                ><button class="link" @click="removeEvent(Number(i))">
                  移除
                </button>
              </div>
              <select v-model="e.speaker_id" @change="speaker(e)">
                <option v-for="v in s.voice_cast" :value="v.id" :key="v.id">
                  {{ v.name }}
                </option>
              </select>
              <label>朗读文本</label><textarea v-model="e.text" /><label
                >情绪及原因 · emotion_text</label
              ><textarea v-model="e.emotion_text" />
              <small v-if="(e.mode ?? c.tts.voices[e.speaker_id]?.mode ?? c.tts.defaults?.mode) === 'speaker'">speaker 跟随参考音频，保留情绪描述但不发送。</small>
              <label
                >字幕简写（选填）</label
              ><input v-model="e.subtitle_text" />
              <Fields
                :schema="controls"
                :ui="ui"
                :obj="e"
                :defaults="{ mode: 'text', seed: -1, emotion_weight: 0.6, speed: 1, ...c.tts.defaults, ...c.tts.voices[e.speaker_id] }"
              />
              <audio v-if="play(e.id)" :src="media(play(e.id))" controls />
            </div>
            <button @click="addEvent">＋ 语音事件</button></template
          >
          <button
            @click="
              group = 'subtitles';
              navigate(4);
            "
          >
            字幕样式</button
          ><button
            @click="
              group = 'tts';
              navigate(4);
            "
          >
            音色与默认值
          </button>
        </template>
      </section>
    </div>
    <div v-if="tab === 4" class="editor">
      <section class="rail">
        <h2>渲染配置</h2>
        <button
          class="tile"
          v-for="(_, k) in rules.properties"
          :key="k"
          @click="group = String(k)"
          :class="{ active: group === k }"
        >
          {{ ui[k]?.label || k }}
        </button>
      </section>
      <section :key="group">
        <h2>{{ ui[group]?.label || group }}</h2>
        <p>修改当前项目的 render_config.json。配置中的路径相对于项目根目录。</p>
        <p v-if="group === 'tts'">单条配音优先于角色音色，未设置的字段继承项目默认值。只想改变一句时，在分镜中调整。种子设为 -1 自动选择。</p>
        <p v-if="group === 'video'">
          当前编码器 {{ c.video.encoder || 'libx264' }}。VideoToolbox 使用硬件码率，libx264 使用 CRF 和预设。
        </p>
        <Fields
          v-if="rules.properties[group].properties && c[group]"
          :obj="c[group]"
          :schema="rules.properties[group]"
          :ui="ui"
        />
        <Fields
          v-else
          :obj="c"
          :schema="{ properties: { [group]: rules.properties[group] } }"
          :ui="ui"
        />
      </section>
    </div>
    <div v-if="tab === 5" class="split">
      <section>
        <div class="line">
          <h2>素材检查</h2>
          <button @click="refresh">重新扫描</button>
        </div>
        <p>已生成 {{ s.shots.filter(x=>hasPreview(x.id)).length }} / {{ s.shots.length }} 镜预览。扫描只检查文件是否存在。</p>
        <div v-for="(x,i) in s.shots" :key="x.id" class="panel">
          <div class="line wrap"><b>{{ x.id }} · {{ x.title }}</b>
            <button class="link" @click="editShot(Number(i))">{{ hasPreview(x.id) ? '查看预览' : '编辑分镜' }}</button>
          </div>
          <small>配音 {{ voiceStatus(x.id) }}　任务 {{ tasks.includes(x.id) ? '✓' : '—' }}　源码 {{ sources.includes(x.id) ? '✓' : '—' }}　
            {{ x.visual_mode === 'video' ? '动画' : '图片' }} {{ asset(x.id,x.visual_mode==='video'?'videos':'images') ? '✓' : '—' }}</small>
        </div>
        <p v-for="(v, id) in c.tts.voices" :key="id">
          {{ id }} · {{ v.reference || v.voice_id }}
          {{
            files.includes(v.reference) ||
            (c.tts.backend === "serve" && v.voice_id)
              ? "✓"
              : "待配置"
          }}
        </p>
        <p
          v-for="file in [
            'build/tts_manifest.json',
            'build/voice_timeline.json',
            c.subtitles?.output_srt || 'build/subtitles.srt',
            c.output || 'build/final.mp4',
          ]"
          :key="file"
        >
          {{ file }} {{ files.includes(file) ? "✓" : "待生成" }}
        </p>
      </section>
      <section>
        <h2>生产任务</h2>
        <p>{{ dirty ? "请先保存项目。" : "每一步单独启动，完成后停止。" }}</p>
        <div v-for="(step,i) in steps" class="stage" :key="step.title">
          <h3>{{ i+1 }} · {{ step.title }}</h3>
          <p v-if="i===0">试听后可在「配音与字幕」单独重做。</p>
          <p v-if="i===1">准备任务后，告诉 Codex「制作 {{ name }} 的全部分镜、音效和预览」。完成后重新扫描。渲染按钮只运行已有源码。</p>
          <div class="line wrap">
            <button v-for="[action,label] in step.buttons" :key="action" :class="{primary:action==='render'}"
              :disabled="locked || (action==='visual-render' && !sources.length)" @click="run(action)">{{ label }}</button>
          </div>
        </div>
        <pre>{{ log || "等待运行任务" }}</pre>
        <video
          v-if="files.includes(c.output)"
          controls
          :src="media(c.output)"
        />
      </section>
    </div>
    <section v-if="tab === 6">
      <div class="line wrap">
        <select
          style="width: 200px"
          :disabled="jsonEdited"
          v-model="jsonKey"
          @change="navigate(6)"
        >
          <option value="story">story.json</option>
          <option value="config">render_config.json</option>
        </select>
        <button @click="apply" class="primary">应用 JSON</button
        ><button @click="navigate(6)">重置编辑框</button
        ><button
          :disabled="jsonEdited || !!state.length || pending"
          @click="download(jsonKey)"
        >
          下载当前文件
        </button>
      </div>
      <textarea
        class="mono"
        rows="20"
        v-model="raw"
        @input="jsonEdited = true"
      />
      <h2>历史版本</h2>
      <p>每次覆盖前备份两个 JSON。恢复只加载为草稿，不回滚媒体文件。</p>
      <button v-for="v in versions" :key="v" @click="restore(v)">
        {{ new Date(Number(v) / 1e6).toLocaleString() }}
      </button>
    </section>
  </main>
  <el-dialog v-model="dialog" title="新建本地项目" width="min(92vw,560px)">
    <label>项目目录名</label><input v-model="newName" /><label>复用模板</label
    ><select v-model="template">
      <option value="">从绘本样例开始</option>
      <option v-for="x in meta?.projects" :key="x">{{ x }}</option>
    </select>
    <template v-if="!template"
      ><label>故事主题</label><input v-model="theme" /><label>年龄</label
      ><input v-model="age" /><label>场景偏好</label
      ><select v-model="pref">
        <option>紧凑 1–2 个</option>
        <option>均衡 3–4 个</option>
        <option>丰富 5 个以上</option>
        <option>AI 推荐</option>
      </select>
      <label>视觉风格</label
      ><select v-model="style">
        <option>水彩绘本</option>
        <option>2D 数字卡通</option>
        <option>剪纸拼贴</option>
        <option>彩铅手绘</option>
      </select>
      <label>画幅</label
      ><select v-model="ratio">
        <option value="16:21">16:21 · 1024×1344</option>
        <option>1:1</option>
        <option>9:16</option>
        <option>16:9</option>
      </select></template
    >
    <p>仅创建配置与素材目录。样例正文及分镜可在策划后替换。</p>
    <button @click="create" class="primary" :disabled="!newName.trim()">
      创建项目
    </button></el-dialog
  >
</template>
