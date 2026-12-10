<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div class="card controls-card">
      <div class="controls-grid">
        <div class="control-group">
          <label for="restocking-budget">
            {{ t('restocking.budget') }}: <strong>{{ formatCurrency(budget, selectedCurrency) }}</strong>
          </label>
          <input
            id="restocking-budget"
            v-model.number="budget"
            type="range"
            class="budget-slider"
            min="0"
            :max="maxBudget"
            step="1000"
          />
        </div>

        <div class="control-group">
          <label for="restocking-warehouse">{{ t('restocking.warehouse') }}</label>
          <select id="restocking-warehouse" v-model="warehouse" class="warehouse-select">
            <option value="San Francisco">{{ t('warehouses.sanFrancisco') }}</option>
            <option value="London">{{ t('warehouses.london') }}</option>
            <option value="Tokyo">{{ t('warehouses.tokyo') }}</option>
          </select>
        </div>
      </div>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.budget') }}</div>
          <div class="stat-value">{{ formatCurrency(budget, selectedCurrency) }}</div>
        </div>
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.allocated') }}</div>
          <div class="stat-value">{{ formatCurrency(recommendations.total_cost || 0, selectedCurrency) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.remaining') }}</div>
          <div class="stat-value">{{ formatCurrency(recommendations.remaining_budget || 0, selectedCurrency) }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.leadTime') }}</div>
          <div class="stat-value">{{ recommendations.lead_time_days || 0 }} {{ t('restocking.days') }}</div>
          <div class="stat-sub">{{ t('restocking.expectedDelivery') }}: {{ formatDate(recommendations.expected_delivery) }}</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendations') }} ({{ recommendations.items.length }})</h3>
          <button
            class="place-order-btn"
            :disabled="!recommendations.items.length || submitting"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.placing') : t('restocking.placeOrder') }}
          </button>
        </div>

        <div v-if="orderResult" class="order-confirmation">
          {{ t('restocking.success', {
            orderNumber: orderResult.order_number,
            total: formatCurrency(orderResult.total_value, selectedCurrency),
            date: formatDate(orderResult.expected_delivery)
          }) }}
          <router-link to="/orders">{{ t('restocking.viewOrders') }}</router-link>
        </div>
        <div v-if="orderError" class="error">{{ orderError }}</div>

        <div v-if="!recommendations.items.length" class="empty-state">
          {{ t('restocking.noItems') }}
        </div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.item') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
                <th>{{ t('restocking.table.forecast') }}</th>
                <th>{{ t('restocking.table.onHand') }}</th>
                <th>{{ t('restocking.table.quantity') }}</th>
                <th>{{ t('restocking.table.unitCost') }}</th>
                <th>{{ t('restocking.table.lineTotal') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in recommendations.items" :key="item.sku">
                <td><strong>{{ item.sku }}</strong></td>
                <td>{{ translateProductName(item.name) }}</td>
                <td><span :class="['badge', item.trend]">{{ t(`trends.${item.trend}`) }}</span></td>
                <td>{{ item.forecasted_demand }}</td>
                <td>{{ item.quantity_on_hand }}</td>
                <td>{{ item.quantity }}</td>
                <td>{{ formatCurrency(item.unit_cost, selectedCurrency) }}</td>
                <td><strong>{{ formatCurrency(item.line_total, selectedCurrency) }}</strong></td>
              </tr>
            </tbody>
          </table>
        </div>

        <p v-if="recommendations.skipped.length" class="skipped-note">
          {{ t('restocking.skipped') }}: {{ skippedLabel }}
        </p>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { api } from '../api'
import { useFilters } from '../composables/useFilters'
import { useI18n } from '../composables/useI18n'
import { formatCurrency } from '../utils/currency'

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale, translateProductName } = useI18n()
    const { selectedLocation } = useFilters()

    const loading = ref(true)
    const error = ref(null)
    const submitting = ref(false)
    const orderResult = ref(null)
    const orderError = ref(null)

    const warehouse = ref(selectedLocation.value !== 'all' ? selectedLocation.value : 'San Francisco')
    const maxBudget = ref(50000)
    const budget = ref(25000)

    const recommendations = ref({
      items: [],
      skipped: [],
      total_cost: 0,
      remaining_budget: 0,
      total_needed: 0,
      lead_time_days: 0,
      expected_delivery: null
    })

    let debounceId = null
    let suppressBudgetWatch = false

    const loadRecommendations = async () => {
      // Only the first load swaps the page for the loading state; slider refetches keep the table visible
      error.value = null
      try {
        recommendations.value = await api.getRestockingRecommendations(budget.value, warehouse.value)
      } catch (err) {
        error.value = err.response?.data?.detail || 'Failed to load restocking recommendations'
        console.error(err)
      } finally {
        loading.value = false
      }
    }

    const initialize = async () => {
      loading.value = true
      error.value = null
      try {
        const data = await api.getRestockingRecommendations(0, warehouse.value)
        const needed = data.total_needed || 0
        maxBudget.value = Math.max(1000, Math.ceil(needed / 1000) * 1000)

        suppressBudgetWatch = true
        budget.value = Math.round((maxBudget.value * 0.5) / 1000) * 1000

        await loadRecommendations()
      } catch (err) {
        error.value = err.response?.data?.detail || 'Failed to load restocking recommendations'
        console.error(err)
        loading.value = false
      } finally {
        suppressBudgetWatch = false
      }
    }

    watch(budget, () => {
      if (suppressBudgetWatch) return
      clearTimeout(debounceId)
      debounceId = setTimeout(() => {
        loadRecommendations()
      }, 250)
    })

    watch(warehouse, () => {
      orderResult.value = null
      orderError.value = null
      loadRecommendations()
    })

    onMounted(initialize)
    onUnmounted(() => clearTimeout(debounceId))

    const skippedLabel = computed(() => {
      return recommendations.value.skipped
        .map(item => `${translateProductName(item.name)} (${item.sku})`)
        .join(', ')
    })

    const formatDate = (dateString) => {
      if (!dateString) return ''
      const date = new Date(dateString)
      if (isNaN(date.getTime())) return ''
      const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'
      return date.toLocaleDateString(locale, {
        year: 'numeric',
        month: 'short',
        day: 'numeric'
      })
    }

    const placeOrder = async () => {
      if (!recommendations.value.items.length || submitting.value) return
      submitting.value = true
      orderError.value = null
      orderResult.value = null
      try {
        const payload = {
          warehouse: warehouse.value,
          items: recommendations.value.items.map(item => ({ sku: item.sku, quantity: item.quantity }))
        }
        orderResult.value = await api.createRestockingOrder(payload)
      } catch (err) {
        orderError.value = err.response?.data?.detail || 'Failed to submit restocking order'
        console.error(err)
      } finally {
        submitting.value = false
      }
    }

    return {
      t,
      loading,
      error,
      submitting,
      orderResult,
      orderError,
      warehouse,
      maxBudget,
      budget,
      recommendations,
      selectedCurrency: currentCurrency,
      formatCurrency,
      formatDate,
      translateProductName,
      skippedLabel,
      placeOrder
    }
  }
}
</script>

<style scoped>
.controls-card {
  display: flex;
}

.controls-grid {
  display: grid;
  grid-template-columns: 2fr 1fr;
  gap: 2rem;
  width: 100%;
  align-items: center;
}

.control-group {
  display: flex;
  flex-direction: column;
  gap: 0.625rem;
}

.control-group label {
  font-size: 0.875rem;
  font-weight: 600;
  color: #334155;
}

.warehouse-select {
  padding: 0.5rem 0.75rem;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 0.875rem;
  color: #0f172a;
  background: white;
  cursor: pointer;
  font-weight: 500;
}

.warehouse-select:hover {
  border-color: #94a3b8;
}

.warehouse-select:focus {
  outline: none;
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.15);
}

/* Budget slider */
.budget-slider {
  -webkit-appearance: none;
  appearance: none;
  width: 100%;
  height: 6px;
  border-radius: 999px;
  background: #e2e8f0;
  outline: none;
  cursor: pointer;
}

.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: #2563eb;
  border: 2px solid white;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.3);
  cursor: pointer;
}

