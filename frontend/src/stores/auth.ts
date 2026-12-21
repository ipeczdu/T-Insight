import { defineStore } from 'pinia'
import { ref } from 'vue'

const KEY = 'tinsight.token'

// sessionStorage: the token is dropped when the browser tab/session ends.
export const useAuthStore = defineStore('auth', () => {
  const token = ref<string>(sessionStorage.getItem(KEY) ?? '')

  function login(value: string) {
    token.value = value.trim()
    sessionStorage.setItem(KEY, token.value)
  }

  function logout() {
    token.value = ''
    sessionStorage.removeItem(KEY)
  }

  return { token, login, logout }
})
