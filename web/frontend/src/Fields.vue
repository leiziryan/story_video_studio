<script setup lang="ts">
import { computed } from "vue";
const p = defineProps<{ obj: any; schema: any; ui: any; defaults?: any }>();
const keys = computed(() => Object.keys(p.schema.properties || {}));
function value(k: string) {
  const s = p.schema.properties[k];
  return (
    p.defaults?.[k] ??
    s.default ??
    (s.type === "object"
      ? {}
      : s.type === "array"
        ? []
        : s.type === "boolean"
          ? false
          : s.type === "string"
            ? ""
            : (s.minimum ?? 0))
  );
}
function parse(k: string, e: Event) {
  const el = e.target as HTMLTextAreaElement;
  try {
    p.obj[k] = JSON.parse(el.value);
    el.setCustomValidity("");
  } catch {
    el.setCustomValidity("JSON 格式有误");
    el.reportValidity();
  }
}
</script>
<template>
  <div class="fields">
    <div
      v-for="k in keys"
      :key="k"
      :class="{ wide: ['object', 'array'].includes(schema.properties[k].type) }"
    >
      <div class="line">
        <label :title="schema.properties[k].description">{{
          ui[k]?.label || schema.properties[k].title || k
        }}</label>
        <button
          class="link"
          v-if="obj[k] === undefined"
          @click="obj[k] = value(k)"
        >
          ＋ 设置 {{ defaults?.[k] ?? "" }}
        </button>
        <button
          class="link"
          v-else-if="defaults?.[k] !== undefined"
          @click="delete obj[k]"
        >
          恢复默认
        </button>
      </div>
      <template v-if="obj[k] !== undefined">
        <Fields
          v-if="
            schema.properties[k].properties &&
            Object.keys(schema.properties[k].properties).length
          "
          :obj="obj[k]"
          :schema="schema.properties[k]"
          :ui="ui"
        />
        <div v-else-if="schema.properties[k].additionalProperties?.properties">
          <div class="panel" v-for="(v, id) in obj[k]" :key="id">
            <b>{{ id }}</b
            ><Fields
              :obj="v"
              :defaults="k === 'voices' ? { mode: 'text', seed: -1, emotion_weight: 0.6, speed: 1, ...obj.defaults } : undefined"
              :schema="schema.properties[k].additionalProperties"
              :ui="ui"
            />
          </div>
        </div>
        <select v-else-if="schema.properties[k].enum" v-model="obj[k]">
          <option v-for="x in schema.properties[k].enum" :key="x" :value="x">
            {{ x }}
          </option>
        </select>
        <el-switch
          v-else-if="schema.properties[k].type === 'boolean'"
          :disabled="schema.properties[k].const !== undefined"
          v-model="obj[k]"
        />
        <textarea
          v-else-if="['array', 'object'].includes(schema.properties[k].type)"
          :value="JSON.stringify(obj[k], null, 2)"
          @change="parse(k, $event)"
        />
        <el-slider
          v-else-if="ui[k]?.widget === 'slider'"
          v-model="obj[k]"
          :min="schema.properties[k].minimum"
          :max="schema.properties[k].maximum"
          :step="ui[k].step"
          show-input
          :show-input-controls="false"
        />
        <input
          v-else-if="
            ['integer', 'number'].includes(
              [schema.properties[k].type].flat()[0],
            )
          "
          type="number"
          :value="obj[k]"
          :step="schema.properties[k].type === 'integer' ? 1 : 'any'"
          @input="
            obj[k] =
              ($event.target as HTMLInputElement).value === ''
                ? null
                : Number(($event.target as HTMLInputElement).value)
          "
        />
        <input
          v-else
          :value="obj[k] ?? ''"
          @input="
            obj[k] =
              ($event.target as HTMLInputElement).value ||
              (Array.isArray(schema.properties[k].type) ? null : '')
          "
        />
      </template>
    </div>
  </div>
</template>
