/**
 * Centralised endpoint helpers mirroring FastAPI routes under `/api/v1`.
 */

import { apiRequest } from './api';

export const api = {
  // System
  health: () => apiRequest('/health'),

  // Auth
  login: (email, password) =>
    apiRequest('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  register: (full_name, email, password) =>
    apiRequest('/auth/register', { method: 'POST', body: JSON.stringify({ full_name, email, password }) }),
  me: () => apiRequest('/auth/me'),

  // Dashboard
  dashboardOverview: () => apiRequest('/dashboard/overview'),

  // Suppliers
  listSuppliers: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, v);
    });
    return apiRequest(`/suppliers?${qs.toString()}`);
  },
  getSupplier: (id) => apiRequest(`/suppliers/${id}`),
  createSupplier: (payload) =>
    apiRequest('/suppliers', { method: 'POST', body: JSON.stringify(payload) }),
  predictSupplier: (id) => apiRequest(`/suppliers/${id}/predict`, { method: 'POST' }),
  explainSupplier: (id, refresh = false) =>
    apiRequest(`/suppliers/${id}/explain?refresh=${refresh}`),
  batchScoreSuppliers: () => apiRequest('/suppliers/batch-score', { method: 'POST' }),

  // Inventory
  listInventory: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, v);
    });
    return apiRequest(`/inventory?${qs.toString()}`);
  },
  recordMovement: (payload) =>
    apiRequest('/inventory/movements', { method: 'POST', body: JSON.stringify(payload) }),
  inventoryAnomalies: () => apiRequest('/inventory/anomalies'),
  itemForecast: (id, horizonDays = 14) =>
    apiRequest(`/inventory/${id}/forecast?horizon_days=${horizonDays}`),

  // Dependencies
  dependencyGraph: () => apiRequest('/dependencies/graph'),
  supplierImpact: (id) => apiRequest(`/dependencies/impact/${id}`),

  // ML
  mlMetrics: () => apiRequest('/ml/metrics'),
  globalImportance: () => apiRequest('/ml/global-importance'),

  // Disruptions & RAG
  listDisruptions: () => apiRequest('/disruptions'),
  listDocuments: () => apiRequest('/rag/documents'),
  uploadDocument: (formData) =>
    apiRequest('/rag/documents', { method: 'POST', body: formData }),
  deleteDocument: (id) => apiRequest(`/rag/documents/${id}`, { method: 'DELETE' }),
  listConversations: () => apiRequest('/rag/conversations'),
  createConversation: (payload = {}) =>
    apiRequest('/rag/conversations', { method: 'POST', body: JSON.stringify(payload) }),
  getConversation: (id) => apiRequest(`/rag/conversations/${id}`),
  renameConversation: (id, title) =>
    apiRequest(`/rag/conversations/${id}`, { method: 'PATCH', body: JSON.stringify({ title }) }),
  deleteConversation: (id) => apiRequest(`/rag/conversations/${id}`, { method: 'DELETE' }),
  queryRag: (payload) =>
    apiRequest('/rag/query', { method: 'POST', body: JSON.stringify(payload) }),
};
