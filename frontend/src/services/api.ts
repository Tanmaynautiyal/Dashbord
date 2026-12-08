import axios from 'axios'

const getBaseUrl = () => {
  const envUrl = import.meta.env.VITE_API_URL?.replace(/\/+$/, '')
  if (envUrl) {
    return envUrl.endsWith('/api') ? envUrl : `${envUrl}/api`
  }
  return '/api'
}

const API_BASE_URL = getBaseUrl()

export const api = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
})

// Attach JWT token to every request if available
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('auth_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Expire the current browser session when its bearer token is rejected.
api.interceptors.response.use(
  (res) => res,
  (error) => {
    const token = localStorage.getItem('auth_token')
    if (token && error.response?.status === 401 && error.config?.headers?.Authorization === `Bearer ${token}`) {
      localStorage.removeItem('auth_token')
      localStorage.removeItem('auth_user')
      window.dispatchEvent(new Event('auth:expired'))
    }
    return Promise.reject(error)
  }
)
