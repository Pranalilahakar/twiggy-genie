
const LOCAL_API_BASE = 'http://127.0.0.1:8001'

export function resolveApiBase(env = import.meta.env) {
  const configuredBase =
    typeof env.VITE_API_BASE_URL === 'string'
      ? env.VITE_API_BASE_URL.trim()
      : ''
  const candidate = configuredBase || (env.DEV ? LOCAL_API_BASE : '')

  if (!candidate) {
    return {
      baseUrl: null,
      error:
        'The backend URL is not configured. Set VITE_API_BASE_URL to the API origin.',
    }
  }

  let parsed
  try {
    parsed = new URL(candidate)
  } catch {
    return {
      baseUrl: null,
      error: 'VITE_API_BASE_URL must be a valid API origin.',
    }
  }

  if (
    !['http:', 'https:'].includes(parsed.protocol) ||
    !parsed.hostname ||
    candidate.includes('@') ||
    parsed.username ||
    parsed.password ||
    !['', '/'].includes(parsed.pathname) ||
    parsed.search ||
    parsed.hash
  ) {
    return {
      baseUrl: null,
      error: 'VITE_API_BASE_URL must be an API origin without credentials or a path.',
    }
  }

  if (env.PROD && parsed.protocol !== 'https:') {
    return {
      baseUrl: null,
      error: 'The production API URL must use HTTPS.',
    }
  }

  return { baseUrl: parsed.origin, error: null }
}

export class ApiError extends Error {
  constructor(message, status = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export async function apiRequest(
  path,
  options = {},
  token = null,
  timeoutMs = 30000,
) {
  const { baseUrl, error } = resolveApiBase()
  if (error) {
    throw new ApiError(error)
  }

  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  }

  if (token) {
    headers.Authorization = `Bearer ${token}`
  }

  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), timeoutMs)
  let response

  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...options,
      headers,
      signal: controller.signal,
    })
  } catch {
    if (controller.signal.aborted) {
      throw new ApiError(
        'The request timed out and may have completed. Check your cart or orders before trying again.',
      )
    }
    throw new ApiError('The server could not be reached. Check your connection.')
  } finally {
    clearTimeout(timeout)
  }

  const responseText = await response.text()
  let data = {}
  if (responseText) {
    try {
      data = JSON.parse(responseText)
    } catch {
      throw new ApiError(
        'The server returned an invalid response.',
        response.status,
      )
    }
  }

  if (!response.ok) {
    throw new ApiError(
      typeof data.detail === 'string'
        ? data.detail
        : `Request failed: ${response.status}`,
      response.status,
    )
  }

  return data
}

export async function createProfile(profile) {
  return apiRequest('/api/eval/token', {
    method: 'POST',
    body: JSON.stringify(profile),
  })
}

export async function updateProfile(token, profile) {
  return apiRequest(
    '/api/me',
    {
      method: 'PATCH',
      body: JSON.stringify(profile),
    },
    token,
  )
}

export async function getProfile(token) {
  return apiRequest('/api/me', {}, token)
}

export async function searchRestaurants(token, filters = {}) {
  const params = new URLSearchParams({
    open_only: 'true',
    ...filters,
  })

  return apiRequest(`/api/restaurants/search?${params}`, {}, token)
}

export async function getMenu(token, restaurantId) {
  return apiRequest(
    `/api/restaurants/${encodeURIComponent(restaurantId)}/menu`,
    {},
    token,
  )
}

export async function getCart(token) {
  return apiRequest('/api/cart', {}, token)
}

export async function addCartItem(token, dishId, quantity = 1) {
  return apiRequest(
    '/api/cart/items',
    {
      method: 'POST',
      body: JSON.stringify({ dish_id: dishId, quantity }),
    },
    token,
  )
}

export async function updateCartItem(token, dishId, quantity) {
  return apiRequest(
    `/api/cart/items/${encodeURIComponent(dishId)}`,
    {
      method: 'PATCH',
      body: JSON.stringify({ quantity }),
    },
    token,
  )
}

export async function removeCartItem(token, dishId) {
  return apiRequest(
    `/api/cart/items/${encodeURIComponent(dishId)}`,
    {
      method: 'DELETE',
    },
    token,
  )
}

export async function clearCart(token) {
  return apiRequest(
    '/api/cart',
    {
      method: 'DELETE',
    },
    token,
  )
}

export async function createOrderPreview(token) {
  return apiRequest(
    '/api/orders/preview',
    {
      method: 'POST',
    },
    token,
  )
}

export async function placeOrder(
  token,
  previewId,
  highValueConfirmed = false,
) {
  return apiRequest(
    '/api/orders/place',
    {
      method: 'POST',
      body: JSON.stringify({
        preview_id: previewId,
        confirm: true,
        high_value_confirmed: highValueConfirmed,
      }),
    },
    token,
  )
}

export async function sendGenieMessage(token, message, sessionId = null) {
  return apiRequest(
    '/api/agent/chat',
    {
      method: 'POST',
      body: JSON.stringify({
        message,
        ...(sessionId ? { session_id: sessionId } : {}),
      }),
    },
    token,
    180000,
  )
}

export async function getOrders(token) {
  return apiRequest('/api/orders', {}, token)
}

export async function trackOrder(token, orderId) {
  return apiRequest(
    `/api/orders/${encodeURIComponent(orderId)}/track`,
    {},
    token,
  )
}

export async function cancelOrder(token, orderId, reason = null) {
  return apiRequest(
    `/api/orders/${encodeURIComponent(orderId)}/cancel`,
    {
      method: 'POST',
      body: JSON.stringify({ reason }),
    },
    token,
  )
}
