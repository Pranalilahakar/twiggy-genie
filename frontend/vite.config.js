import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

function validateProductionApiBase(value) {
  if (!value) {
    throw new Error(
      'VITE_API_BASE_URL is required for production builds; localhost is development-only.',
    )
  }

  let parsed
  try {
    parsed = new URL(value)
  } catch {
    throw new Error('VITE_API_BASE_URL must be a valid API origin.')
  }

  if (
    parsed.protocol !== 'https:' ||
    !parsed.hostname ||
    value.includes('@') ||
    parsed.username ||
    parsed.password ||
    !['', '/'].includes(parsed.pathname) ||
    parsed.search ||
    parsed.hash
  ) {
    throw new Error(
      'VITE_API_BASE_URL must be an HTTPS API origin without credentials or a path.',
    )
  }
}

export default defineConfig(({ mode }) => {
  if (mode === 'production') {
    const fileEnv = loadEnv(mode, process.cwd(), 'VITE_')
    const configuredApiBase =
      process.env.VITE_API_BASE_URL === undefined
        ? fileEnv.VITE_API_BASE_URL
        : process.env.VITE_API_BASE_URL
    validateProductionApiBase(configuredApiBase?.trim())
  }

  return {
    plugins: [react()],
  }
})
