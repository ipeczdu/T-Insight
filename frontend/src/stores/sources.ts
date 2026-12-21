import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '@/api'
import type { ConnectorType, Source } from '@/api/types'

/** Cached source + connector catalog, shared by pages that need source names. */
export const useSourcesStore = defineStore('sources', () => {
  const sources = ref<Source[]>([])
  const connectors = ref<ConnectorType[]>([])
  const byId = computed(() => Object.fromEntries(sources.value.map((s) => [s.id, s])))

  async function refresh() {
    sources.value = await api.sources()
  }

  async function loadConnectors() {
    if (!connectors.value.length) connectors.value = await api.connectors()
  }

  const nameOf = (id: string | null | undefined) => (id ? byId.value[id]?.name ?? id : '')

  return { sources, connectors, byId, refresh, loadConnectors, nameOf }
})