.budget-slider::-moz-range-thumb {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: #2563eb;
  border: 2px solid white;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.3);
  cursor: pointer;
}

.budget-slider::-moz-range-track {
  height: 6px;
  border-radius: 999px;
  background: #e2e8f0;
}

.budget-slider:focus-visible {
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.25);
}

.budget-slider:focus-visible::-webkit-slider-thumb {
  box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.25);
}

.budget-slider:focus-visible::-moz-range-thumb {
  box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.25);
}

.stat-sub {
  margin-top: 0.375rem;
  font-size: 0.75rem;
  color: #64748b;
  font-weight: 500;
}

.place-order-btn {
  padding: 0.5rem 1.25rem;
  background: #0f172a;
  color: white;
  border: none;
  border-radius: 6px;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
  white-space: nowrap;
}

.place-order-btn:hover:not(:disabled) {
  background: #1e293b;
}

.place-order-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.order-confirmation {
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #065f46;
  padding: 0.875rem 1rem;
  border-radius: 8px;
  margin-bottom: 1rem;
  font-size: 0.938rem;
  display: flex;
  align-items: center;
  gap: 0.75rem;
  flex-wrap: wrap;
}

.order-confirmation a {
  color: #047857;
  font-weight: 600;
  text-decoration: underline;
}

.empty-state {
  text-align: center;
  padding: 2rem;
  color: #64748b;
  font-size: 0.938rem;
}

.skipped-note {
  margin-top: 1rem;
  padding-top: 1rem;
  border-top: 1px solid #f1f5f9;
  color: #64748b;
  font-size: 0.813rem;
  font-style: italic;
}

@media (max-width: 720px) {
  .controls-grid {
    grid-template-columns: 1fr;
  }
}
</style>
