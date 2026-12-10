<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="initialLoading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="loadError && !recommendation" class="error">{{ loadError }}</div>
    <div v-else>
      <div class="card budget-card">
        <div class="budget-row">
          <label for="budget-slider" class="budget-label">{{ t('restocking.budgetLabel') }}</label>
          <span class="budget-value">{{ formatMoney(budget) }}</span>
        </div>
        <input
          id="budget-slider"
          v-model.number="budget"
          class="budget-slider"
          type="range"
          min="0"
          :max="maxBudget"
          step="500"
        />
        <div class="budget-scale">
          <span>{{ formatMoney(0) }}</span>
          <span>{{ formatMoney(maxBudget) }}</span>
        </div>
      </div>

      <div v-if="loadError" class="error">{{ loadError }}</div>

      <div class="stats-grid" :class="{ stale: refreshing }">
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.budget') }}</div>
          <div class="stat-value">{{ formatMoney(budget) }}</div>
        </div>
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.totalCost') }}</div>
          <div class="stat-value">{{ formatMoney(totalCost) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.remainingBudget') }}</div>
          <div class="stat-value">{{ formatMoney(remainingBudget) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.itemsSelected') }}</div>
          <div class="stat-value">{{ items.length }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.longestLeadTime') }}</div>
          <div class="stat-value">{{ t('restocking.days', { count: longestLeadTime }) }}</div>
        </div>
      </div>

      <div v-if="orderSuccess" class="notice success-notice">
        <span>{{ t('restocking.orderPlaced', { number: orderSuccess.order_number, date: formatDate(orderSuccess.expected_delivery) }) }}</span>
        <router-link to="/orders">{{ t('restocking.viewOrders') }}</router-link>
      </div>
      <div v-if="orderError" class="notice error-notice">{{ orderError }}</div>

      <div class="card" :class="{ stale: refreshing }">
        <div class="card-header header-row">
          <h3 class="card-title">{{ t('restocking.recommended') }} ({{ items.length }})</h3>
          <button
            type="button"
            class="place-order-btn"
            :disabled="items.length === 0 || submitting || refreshing"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.placing') : t('restocking.placeOrder') }}
          </button>
        </div>
        <div v-if="items.length === 0" class="empty-line">{{ t('restocking.noneFit') }}</div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.name') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
                <th class="num">{{ t('restocking.table.quantity') }}</th>
                <th class="num">{{ t('restocking.table.unitCost') }}</th>
                <th class="num">{{ t('restocking.table.lineTotal') }}</th>
                <th class="num">{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="line in items" :key="line.item_sku">
                <td><strong>{{ line.item_sku }}</strong></td>
                <td>{{ translateProductName(line.item_name) }}</td>
                <td><span :class="['badge', line.trend]">{{ t(`trends.${line.trend}`) }}</span></td>
                <td class="num">{{ line.quantity.toLocaleString() }}</td>
                <td class="num">{{ formatMoney(line.unit_cost, 2) }}</td>
                <td class="num"><strong>{{ formatMoney(line.line_total) }}</strong></td>
                <td class="num">{{ line.lead_time_days }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <details v-if="skipped.length > 0" class="card skipped-card">
        <summary class="skipped-summary">{{ t('restocking.skipped') }} ({{ skipped.length }})</summary>
        <p class="skipped-hint">{{ t('restocking.skippedHint') }}</p>
        <div class="table-container">
          <table class="quiet-table">
            <thead>
              <tr>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.name') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
                <th class="num">{{ t('restocking.table.quantity') }}</th>
                <th class="num">{{ t('restocking.table.unitCost') }}</th>
                <th class="num">{{ t('restocking.table.lineTotal') }}</th>
                <th class="num">{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="line in skipped" :key="line.item_sku">
                <td>{{ line.item_sku }}</td>
                <td>{{ translateProductName(line.item_name) }}</td>
                <td>{{ t(`trends.${line.trend}`) }}</td>
                <td class="num">{{ line.quantity.toLocaleString() }}</td>
                <td class="num">{{ formatMoney(line.unit_cost, 2) }}</td>
                <td class="num">{{ formatMoney(line.line_total) }}</td>
                <td class="num">{{ line.lead_time_days }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrency, formatCurrencyWithDecimals } from '../utils/currency'

const DEBOUNCE_MS = 250

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale, translateProductName } = useI18n()

    const initialLoading = ref(true)
    const refreshing = ref(false)
    const loadError = ref(null)
    const recommendation = ref(null)
    const maxBudget = ref(0)
    const budget = ref(0)

    const submitting = ref(false)
    const orderSuccess = ref(null)
    const orderError = ref(null)

    const items = computed(() => recommendation.value?.items ?? [])
    const skipped = computed(() => recommendation.value?.skipped ?? [])
    const totalCost = computed(() => recommendation.value?.total_cost ?? 0)
    const remainingBudget = computed(() => recommendation.value?.remaining_budget ?? budget.value)
    const longestLeadTime = computed(() =>
      items.value.reduce((max, line) => Math.max(max, line.lead_time_days), 0)
    )

    const formatMoney = (amount, decimals = 0) => {
      return decimals > 0
        ? formatCurrencyWithDecimals(amount, currentCurrency.value, decimals)
        : formatCurrency(amount, currentCurrency.value)
    }

    const formatDate = (dateString) => {
      const date = new Date(dateString)
      if (isNaN(date.getTime())) return ''
      return date.toLocaleDateString(currentLocale.value === 'ja' ? 'ja-JP' : 'en-US', {
        year: 'numeric',
        month: 'short',
        day: 'numeric'
      })
    }

    // Only the latest request may update the page, so a slow earlier response
    // cannot overwrite a newer one while the slider is dragged.
    let requestId = 0
    const loadRecommendations = async (value) => {
      const current = ++requestId
      refreshing.value = true
      try {
        const data = await api.getRestockRecommendations(value)
        if (current !== requestId) return null
        recommendation.value = data
        loadError.value = null
        return data
      } catch (err) {
        if (current !== requestId) return null
        loadError.value = t('restocking.loadError')
        console.error('Failed to load restock recommendations:', err)
        return null
      } finally {
        if (current === requestId) refreshing.value = false
      }
    }

    // Programmatic slider changes (initial default) must not trigger a second fetch.
    let debounceTimer = null
    let skipNextWatch = false

    onMounted(async () => {
      // Budget 0 is only used to learn max_budget for the slider range.
      const data = await loadRecommendations(0)
      if (data) {
        maxBudget.value = data.max_budget
        skipNextWatch = true
        budget.value = Math.round(data.max_budget / 2 / 500) * 500
        initialLoading.value = false
        await loadRecommendations(budget.value)
      } else {
        initialLoading.value = false
      }
    })

    watch(budget, (value) => {
      if (skipNextWatch) {
        skipNextWatch = false
        return
      }
      orderSuccess.value = null
      orderError.value = null
      clearTimeout(debounceTimer)
      debounceTimer = setTimeout(() => loadRecommendations(Number(value) || 0), DEBOUNCE_MS)
    })

    onBeforeUnmount(() => clearTimeout(debounceTimer))

    const placeOrder = async () => {
      if (items.value.length === 0 || submitting.value) return
      // Submit the budget the visible table was computed for, not the live
      // slider value. Within the debounce window the slider can already be at
      // a new value while the table still shows the previous recommendation.
      const shownBudget = recommendation.value.budget
      submitting.value = true
      orderError.value = null
      orderSuccess.value = null
      try {
        const order = await api.placeRestockOrder(shownBudget)
        orderSuccess.value = order
        await loadRecommendations(Number(budget.value) || 0)
      } catch (err) {
        orderError.value = err.response?.data?.detail
          ? (typeof err.response.data.detail === 'string'
              ? err.response.data.detail
              : t('restocking.orderError'))
          : t('restocking.orderError')
      } finally {
        submitting.value = false
      }
    }

    return {
      t,
      initialLoading,
      refreshing,
      loadError,
      recommendation,
      maxBudget,
      budget,
      items,
      skipped,
      totalCost,
      remainingBudget,
      longestLeadTime,
      submitting,
      orderSuccess,
      orderError,
      formatMoney,
      formatDate,
      translateProductName,
      placeOrder
    }
  }
}
</script>

<style scoped>
.budget-card {
  padding: 1.25rem;
  margin-bottom: 1.25rem;
}

.budget-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 0.75rem;
}

.budget-label {
  color: #64748b;
  font-size: 0.875rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.budget-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
}

.budget-slider {
  width: 100%;
  accent-color: #0f172a;
}

.budget-scale {
  display: flex;
  justify-content: space-between;
  color: #64748b;
  font-size: 0.813rem;
}

.stats-grid {
  margin-bottom: 1.25rem;
}

.stale {
  opacity: 0.6;
  transition: opacity 0.15s;
}

.header-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.place-order-btn {
  background: #0f172a;
  color: white;
  border: none;
  border-radius: 6px;
  padding: 0.5rem 1rem;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}

.place-order-btn:hover:not(:disabled) {
  background: #1e293b;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.notice {
  padding: 0.75rem 1rem;
  border-radius: 8px;
  margin-bottom: 1.25rem;
  font-size: 0.875rem;
  display: flex;
  gap: 1rem;
  align-items: center;
}

.success-notice {
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #065f46;
}

.success-notice a {
  color: #065f46;
  font-weight: 600;
  text-decoration: underline;
}

.error-notice {
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #991b1b;
}

.empty-line {
  padding: 1rem 1.5rem;
  color: #64748b;
  font-size: 0.875rem;
}

.num {
  text-align: right;
}

.skipped-card {
  margin-top: 1.25rem;
}

.skipped-summary {
  cursor: pointer;
  padding: 0.75rem 1.5rem;
  color: #64748b;
  font-weight: 600;
  font-size: 0.875rem;
}

.skipped-hint {
  padding: 0 1.5rem 0.5rem;
  color: #94a3b8;
  font-size: 0.813rem;
}

.quiet-table td {
  color: #64748b;
}
</style>
