import client from './client'

// デモ入口パスワードの管理（マスター）。管理用パスワードを確認したときの
// トークン（2時間有効）を sessionStorage に置き、管理用 API に付けて送る
const ADMIN_TOKEN_KEY = 'gate_admin_token'

export function hasGateAdminToken() {
  return Boolean(sessionStorage.getItem(ADMIN_TOKEN_KEY))
}

export function clearGateAdminToken() {
  sessionStorage.removeItem(ADMIN_TOKEN_KEY)
}

function adminHeaders() {
  return { 'X-Gate-Admin': sessionStorage.getItem(ADMIN_TOKEN_KEY) || '' }
}

export async function unlockGateAdmin(password) {
  const { data } = await client.post('/auth/gate/admin/unlock/', { password })
  sessionStorage.setItem(ADMIN_TOKEN_KEY, data.token)
}

export async function fetchGatePasswords() {
  const { data } = await client.get('/auth/gate/admin/passwords/', { headers: adminHeaders() })
  return data
}

export async function createGatePassword(payload) {
  const { data } = await client.post('/auth/gate/admin/passwords/', payload, { headers: adminHeaders() })
  return data
}

export async function updateGatePassword(id, payload) {
  const { data } = await client.patch(`/auth/gate/admin/passwords/${id}/`, payload, { headers: adminHeaders() })
  return data
}

export async function deleteGatePassword(id) {
  await client.delete(`/auth/gate/admin/passwords/${id}/`, { headers: adminHeaders() })
}

export async function fetchGateLogs(filters = {}, page = 1) {
  const { data } = await client.get('/auth/gate/admin/logs/', { params: { ...filters, page }, headers: adminHeaders() })
  return data
}
