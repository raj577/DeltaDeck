import axios from 'axios'

// Create axios instance with base configuration
const api = axios.create({
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
})

api.interceptors.response.use(undefined, error => {
  if (axios.isCancel(error)) throw error
  const { status, data } = error.response || {}
  const detail = data?.detail || data?.message
  if (typeof detail === 'string') throw new Error(detail)
  if (!status || status === 502 || status === 504) {
    throw new Error('Market API is unreachable. Check that the FastAPI backend is running.')
  }
  throw new Error(`Market API returned HTTP ${status}.`)
})

// Retry logic for failed requests
const retryRequest = async (requestFn, maxRetries = 3, delay = 1000) => {
  for (let attempt = 1; attempt <= maxRetries; attempt++) {
    try {
      return await requestFn()
    } catch (error) {
      if (attempt === maxRetries) {
        throw error
      }
      console.warn(`Request failed (attempt ${attempt}/${maxRetries}), retrying in ${delay}ms...`)
      await new Promise(resolve => setTimeout(resolve, delay))
      delay *= 2 // Exponential backoff
    }
  }
}

export const apiService = {
  // Health check
  async checkHealth() {
    const response = await api.get('/health')
    return response.data
  },

  // API status
  async getApiStatus() {
    const response = await api.get('/api/status')
    return response.data
  },

  // Current prices
  async fetchCurrentPrices(signal) {
    const response = await api.get('/api/prices', { signal })
    return response.data
  },

  // Spread recommendations
  async fetchRecommendations(symbol = 'NIFTY', strikesRange = 6) {
    return retryRequest(async () => {
      const response = await api.post('/api/recommendations', {
        symbol: symbol.toUpperCase(),
        strikes_range: strikesRange
      })
      return response.data
    })
  },

  // Quick recommendations (GET endpoint)
  async fetchQuickRecommendations(symbol = 'NIFTY', signal) {
    return retryRequest(async () => {
      const response = await api.get(`/api/recommendations/${symbol.toUpperCase()}`, { signal })
      return response.data
    })
  },

  // Chart data
  async fetchChartData(symbol = 'NIFTY', interval = 'ONE_MINUTE', fromDate = null, toDate = null) {
    return retryRequest(async () => {
      const params = {
        symbol: symbol.toUpperCase(),
        interval
      }

      if (fromDate) params.from_date = fromDate
      if (toDate) params.to_date = toDate

      const response = await api.get('/api/chart-data', { params })
      return response.data
    })
  },

  // Top gainers/losers
  async fetchGainersLosers(dataType = 'PercOIGainers', expiryType = 'NEAR') {
    return retryRequest(async () => {
      const response = await api.get('/api/gainers-losers', {
        params: {
          data_type: dataType,
          expiry_type: expiryType
        }
      })
      return response.data
    })
  },

  // WebSocket info
  async getWebSocketInfo() {
    const response = await api.get('/api/websocket-info')
    return response.data
  }
}

// Export individual functions for convenience
export const {
  checkHealth,
  getApiStatus,
  fetchCurrentPrices,
  fetchRecommendations,
  fetchQuickRecommendations,
  fetchChartData,
  fetchGainersLosers,
  getWebSocketInfo
} = apiService

export default apiService
